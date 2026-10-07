import fastf1
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from data_collection import (
    collect_lap_time_features, get_current_form_snapshot, _load_session, find_current_roster_event,
    summarize_weather,
)
from feature_engineering import prepare_race_prediction_features, prepare_quali_prediction_features
from ranking import pl_win_probabilities, pl_podium_probabilities
from config import CACHE_DIR


def _load_roster(circuit_name, year, event_name):
    """
    Load a session's entrant roster (Driver/Team, plus real Position when the
    session already happened). Used both to know the real grid for an
    already-run qualifying session (race outcome prediction) and, for
    qualifying prediction, just to know who's entered - its Position column
    is deliberately never used there.

    For a race that hasn't happened yet (no qualifying data exists), falls
    back to the roster from the most recently *completed* race - not a fixed
    proxy year - so predictions always reflect who's actually racing right
    now (mid-season swaps, retirements, rookies), not a stale season that
    happened to be "current" when this code was written.

    Returns:
        tuple: (quali_results DataFrame, resolved event_name, weather dict)
            weather summarizes the loaded qualifying session's own weather
            telemetry (data_collection.summarize_weather) - a same-weekend
            proxy for expected race conditions, since actual race weather
            isn't known before the race happens.
    """
    print(f"Loading qualifying data for {event_name} {year}...")
    try:
        quali = _load_session(year, event_name, 'Q')
        # A future session (scheduled but not yet run) can load without
        # raising - fastf1 just returns empty results - so an empty frame
        # needs the same fallback treatment as a load error.
        if quali.results is not None and not quali.results.empty:
            return quali.results, event_name, summarize_weather(quali.weather_data)
        print(f"{event_name} {year} qualifying has no results yet (race hasn't happened).")
    except Exception as e:
        print(f"Error loading qualifying data for {event_name} {year}: {e}")

    print("Falling back to the most recently completed race's entry list as the current roster...")
    fallback = find_current_roster_event()
    if fallback is None:
        raise ValueError(
            f"No qualifying data for {circuit_name} in {year}, and no completed "
            f"race found anywhere to use as a roster fallback"
        )

    fallback_year, fallback_event = fallback
    print(f"Using {fallback_event} {fallback_year} as the current roster...")
    quali = _load_session(fallback_year, fallback_event, 'Q')
    return quali.results, event_name, summarize_weather(quali.weather_data)


def _encode_for_model(feature_data, model_features):
    """
    One-hot encode Team and align columns to a given model's expected
    feature set. Works for any feature DataFrame produced by
    feature_engineering.py (race-outcome or qualifying), as long as it has
    'Driver'/'Team' plus numeric feature columns.
    """
    numeric_cols = [c for c in feature_data.columns if c not in ('Driver', 'Team')]
    encoded_data = feature_data[numeric_cols].copy()

    # Fill any remaining gaps (e.g. no quali time recorded) with this
    # race/session's own column means, since training-set means aren't
    # available here.
    encoded_data = encoded_data.fillna(encoded_data.mean(numeric_only=True))

    team_dummies = pd.get_dummies(feature_data['Team'], prefix='Team')
    encoded_data = pd.concat([encoded_data, team_dummies], axis=1)

    # Ensure all columns from training are present (new teams -> all zeros)
    missing_cols = set(model_features) - set(encoded_data.columns)
    for col in missing_cols:
        encoded_data[col] = 0

    # Ensure columns are in same order as training
    return encoded_data[model_features]


def predict_upcoming_race(model, circuit_name, year, event_name, podium_model=None):
    """
    Predict results for an upcoming race.

    Args:
        model: Trained Winner-probability model
        circuit_name (str): Name of the circuit
        year (int): Year of the race
        event_name (str): Name of the event
        podium_model: Optional trained Podium-probability model. When given,
            adds a PodiumProbability column alongside WinProbability.

    Returns:
        DataFrame: Predictions with win (and optionally podium) probabilities
    """
    # Previous years to analyze
    prev_years = range(2018, year)

    # Get lap features from previous years
    print(f"Collecting historical lap data for {circuit_name}...")
    lap_features = collect_lap_time_features(circuit_name, prev_years)

    quali_results, event_name, weather = _load_roster(circuit_name, year, event_name)

    # Prepare upcoming race data
    upcoming_race = {
        'year': year,
        'event': event_name,
        'circuit': circuit_name
    }

    print("Collecting current driver/team form...")
    # Rolling form must include the current season's races run so far -
    # unlike prev_years (circuit lap history, where this year's running of
    # THIS circuit hasn't happened yet so must stay excluded), "recent form"
    # is driver/team-wide and skipping the current year would leave it
    # anywhere from one race to a full season stale (get_current_form_snapshot
    # safely no-ops on any of this year's races that haven't happened yet -
    # see _walk_season_history's `if results is None or results.empty: continue`).
    form_years = range(2018, year + 1)
    driver_form, team_form, driver_quali_form, team_quali_form = get_current_form_snapshot(form_years, stop_before=(year, event_name))

    print("Preparing prediction features...")
    race_data = prepare_race_prediction_features(
        upcoming_race, lap_features, quali_results,
        driver_form=driver_form, team_form=team_form,
        driver_quali_form=driver_quali_form, team_quali_form=team_quali_form,
        weather=weather,
    )

    # Get win probabilities
    print("Generating predictions...")
    X = _encode_for_model(race_data, model.feature_names_in_)
    win_probabilities = model.predict_proba(X)[:, 1]

    result = pd.DataFrame({
        'Driver': race_data['Driver'],
        'Team': race_data['Team'],
        'GridPosition': race_data['GridPosition'],
        'WinProbability': win_probabilities,
    })

    if podium_model is not None:
        X_podium = _encode_for_model(race_data, podium_model.feature_names_in_)
        result['PodiumProbability'] = podium_model.predict_proba(X_podium)[:, 1]

    predictions = result.sort_values('WinProbability', ascending=False)

    # Each driver's WinProbability comes from an independent binary
    # classifier, so across a single race's field they don't naturally sum to
    # 1. Rescale (simple L1 normalization) so they read as a race-relative
    # distribution. Deliberately does NOT reshape the distribution itself
    # (no power transform, no probability floor) - that would fabricate
    # confidence the model never actually output.
    total_prob = predictions['WinProbability'].sum()
    if total_prob > 0:
        predictions['WinProbability'] = predictions['WinProbability'] / total_prob

    return predictions


