import os
import time
import pickle
from datetime import datetime, timezone

import fastf1
import pandas as pd
import numpy as np
from fastf1.exceptions import RateLimitExceededError

from config import CACHE_DIR, ANALYSIS_YEARS

# Enable cache (FastF1 raises if the directory is missing, e.g. on a fresh deploy
# where the gitignored cache/ doesn't exist yet)
os.makedirs(CACHE_DIR, exist_ok=True)
fastf1.Cache.enable_cache(CACHE_DIR)

# v3: adds DNF/reliability history alongside race and qualifying history.
# v4: fixes the DNF flag - classified-but-lapped finishers ('+1 Lap', '+2
# Laps', ...) were stored as DNFs, so v3 entries carry wrong 'dnf' values.
# Versioned so a run using the newer schema doesn't collide with (or get
# confused by) a cache file written by an older process.
SEASON_FORM_CACHE_PATH = os.path.join(CACHE_DIR, 'season_form_progress_v4.pkl')

# FastF1 enforces a client-side sliding-window rate limit (500 calls/hour
# against most APIs it uses). It doesn't retry on its own - a burst of
# session loads (each one is many HTTP calls) can exhaust it well before an
# hour is up. We back off and retry rather than losing data silently.
RATE_LIMIT_MAX_RETRIES = 40
RATE_LIMIT_WAIT_SECONDS = 60


def _load_session(year, event_name, session_type):
    """Load a fastf1 session, retrying with a fixed backoff if the client-side
    rate limiter trips. The limiter is a sliding window, so capacity frees up
    gradually as earlier calls age out - waiting and retrying eventually
    succeeds without needing a fixed reset time."""
    for attempt in range(1, RATE_LIMIT_MAX_RETRIES + 1):
        try:
            session = fastf1.get_session(year, event_name, session_type)
            session.load()
            return session
        except RateLimitExceededError:
            if attempt == RATE_LIMIT_MAX_RETRIES:
                raise
            print(f"Rate limit hit loading {event_name} {year} ({session_type}); "
                  f"waiting {RATE_LIMIT_WAIT_SECONDS}s and retrying "
                  f"(attempt {attempt}/{RATE_LIMIT_MAX_RETRIES})...")
            time.sleep(RATE_LIMIT_WAIT_SECONDS)


def _is_future_event(event_row):
    """True if an event's date is after today. Loading a session that hasn't
    happened yet can never succeed, but _load_session's rate-limit retry loop
    (up to 40 x 60s) can't tell that apart from a genuine rate limit - so
    bulk collection loops must skip these up front instead of burning up to
    40 minutes of retries per future race."""
    event_date = event_row.get('EventDate')
    if event_date is None or pd.isna(event_date):
        return False
    return event_date.date() > datetime.now(timezone.utc).date()


def find_current_roster_event(before_date=None):
    """
    Find the most recently completed race as of `before_date` (default: now)
    - used as the "who's actually racing right now" source instead of a
    hardcoded proxy year, so predictions for a future race always reflect
    the current grid (mid-season driver swaps, retirements, rookies) rather
    than whatever season happened to be "the latest" when this was written.

    Returns:
        tuple: (year, event_name) of the most recent completed event, or
            None if nothing completed could be found (very unlikely - would
            mean no season data at all).
    """
    if before_date is None:
        before_date = datetime.now(timezone.utc).date()

    for year in range(before_date.year, before_date.year - 3, -1):
        try:
            schedule = fastf1.get_event_schedule(year)
        except Exception as e:
            print(f"Error loading schedule for {year}: {e}")
            continue

        schedule = schedule[schedule["RoundNumber"] > 0].sort_values("RoundNumber")
        completed = schedule[schedule["EventDate"].dt.date < before_date]
        if not completed.empty:
            return year, completed.iloc[-1]["EventName"]

    return None


