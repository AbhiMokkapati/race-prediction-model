import pandas as pd
import numpy as np

# Outcome labels - never allowed as model inputs, whichever one is the target
LABEL_COLUMNS = ['Winner', 'Podium', 'Pole']


def prepare_features(training_data, target='Winner', drop_columns=None, train_years=None):
    """
    Prepare features for model training.
    Args:
        training_data (DataFrame): Raw training data
        target (str): Which label to train on - 'Winner', 'Podium', or 'Pole'
        drop_columns (list): Columns to drop from X, in addition to the label
            columns (which are always dropped)
        train_years (iterable): seasons the model will actually train on.
            Missing values are filled with means computed from these seasons
            only - see _build_feature_matrix.
    Returns:
        tuple: X features and y target
    """
    if drop_columns is None:
        # Driver identity is intentionally dropped: name-based one-hot encoding
        # gives new/rookie drivers zero signal. Team is kept (see below) since
        # it's low-cardinality and every driver, including rookies, has a known
        # team - the numeric skill/form columns carry the driver-level signal.
        drop_columns = ['Year', 'Circuit', 'Driver', 'Position']

    # Always drop every label column, not just the one being trained on -
    # otherwise e.g. the Podium model could "cheat" off the Winner column.
    drop_columns = list(drop_columns) + [c for c in LABEL_COLUMNS if c not in drop_columns]

    if target == 'Pole':
        # GridPosition IS the qualifying result - Pole is derived directly
        # from it (GridPosition == 1). quali_gap_to_pole is likewise computed
        # from this same session's own actual qualifying times (the pole
        # sitter's gap is ~0 by construction) - both are unknowable before
        # qualifying happens and would leak the answer. prepare_quali_prediction_features
        # never populates quali_gap_to_pole at prediction time for exactly
        # this reason, so it must be excluded here too or the model learns to
        # depend on a column that's always 0 (missing) at inference.
        # Race weather is likewise unknowable before qualifying (it's
        # recorded during the race, which happens after quali) and would
        # leak race-day information into a qualifying prediction.
        drop_columns = drop_columns + ['GridPosition', 'quali_gap_to_pole',
                                        'avg_track_temp', 'avg_air_temp', 'avg_humidity', 'rain_flag']

    X = _build_feature_matrix(training_data, drop_columns, train_years=train_years)
    y = training_data[target]
    return X, y


def time_split_years(years, test_year_fraction=0.2):
    """
    (train_years, test_years) for the time-based split used everywhere a model
    is trained (model.train_model, ranking._time_based_group_split): the most
    recent `test_year_fraction` of seasons are held out. Kept here so feature
    preparation can know which seasons are training data *before* the split
    happens.
    """
    unique_years = sorted(pd.Series(list(years)).dropna().unique())
    n_test = max(1, round(len(unique_years) * test_year_fraction))
    return unique_years[:-n_test], unique_years[-n_test:]


def _build_feature_matrix(training_data, drop_columns, train_years=None):
    """
    Shared core of prepare_features/prepare_ranking_features: coerce
    would-be-numeric columns, impute, and one-hot encode Team.

    Coercing every non-categorical column to numeric dtype matters because
    feature columns loaded from a CSV (e.g. via train(reuse_dataset=True))
    can come back as object/string dtype - notably if the file has stray
    whitespace in it - and pd.get_dummies() below one-hot-encodes any
    non-numeric column. Silently exploding a continuous column like
    GridPosition or a rolling-form rate into hundreds of near-useless
    per-value dummy columns previously went undetected. True categoricals
    (Team, and anything in drop_columns) are left alone.

    Imputation: gaps are filled with column means. When `train_years` is
    given, those means come from the training seasons only - computing them
    over every row (as this used to) lets the held-out seasons' values leak
    into the numbers the model trains on, flattering the held-out score. A
    column with no values at all in the training seasons is filled with 0.
    """
    data = training_data.copy()
    categorical_cols = set(drop_columns) | {'Team'}
    for col in data.columns:
        if col not in categorical_cols:
            data[col] = pd.to_numeric(data[col], errors='coerce')

    numeric_cols = data.select_dtypes(include=[np.number]).columns

    if train_years is not None and 'Year' in data.columns:
        fit_rows = data[data['Year'].isin(list(train_years))]
    else:
        fit_rows = data
    means = fit_rows[numeric_cols].mean().fillna(0)
    data[numeric_cols] = data[numeric_cols].fillna(means)

    return pd.get_dummies(data.drop(columns=drop_columns))