def predict_qualifying(pole_model, circuit_name, year, event_name):
    """
    Predict pole position and full grid order for an upcoming qualifying
    session. Unlike predict_upcoming_race, this never uses this weekend's
    actual grid position as an input - that's the thing being predicted -
    only each driver's/team's historical qualifying form.

    Args:
        pole_model: Trained Pole-probability model
        circuit_name (str): Name of the circuit
        year (int): Year of the race
        event_name (str): Name of the event

    Returns:
        DataFrame: Drivers ranked by predicted pole probability, with a
            PredictedGridPosition column (1 = predicted pole)
    """
    # Rolling form must include this season's races so far - see the longer
    # explanation in predict_upcoming_race().
    form_years = range(2018, year + 1)

    quali_results, event_name, _weather = _load_roster(circuit_name, year, event_name)

    print("Collecting current qualifying form...")
    _, _, driver_quali_form, team_quali_form = get_current_form_snapshot(form_years, stop_before=(year, event_name))

    print("Preparing qualifying prediction features...")
    quali_data = prepare_quali_prediction_features(quali_results, driver_quali_form, team_quali_form)

    print("Generating qualifying predictions...")
    X = _encode_for_model(quali_data, pole_model.feature_names_in_)
    pole_probabilities = pole_model.predict_proba(X)[:, 1]

    predictions = pd.DataFrame({
        'Driver': quali_data['Driver'],
        'Team': quali_data['Team'],
        'PoleProbability': pole_probabilities,
    }).sort_values('PoleProbability', ascending=False).reset_index(drop=True)

    predictions['PredictedGridPosition'] = predictions.index + 1

    return predictions


def predict_upcoming_race_ranked(race_ranker, circuit_name, year, event_name, n_sims=5000):
    """
    Predict results for an upcoming race using the race-order ranker
    (ranking.py) instead of separate Winner/Podium classifiers.

    A ranker's raw scores aren't probabilities - they're converted via a
    Plackett-Luce model: pl_win_probabilities() gives an exact closed-form
    win distribution (always sums to 1 across the field, no post-hoc
    normalization needed), and pl_podium_probabilities() estimates podium
    probability by simulating n_sims full race orderings from the same
    scores - see ranking.py's module docstring and
    scripts/plackett_luce_prototype.py for why this replaces the old
    independent-classifier + normalization-hack approach.

    Args:
        race_ranker: Trained race-order LGBMRanker (ranking.train_ranker)
        circuit_name (str): Name of the circuit
        year (int): Year of the race
        event_name (str): Name of the event
        n_sims (int): Monte Carlo simulations for podium probability

    Returns:
        DataFrame: Predictions with win and podium probabilities, sorted by
            WinProbability - same shape as predict_upcoming_race()
    """
    prev_years = range(2018, year)

    print(f"Collecting historical lap data for {circuit_name}...")
    lap_features = collect_lap_time_features(circuit_name, prev_years)

    quali_results, event_name, weather = _load_roster(circuit_name, year, event_name)

    upcoming_race = {'year': year, 'event': event_name, 'circuit': circuit_name}

    print("Collecting current driver/team form...")
    # Rolling form must include this season's races so far - see the longer
    # explanation in predict_upcoming_race().
    form_years = range(2018, year + 1)
    driver_form, team_form, driver_quali_form, team_quali_form = get_current_form_snapshot(form_years, stop_before=(year, event_name))

    print("Preparing prediction features...")
    race_data = prepare_race_prediction_features(
        upcoming_race, lap_features, quali_results,
        driver_form=driver_form, team_form=team_form,
        driver_quali_form=driver_quali_form, team_quali_form=team_quali_form,
        weather=weather,
    )

    print("Generating predictions...")
    X = _encode_for_model(race_data, race_ranker.feature_names_in_)
    scores = race_ranker.predict(X)

    result = pd.DataFrame({
        'Driver': race_data['Driver'],
        'Team': race_data['Team'],
        'GridPosition': race_data['GridPosition'],
        'WinProbability': pl_win_probabilities(scores),
        'PodiumProbability': pl_podium_probabilities(scores, n_sims=n_sims),
    })

    return result.sort_values('WinProbability', ascending=False).reset_index(drop=True)