def collect_lap_time_features(circuit_name, years_to_analyze=None):
    if years_to_analyze is None:
        years_to_analyze = ANALYSIS_YEARS

    driver_lap_features = {}

    for year in years_to_analyze:
        try:
            schedule = fastf1.get_event_schedule(year)
            circuit_col = 'CircuitName' if 'CircuitName' in schedule.columns else 'EventName'
            circuit_events = schedule[schedule[circuit_col] == circuit_name]

            if circuit_events.empty:
                print(f"No events found for {circuit_name} in {year}")
                continue

            if _is_future_event(circuit_events.iloc[0]):
                continue

            event_name = circuit_events.iloc[0]['EventName']
            race = _load_session(year, event_name, 'R')
            laps = race.laps

            for driver in laps['Driver'].unique():
                driver_laps = laps[(laps['Driver'] == driver) & laps['LapTime'].notnull()]
                if len(driver_laps) < 5:
                    continue

                lap_times_sec = driver_laps['LapTime'].dt.total_seconds()
                stats = {
                    'mean_lap_time': lap_times_sec.mean(),
                    'median_lap_time': lap_times_sec.median(),
                    'std_lap_time': lap_times_sec.std(),
                    'min_lap_time': lap_times_sec.min(),
                    'max_lap_time': lap_times_sec.max(),
                    'lap_time_range': lap_times_sec.max() - lap_times_sec.min(),
                    'consistency': lap_times_sec.std() / lap_times_sec.mean(),
                    'year': year,
                }
                driver_lap_features.setdefault(driver, []).append(stats)

        except Exception as e:
            print(f"Error processing {circuit_name} in {year}: {e}")

    return driver_lap_features


def is_dnf_status(status):
    """
    True only for a genuine non-finish. A car that was classified but a lap or
    more down reports 'Lapped' or '+N Lap(s)' (the latter being what FastF1's
    Ergast results actually use) - those cars finished, so they must not count
    toward reliability/DNF rate.
    """
    if isinstance(status, str):
        return not (status in ('Finished', 'Lapped') or status.startswith('+'))
    return True


def _best_quali_time(row):
    """Best (minimum) lap time across Q1/Q2/Q3 for a qualifying result row."""
    times = [row.get(col) for col in ('Q1', 'Q2', 'Q3') if col in row.index]
    times = [t for t in times if pd.notnull(t)]
    return min(times) if times else None


def compute_rolling_form(history, n=3, team=False, quali=False):
    """
    Compute rolling recent-form stats from a chronological list of past results.

    Args:
        history (list): list of {'position': float, ...} dicts, oldest first
        n (int): number of most recent races to average over
        team (bool): whether these stats are team-level (changes key prefix)
        quali (bool): whether `history` holds qualifying positions rather than
            race finishing positions (changes key names and the "win"/"podium"
            equivalents to pole/top-3-quali)

    Returns:
        dict: rolling avg position plus a P1 rate and a top-3 rate, prefixed
            by driver_/team_ and, for quali, keyed around qualifying position
    """
    prefix = 'team_' if team else 'driver_'
    metric = 'quali_position' if quali else 'finish'
    rate1_name = 'pole_rate' if quali else 'win_rate'
    rate3_name = 'quali_top3_rate' if quali else 'podium_rate'

    recent = history[-n:]
    positions = [h['position'] for h in recent if h.get('position') is not None and not pd.isna(h['position'])]

    if not positions:
        return {
            f'{prefix}recent_avg_{metric}': np.nan,
            f'{prefix}recent_{rate1_name}': np.nan,
            f'{prefix}recent_{rate3_name}': np.nan,
        }

    return {
        f'{prefix}recent_avg_{metric}': float(np.mean(positions)),
        f'{prefix}recent_{rate1_name}': float(np.mean([1.0 if p == 1 else 0.0 for p in positions])),
        f'{prefix}recent_{rate3_name}': float(np.mean([1.0 if p <= 3 else 0.0 for p in positions])),
    }


def compute_rolling_dnf_rate(history, n=3, team=False):
    """
    Rolling DNF (did-not-finish) rate over the most recent `n` races, from
    the same chronological history list compute_rolling_form reads (each
    entry additionally carries a 'dnf' bool). Reliability is a large chunk
    of race-outcome variance that finishing-position features alone don't
    capture - a car/driver that frequently fails to finish is less likely to
    win regardless of how fast it is when running.
    """
    prefix = 'team_' if team else 'driver_'
    recent = history[-n:]
    dnfs = [h['dnf'] for h in recent if h.get('dnf') is not None]

    if not dnfs:
        return {f'{prefix}recent_dnf_rate': np.nan}

    return {f'{prefix}recent_dnf_rate': float(np.mean(dnfs))}