def _finish_order_relevance(position, n_grades=(5, 4, 3, 2, 1, 0)):
    """
    Graded relevance label for a learning-to-rank target, from a 1-indexed
    finishing/grid position: P1/P2/P3 each get their own grade (winning and
    podium-ing are what the model most needs to separate), P4-P10 (a race's
    points positions, or a quali's Q3 cut) share a grade, everyone else
    finishing shares a grade, and unclassified/missing gets the worst grade.
    Matches the standard graded-relevance style used in learning-to-rank
    (e.g. search-result relevance grades) rather than raw position, which
    would force the model to spend capacity distinguishing P14 from P15 -
    a distinction nobody using these predictions cares about.
    """
    p1, p2, p3, points, rest, worst = n_grades
    if pd.isna(position):
        return worst
    position = int(position)
    if position == 1:
        return p1
    if position == 2:
        return p2
    if position == 3:
        return p3
    if position <= 10:
        return points
    return rest


def prepare_ranking_features(training_data, target='Race', drop_columns=None, train_years=None):
    """
    Prepare features and graded relevance labels for a learning-to-rank
    model, grouped by race so a ranker can be trained with group=(field
    size per race) - see model.py's train_ranker.

    Unlike prepare_features (independent binary classifiers per driver),
    this keeps every driver in a race together and grades them relative to
    each other, so the resulting model naturally produces one race-relative
    ordering instead of separate uncalibrated per-driver probabilities.

    Args:
        training_data (DataFrame): Raw training data
        target (str): 'Race' (rank by finishing Position - implies both
            win and podium) or 'Quali' (rank by GridPosition, i.e. this
            session's own qualifying result)
        drop_columns (list): Columns to drop from X, in addition to the
            label columns and the Year/Circuit grouping key
        train_years (iterable): seasons the ranker will train on; imputation
            means come from these only (see _build_feature_matrix)
    Returns:
        tuple: (X, y_relevance, group_sizes, meta) where meta is a DataFrame
            with Year/Circuit/Driver/Team aligned to X's row order (for
            traceability - never fed to the model)
    """
    if target not in ('Race', 'Quali'):
        raise ValueError(f"target must be 'Race' or 'Quali', got {target!r}")

    if drop_columns is None:
        drop_columns = ['Year', 'Circuit', 'Driver', 'Position']
    drop_columns = list(drop_columns) + [c for c in LABEL_COLUMNS if c not in drop_columns]

    if target == 'Quali':
        # Same leakage reasoning as prepare_features(target='Pole'): none of
        # this is known before qualifying happens.
        drop_columns = drop_columns + ['GridPosition', 'quali_gap_to_pole',
                                        'avg_track_temp', 'avg_air_temp', 'avg_humidity', 'rain_flag']

    # Sort by race so group sizes (driver count per race) line up
    # contiguously with X's row order, as LightGBM's ranker API requires.
    data = training_data.sort_values(['Year', 'Circuit']).reset_index(drop=True)

    position_col = 'Position' if target == 'Race' else 'GridPosition'
    y = data[position_col].apply(_finish_order_relevance)

    group_sizes = data.groupby(['Year', 'Circuit'], sort=False).size().values

    X = _build_feature_matrix(data, drop_columns, train_years=train_years)
    meta = data[['Year', 'Circuit', 'Driver', 'Team']].copy()

    return X, y, group_sizes, meta