def predict_qualifying_ranked(quali_ranker, circuit_name, year, event_name):
    """
    Predict pole position and full grid order using the qualifying-order
    ranker instead of the Pole classifier. Same PL derivation as
    predict_upcoming_race_ranked, but only the closed-form win (pole)
    marginal is needed - the ordering itself gives PredictedGridPosition.

    Args:
        quali_ranker: Trained qualifying-order LGBMRanker
        circuit_name (str): Name of the circuit
        year (int): Year of the race
        event_name (str): Name of the event

    Returns:
        DataFrame: Drivers ranked by predicted pole probability, with a
            PredictedGridPosition column - same shape as predict_qualifying()
    """
    # Rolling form must include this season's races so far - see the longer
    # explanation in predict_upcoming_race().
    form_years = range(2018, year + 1)

    quali_results, event_name, _weather = _load_roster(circuit_name, year, event_name)

    print("Collecting current qualifying form...")
    _, _, driver_quali_form, team_quali_form = get_current_form_snapshot(form_years, stop_before=(year, event_name))

    print("Preparing qualifying prediction features...")
    quali_data = prepare_quali_prediction_features(quali_results, driver_quali_form, team_quali_form)

    print("Generating qualifying predictions...")
    X = _encode_for_model(quali_data, quali_ranker.feature_names_in_)
    scores = quali_ranker.predict(X)

    predictions = pd.DataFrame({
        'Driver': quali_data['Driver'],
        'Team': quali_data['Team'],
        'PoleProbability': pl_win_probabilities(scores),
        '_score': scores,
    }).sort_values('_score', ascending=False).drop(columns='_score').reset_index(drop=True)

    predictions['PredictedGridPosition'] = predictions.index + 1

    return predictions


def visualize_predictions(predictions):
    """
    Visualize win probabilities.
    
    Args:
        predictions (DataFrame): Predictions with win probabilities
    """
    plt.figure(figsize=(12, 8))
    
    # Sort by win probability for better visualization
    sorted_predictions = predictions.sort_values('WinProbability')
    
    # Define a minimum visible value for the plot even if probability is very small
    min_visible_value = 0.001
    plot_values = sorted_predictions['WinProbability'].copy()
    plot_values = np.maximum(plot_values, min_visible_value)
    
    # Create bar chart of win probabilities
    bars = plt.barh(sorted_predictions['Driver'], plot_values)
    
    # Add percentages to the end of each bar
    for i, bar in enumerate(bars):
        plt.text(bar.get_width() + 0.01, 
                 bar.get_y() + bar.get_height()/2, 
                 f"{sorted_predictions['WinProbability'].iloc[i]:.1%}", 
                 va='center')
    
    plt.xlabel('Win Probability')
    plt.title('Race Win Probability Predictions')
    plt.tight_layout()
    plt.grid(axis='x', linestyle='--', alpha=0.7)
    plt.savefig('win_probabilities.png')
    plt.show()

def predict_2025_season(model, circuits):
    """
    Predict winners for all circuits in the 2025 season.
    
    Args:
        model: Trained model
        circuits (list): List of circuit names
    
    Returns:
        DataFrame: Season predictions with win probabilities for each circuit
    """
    all_predictions = []
    
    for circuit in circuits:
        try:
            print(f"\nPredicting for {circuit} in 2025...")
            # For 2025 predictions, use the last available qualifying data (from 2024)
            schedule_2024 = fastf1.get_event_schedule(2024)
            circuit_col = 'CircuitName' if 'CircuitName' in schedule_2024.columns else 'EventName'
            circuit_events = schedule_2024[schedule_2024[circuit_col] == circuit]
            
            if circuit_events.empty:
                print(f"No events found for {circuit} in 2024, skipping...")
                continue
                
            event_name = circuit_events.iloc[0]['EventName']
            circuit_predictions = predict_upcoming_race(model, circuit, 2025, event_name)
            
            # Add circuit information
            circuit_predictions['Circuit'] = circuit
            
            # Keep only the top prediction for each circuit
            top_prediction = circuit_predictions.iloc[0:1]
            all_predictions.append(top_prediction)
            
            # Visualize individual circuit predictions
            visualize_predictions(circuit_predictions)
            
        except Exception as e:
            print(f"Error predicting for {circuit}: {e}")
    
    # Combine all predictions
    if all_predictions:
        season_predictions = pd.concat(all_predictions)
        season_predictions = season_predictions[['Circuit', 'Driver', 'Team', 'GridPosition', 'WinProbability']]
        season_predictions = season_predictions.sort_values('Circuit').reset_index(drop=True)
        
        return season_predictions
    else:
        return pd.DataFrame()