def summarize_weather(weather_data):
    """
    Aggregate a session's per-sample weather telemetry into race-level
    summary stats. Race weather is genuinely unknown before the race starts,
    but by the time a race is being predicted qualifying has already
    happened - callers use the qualifying session's own weather as a
    same-weekend proxy for expected race conditions (imperfect, but real
    signal and available without leaking anything from the race itself).
    """
    if weather_data is None or weather_data.empty:
        return {
            'avg_track_temp': np.nan, 'avg_air_temp': np.nan,
            'avg_humidity': np.nan, 'rain_flag': np.nan,
        }

    return {
        'avg_track_temp': float(weather_data['TrackTemp'].mean()),
        'avg_air_temp': float(weather_data['AirTemp'].mean()),
        'avg_humidity': float(weather_data['Humidity'].mean()),
        'rain_flag': float((weather_data['Rainfall'] > 0).any()),
    }


def _load_form_cache(cache_path):
    if cache_path and os.path.exists(cache_path):
        try:
            with open(cache_path, 'rb') as f:
                return pickle.load(f)
        except Exception as e:
            print(f"Could not read season-form cache at {cache_path}, starting fresh: {e}")
    return {}


def _save_form_cache(cache_path, cache):
    if not cache_path:
        return
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    # Write-then-rename so a process killed mid-write can't leave a truncated
    # file that _load_form_cache would silently discard (losing all progress).
    tmp_path = cache_path + '.tmp'
    with open(tmp_path, 'wb') as f:
        pickle.dump(cache, f)
    os.replace(tmp_path, cache_path)