def prepare_race_prediction_features(upcoming_race, driver_lap_features, quali_results,
                                      driver_form=None, team_form=None,
                                      driver_quali_form=None, team_quali_form=None,
                                      weather=None):
    """
    Prepare features for race outcome prediction (Winner / Podium), for a
    session where qualifying has already happened (so GridPosition is known).

    Args:
        upcoming_race (dict): Information about upcoming race
        driver_lap_features (dict): Historical lap features by driver (circuit-specific)
        quali_results (DataFrame): Qualifying results
        driver_form (dict): Current rolling race-form stats per driver, from
            data_collection.get_current_form_snapshot
        team_form (dict): Current rolling race-form stats per team, from
            data_collection.get_current_form_snapshot. Used as the fallback for
            drivers with no history of their own (rookies / new grid members).
        driver_quali_form (dict): Current rolling qualifying-form stats per
            driver, from data_collection.get_current_form_snapshot. Included
            as an extra signal for race outcome (consistent quali pace is
            informative beyond just this weekend's grid slot).
        team_quali_form (dict): Same, team-level fallback for quali-form.
        weather (dict): avg_track_temp/avg_air_temp/avg_humidity/rain_flag,
            typically from data_collection.summarize_weather() applied to
            this weekend's qualifying session as a same-weekend proxy for
            race conditions (actual race weather isn't known yet). Applied
            identically to every driver, same as any other race-level
            (not driver-level) condition.
    Returns:
        DataFrame: Features for prediction
    """
    driver_form = driver_form or {}
    team_form = team_form or {}
    driver_quali_form = driver_quali_form or {}
    team_quali_form = team_quali_form or {}
    weather = weather or {}

    features = []

    for _, driver_quali in quali_results.iterrows():
        driver = driver_quali['Abbreviation']
        team = driver_quali['TeamName']
        driver_features = {
            'Driver': driver,
            'Team': team,
            'GridPosition': driver_quali['Position'],
        }

        # Add historical lap time features if available. Uses only the single
        # most recent prior year's stats, verbatim - matching exactly what
        # data_collection.build_training_dataset does when building the
        # training set's prev_* columns (`latest_prev_stats`). These two must
        # stay in lockstep: the model is trained on "last year's stat", so
        # feeding it a multi-year blend at prediction time (as an earlier
        # version of this function did, with a hardcoded [0.6, 0.3, 0.1]
        # recency weighting) is a train/predict mismatch - the model never
        # saw that blended signal during training - not a genuine improvement.
        if driver in driver_lap_features:
            last_year = max(driver_lap_features[driver], key=lambda x: x['year'])
            for stat_key, stat_value in last_year.items():
                if stat_key != 'year':
                    driver_features[f'prev_{stat_key}'] = stat_value

        # is_rookie reflects race history specifically (from the first call);
        # a driver's race and quali debut are effectively always the same
        # weekend, so this is the meaningful "new to the grid" flag.
        driver_features.update(_driver_and_team_form(driver, team, driver_form, team_form))
        quali_form_feats = _driver_and_team_form(driver, team, driver_quali_form, team_quali_form)
        quali_form_feats.pop('is_rookie', None)
        driver_features.update(quali_form_feats)

        # Qualifying gap to pole for the upcoming session
        driver_features['quali_gap_to_pole'] = np.nan

        driver_features.update(weather)

        features.append(driver_features)

    race_df = pd.DataFrame(features)

    # Fill in quali gap to pole using this session's own qualifying times
    best_times = {}
    for col in ('Q1', 'Q2', 'Q3'):
        if col in quali_results.columns:
            for _, row in quali_results.iterrows():
                t = row.get(col)
                if pd.notnull(t):
                    driver = row['Abbreviation']
                    best_times[driver] = min(best_times.get(driver, t), t)

    if best_times:
        pole_time = min(best_times.values())
        race_df['quali_gap_to_pole'] = race_df['Driver'].map(
            lambda d: (best_times[d] - pole_time).total_seconds() if d in best_times else np.nan
        )

    return race_df


def prepare_quali_prediction_features(quali_results, driver_quali_form, team_quali_form):
    """
    Prepare features for predicting an *upcoming, not-yet-run* qualifying
    session (pole position / grid order). Deliberately excludes GridPosition
    and anything derived from it - unlike prepare_race_prediction_features,
    `quali_results` here is only used as a roster (which drivers/teams are
    entered), not as a source of this weekend's grid, since predicting the
    grid is the whole point.

    Args:
        quali_results (DataFrame): a roster of entrants (Abbreviation/TeamName) -
            typically a real or proxy qualifying session's results, used only
            for the driver/team list, never for its Position column
        driver_quali_form (dict): current rolling qualifying-form per driver,
            from data_collection.get_current_form_snapshot
        team_quali_form (dict): current rolling qualifying-form per team,
            used as the rookie fallback
    Returns:
        DataFrame: Features for qualifying prediction (one row per driver)
    """
    features = []

    for _, entrant in quali_results.iterrows():
        driver = entrant['Abbreviation']
        team = entrant['TeamName']

        driver_features = {'Driver': driver, 'Team': team}
        driver_features.update(_driver_and_team_form(driver, team, driver_quali_form, team_quali_form))

        features.append(driver_features)

    return pd.DataFrame(features)


def _driver_and_team_form(driver, team, driver_form, team_form):
    """
    Look up a driver's current form, falling back to their team's current
    form when the driver has no history of their own (rookies / new grid
    members). Works for both race-form and qualifying-form dicts, since both
    share the same {driver/team: {stat_name: value}} shape.
    """
    team_stats = team_form.get(team, {})  # {} if team itself is unseen (rare)

    if driver in driver_form:
        driver_stats = driver_form[driver]
    else:
        # Rookie fallback: proxy driver-level stats with the team's, remapping
        # the 'team_' key prefix to 'driver_' so downstream consumers always
        # see a driver_recent_* key regardless of where the value came from.
        driver_stats = {k.replace('team_', 'driver_', 1): v for k, v in team_stats.items()}

    combined = {**driver_stats, **team_stats}
    combined['is_rookie'] = int(driver not in driver_form)
    return combined