def _walk_season_history(years, n_recent=3, cache_path=SEASON_FORM_CACHE_PATH, stop_before=None):
    """
    Shared chronological walk over every race, building per-driver/per-team
    result history and, along the way, the rolling-form feature snapshot that
    was valid *before* each race (no same-race leakage).

    Progress is persisted to `cache_path` after every race, keyed by
    (year, event_name). A run that gets interrupted (e.g. by the rate limit
    being exhausted for the hour) can be re-launched and will pick up where
    it left off instead of re-fetching everything from scratch. Pass
    cache_path=None to disable this.

    stop_before: optional (year, event_name). The walk ends just before that
    race, so the histories only contain races that ran strictly earlier -
    required when predicting an already-completed race (backfill/backtest),
    otherwise the target race's own result, and every later one, leaks into
    its "form entering the race" features. A not-yet-run target is a no-op
    since future events are skipped anyway.

    Returns:
        tuple: (season_data, driver_history, team_history, driver_quali_history, team_quali_history)
            season_data: {(year, event_name, driver_abbreviation): feature_dict}
                keyed per-race (not just per-driver) since a driver races many
                times a year - collapsing to (year, driver) would silently
                overwrite each race's snapshot with the next one and leak
                later-race form into earlier races.
            driver_history/team_history: final chronological race-result
                histories, usable to compute each driver's/team's *current*
                form as of the last race processed (i.e. their form entering
                the next race).
            driver_quali_history/team_quali_history: same, but qualifying
                position history instead of race results - usable to compute
                current *qualifying* form entering the next, not-yet-run
                qualifying session.
    """
    cache = _load_form_cache(cache_path)
    skipped = []  # races dropped from the history by an error - see summary below

    season_data = {}
    driver_history = {}
    team_history = {}
    driver_quali_history = {}
    team_quali_history = {}

    for year in years:
        try:
            schedule = fastf1.get_event_schedule(year)
        except Exception as e:
            print(f"Error loading schedule for {year}: {e}")
            continue

        schedule = schedule[schedule['RoundNumber'] > 0].sort_values('RoundNumber')
        year_cache = cache.setdefault(year, {})

        for _, event in schedule.iterrows():
            event_name = event['EventName']
            if stop_before is not None and (year, event_name) == tuple(stop_before):
                return season_data, driver_history, team_history, driver_quali_history, team_quali_history
            if _is_future_event(event):
                continue
            cached_event = year_cache.get(event_name)

            if cached_event is not None:
                # Replay a previously-fetched race instead of re-requesting it
                for driver, feats in cached_event['season_data'].items():
                    season_data[(year, event_name, driver)] = feats
                for entry in cached_event['results']:
                    driver_history.setdefault(entry['driver'], []).append(
                        {'position': entry['position'], 'points': entry['points'], 'dnf': entry['dnf']})
                    team_history.setdefault(entry['team'], []).append(
                        {'position': entry['position'], 'points': entry['points'], 'dnf': entry['dnf']})
                    driver_quali_history.setdefault(entry['driver'], []).append(
                        {'position': entry['quali_position']})
                    team_quali_history.setdefault(entry['team'], []).append(
                        {'position': entry['quali_position']})
                continue

            try:
                race = _load_session(year, event_name, 'R')
                results = race.results
                if results is None or results.empty:
                    continue

                quali = _load_session(year, event_name, 'Q')
                quali_results = quali.results.set_index('Abbreviation')

                best_times = quali_results.apply(_best_quali_time, axis=1)
                pole_time = best_times.min() if not best_times.empty else None
            except Exception as e:
                print(f"Error processing {event_name} in {year}: {e}")
                skipped.append(f"{year} {event_name}")
                continue

            event_season_data = {}
            event_results = []

            # Snapshot each team's rolling stats from history as of the start
            # of this race, before any of this race's results are processed.
            # Otherwise a driver processed later in the loop would see their
            # own teammate's result from this same race leak into their
            # "form entering this race" features.
            teams_in_race = set(results['TeamName'])
            team_feats_by_team = {
                team: compute_rolling_form(team_history.get(team, []), n=n_recent, team=True)
                for team in teams_in_race
            }
            team_dnf_feats_by_team = {
                team: compute_rolling_dnf_rate(team_history.get(team, []), n=n_recent, team=True)
                for team in teams_in_race
            }
            team_quali_feats_by_team = {
                team: compute_rolling_form(team_quali_history.get(team, []), n=n_recent, team=True, quali=True)
                for team in teams_in_race
            }

            new_driver_history = {}
            new_team_history = {}
            new_driver_quali_history = {}
            new_team_quali_history = {}

            for _, res in results.iterrows():
                driver = res['Abbreviation']
                team = res['TeamName']
                position = res['Position']
                points = res.get('Points', np.nan)
                # Classified-but-lapped cars ('Lapped', '+1 Lap', ...) did
                # finish; only genuine non-finishes (Retired/Disqualified/
                # Did not start/...) count as a DNF.
                is_dnf = int(is_dnf_status(res.get('Status', 'Finished')))
                quali_position = (quali_results.loc[driver]['Position']
                                   if driver in quali_results.index else np.nan)

                is_rookie = int(len(driver_history.get(driver, [])) == 0)
                is_quali_rookie = int(len(driver_quali_history.get(driver, [])) == 0)

                team_feats = team_feats_by_team[team]
                team_dnf_feats = team_dnf_feats_by_team[team]
                team_quali_feats = team_quali_feats_by_team[team]

                if is_rookie:
                    driver_feats = {
                        'driver_recent_avg_finish': team_feats['team_recent_avg_finish'],
                        'driver_recent_win_rate': team_feats['team_recent_win_rate'],
                        'driver_recent_podium_rate': team_feats['team_recent_podium_rate'],
                    }
                else:
                    driver_feats = compute_rolling_form(driver_history.get(driver, []), n=n_recent, team=False)

                if is_rookie:
                    driver_dnf_feats = {'driver_recent_dnf_rate': team_dnf_feats['team_recent_dnf_rate']}
                else:
                    driver_dnf_feats = compute_rolling_dnf_rate(driver_history.get(driver, []), n=n_recent, team=False)

                if is_quali_rookie:
                    driver_quali_feats = {
                        'driver_recent_avg_quali_position': team_quali_feats['team_recent_avg_quali_position'],
                        'driver_recent_pole_rate': team_quali_feats['team_recent_pole_rate'],
                        'driver_recent_quali_top3_rate': team_quali_feats['team_recent_quali_top3_rate'],
                    }
                else:
                    driver_quali_feats = compute_rolling_form(driver_quali_history.get(driver, []), n=n_recent,
                                                                team=False, quali=True)

                if driver in best_times.index and pd.notnull(best_times.get(driver)) and pole_time is not None:
                    quali_gap = (best_times[driver] - pole_time).total_seconds()
                else:
                    quali_gap = np.nan

                feats = {
                    **driver_feats, **team_feats,
                    **driver_quali_feats, **team_quali_feats,
                    **driver_dnf_feats, **team_dnf_feats,
                    'is_rookie': is_rookie, 'quali_gap_to_pole': quali_gap,
                }
                season_data[(year, event_name, driver)] = feats
                event_season_data[driver] = feats
                event_results.append({
                    'driver': driver, 'team': team, 'position': position, 'points': points,
                    'quali_position': quali_position, 'dnf': is_dnf,
                })

                new_driver_history.setdefault(driver, []).append({'position': position, 'points': points, 'dnf': is_dnf})
                new_team_history.setdefault(team, []).append({'position': position, 'points': points, 'dnf': is_dnf})
                new_driver_quali_history.setdefault(driver, []).append({'position': quali_position})
                new_team_quali_history.setdefault(team, []).append({'position': quali_position})

            # Only now, after every driver in this race has had their
            # features computed from pre-race history, fold this race's
            # results into the running history for subsequent races.
            for driver, entries in new_driver_history.items():
                driver_history.setdefault(driver, []).extend(entries)
            for team, entries in new_team_history.items():
                team_history.setdefault(team, []).extend(entries)
            for driver, entries in new_driver_quali_history.items():
                driver_quali_history.setdefault(driver, []).extend(entries)
            for team, entries in new_team_quali_history.items():
                team_quali_history.setdefault(team, []).extend(entries)

            year_cache[event_name] = {'season_data': event_season_data, 'results': event_results}
            _save_form_cache(cache_path, cache)

    if skipped:
        # A skipped race is silently absent from every driver's history, which
        # leaves "recent form" stale - make that impossible to miss.
        print(f"WARNING: {len(skipped)} race(s) were skipped after errors and are missing "
              f"from the form history: {', '.join(skipped)}")

    return season_data, driver_history, team_history, driver_quali_history, team_quali_history


def collect_season_results(years=None, n_recent=3, cache_path=SEASON_FORM_CACHE_PATH):
    """
    Walk every race in chronological order and compute, for each (year, driver),
    the driver's and team's rolling recent-form features using only races that
    happened *before* it (no same-race leakage).

    Drivers with no prior race history (rookies / new grid members) fall back to
    their team's recent form instead of getting empty/zeroed-out features, and
    are flagged with is_rookie=1.

    Progress is cached to disk (see `_walk_season_history`) so an interrupted
    run (e.g. from hitting the API rate limit) can resume instead of
    re-fetching everything.

    Returns:
        dict: {(year, event_name, driver_abbreviation): feature_dict}
    """
    if years is None:
        years = ANALYSIS_YEARS

    season_data, _, _, _, _ = _walk_season_history(years, n_recent=n_recent, cache_path=cache_path)
    return season_data


def get_current_form_snapshot(years=None, n_recent=3, cache_path=SEASON_FORM_CACHE_PATH, stop_before=None):
    """
    Compute each known driver's and team's *current* rolling race- and
    qualifying-form as of the end of the given years (i.e. their form
    entering the next, unplayed race/qualifying session). Used to build
    prediction-time features for an upcoming race or qualifying session.

    Returns:
        tuple: (driver_form, team_form, driver_quali_form, team_quali_form),
            each {name: feature_dict}
    """
    if years is None:
        years = ANALYSIS_YEARS

    (_, driver_history, team_history,
     driver_quali_history, team_quali_history) = _walk_season_history(
        years, n_recent=n_recent, cache_path=cache_path, stop_before=stop_before)

    driver_form = {
        driver: {**compute_rolling_form(history, n=n_recent, team=False),
                 **compute_rolling_dnf_rate(history, n=n_recent, team=False)}
        for driver, history in driver_history.items()
    }
    team_form = {
        team: {**compute_rolling_form(history, n=n_recent, team=True),
               **compute_rolling_dnf_rate(history, n=n_recent, team=True)}
        for team, history in team_history.items()
    }
    driver_quali_form = {
        driver: compute_rolling_form(history, n=n_recent, team=False, quali=True)
        for driver, history in driver_quali_history.items()
    }
    team_quali_form = {
        team: compute_rolling_form(history, n=n_recent, team=True, quali=True)
        for team, history in team_quali_history.items()
    }
    return driver_form, team_form, driver_quali_form, team_quali_form


def _build_circuit_rows(circuit, years, season_form):
    """
    Training rows for one circuit across all `years`. Independent of every
    other circuit (season_form is read-only), which is what lets
    build_training_dataset farm circuits out to worker processes.
    """
    print(f"Processing circuit: {circuit}")
    rows = []
    lap_features = collect_lap_time_features(circuit, years)

    for year in years:
        try:
            schedule = fastf1.get_event_schedule(year)
            circuit_col = ('CircuitName' if 'CircuitName' in schedule.columns else
                           'EventName')
            circuit_events = schedule[schedule[circuit_col] == circuit]

            if circuit_events.empty or _is_future_event(circuit_events.iloc[0]):
                continue

            event_name = circuit_events.iloc[0]['EventName']
            race = _load_session(year, event_name, 'R')
            results = race.results

            quali = _load_session(year, event_name, 'Q')
            quali_results = quali.results.set_index('Abbreviation')

            # Actual race-day weather - a real, driver-agnostic condition
            # known by the time the race is run, same as GridPosition.
            # (At prediction time, before the race happens, callers use
            # the qualifying session's weather as a same-weekend proxy -
            # see predict.py.)
            weather_feats = summarize_weather(race.weather_data)

            for _, driver_result in results.iterrows():
                driver = driver_result['Abbreviation']
                position = driver_result['Position']
                is_winner = int(position == 1)
                is_podium = int(position <= 3)
                grid_pos = quali_results.loc[driver]['Position'] if driver in quali_results.index else np.nan
                is_pole = int(grid_pos == 1)

                driver_data = {
                    'Year': year,
                    'Circuit': circuit,
                    'Driver': driver,
                    'Team': driver_result['TeamName'],
                    'GridPosition': grid_pos,
                    'Position': position,
                    'Winner': is_winner,
                    'Podium': is_podium,
                    'Pole': is_pole,
                    **weather_feats,
                }

                # Historical lap features from previous years
                prev_years_stats = [y for y in lap_features.get(driver, []) if y['year'] < year]
                if prev_years_stats:
                    latest_prev_stats = max(prev_years_stats, key=lambda x: x['year'])
                    for stat_key, stat_value in latest_prev_stats.items():
                        if stat_key != 'year':
                            driver_data[f'prev_{stat_key}'] = stat_value

                # Season-wide rolling form as of this specific race (driver
                # skill/team performance, with rookie fallback to team form
                # baked in by collect_season_results)
                driver_data.update(season_form.get((year, event_name, driver), {}))

                rows.append(driver_data)

        except Exception as e:
            print(f"Error processing {circuit} in {year}: {e}")

    return rows


def _checkpoint_path(checkpoint_dir, circuit):
    safe = ''.join(c if c.isalnum() else '_' for c in str(circuit))
    return os.path.join(checkpoint_dir, f'{safe}.pkl')


def _circuit_rows_checkpointed(circuit, years, season_form, checkpoint_dir):
    """_build_circuit_rows, resumable: a finished circuit is saved to disk
    (atomically) and reused if the build is re-run after an interruption."""
    years = list(years)
    path = _checkpoint_path(checkpoint_dir, circuit) if checkpoint_dir else None
    if path and os.path.exists(path):
        try:
            with open(path, 'rb') as f:
                saved = pickle.load(f)
            if saved.get('years') == years and saved.get('circuit') == str(circuit):
                print(f"Resuming: reusing finished circuit {circuit}")
                return saved['rows']
        except Exception as e:
            print(f"Ignoring unreadable checkpoint for {circuit}: {e}")

    rows = _build_circuit_rows(circuit, years, season_form)

    if path:
        os.makedirs(checkpoint_dir, exist_ok=True)
        tmp = path + '.tmp'
        with open(tmp, 'wb') as f:
            pickle.dump({'circuit': str(circuit), 'years': years, 'rows': rows}, f)
        os.replace(tmp, path)
    return rows


def build_training_dataset(years=None, circuits=None, workers=1, checkpoint_dir=None):
    """
    Args:
        workers: >1 builds circuits in parallel worker processes (loading
            sessions is CPU-bound parsing, so threads wouldn't help). Rows
            are joined in circuit order, so the result is identical to a
            serial build. Callers using workers>1 must be behind an
            `if __name__ == "__main__"` guard (Windows spawns workers).
        checkpoint_dir: if set, each finished circuit is saved here and
            reused when the build is re-run after an interruption. The
            directory is deleted once the full dataset is assembled, so a
            later, fresh build never reuses stale circuits.
    """
    if years is None:
        years = ANALYSIS_YEARS
    years = list(years)

    if circuits is None:
        schedule_latest = fastf1.get_event_schedule(max(years))
        circuit_col = 'CircuitName' if 'CircuitName' in schedule_latest.columns else 'EventName'
        circuits = schedule_latest[circuit_col].unique()

    print(f"Circuits identified: {circuits}")

    print("Collecting season-wide rolling form features...")
    season_form = collect_season_results(years)

    if workers and workers > 1:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(_circuit_rows_checkpointed, c, years, season_form, checkpoint_dir)
                       for c in circuits]
            per_circuit = [f.result() for f in futures]  # circuit order, not completion order
    else:
        per_circuit = [_circuit_rows_checkpointed(c, years, season_form, checkpoint_dir) for c in circuits]

    all_data = [row for rows in per_circuit for row in rows]

    if checkpoint_dir and os.path.isdir(checkpoint_dir):
        import shutil
        shutil.rmtree(checkpoint_dir, ignore_errors=True)

    return pd.DataFrame(all_data)
