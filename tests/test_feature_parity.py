"""
Regression tests for the train/predict lap-history feature mismatch found in
the 2026-09 correctness audit: prepare_race_prediction_features() used to
build prev_* lap-time columns as a hardcoded [0.6, 0.3, 0.1]-weighted blend
of the 3 most recent prior years, while data_collection.build_training_dataset
(the function that actually builds what the model is TRAINED on) only ever
used the single most recent prior year's stats verbatim. The model was
trained on one distribution and evaluated on a different one at inference
time - these tests pin prediction-time behavior to match training-time
behavior exactly, using the same multi-year synthetic history for both.
"""
import pandas as pd
import pytest

from feature_engineering import prepare_race_prediction_features


def _quali_results(drivers):
    return pd.DataFrame({
        'Abbreviation': drivers,
        'TeamName': ['Team A'] * len(drivers),
        'Position': list(range(1, len(drivers) + 1)),
    })


def _multi_year_history(driver):
    """Three years of lap stats for one driver, each year clearly distinct
    so a same-value coincidence can't hide a blending bug."""
    return {
        driver: [
            {'year': 2023, 'mean_lap_time': 90.0, 'median_lap_time': 89.0,
             'std_lap_time': 1.0, 'min_lap_time': 88.0, 'lap_time_range': 3.0,
             'consistency': 0.011},
            {'year': 2022, 'mean_lap_time': 100.0, 'median_lap_time': 99.0,
             'std_lap_time': 2.0, 'min_lap_time': 95.0, 'lap_time_range': 6.0,
             'consistency': 0.02},
            {'year': 2021, 'mean_lap_time': 110.0, 'median_lap_time': 109.0,
             'std_lap_time': 3.0, 'min_lap_time': 100.0, 'lap_time_range': 9.0,
             'consistency': 0.03},
        ]
    }


def test_prev_lap_stats_use_only_the_single_latest_prior_year():
    """This is the exact scenario data_collection.build_training_dataset
    produces for the training set (`latest_prev_stats = max(prev_years_stats,
    key=lambda x: x['year'])`, then every stat copied verbatim) - prediction
    time must build the identical value, not a multi-year blend."""
    driver_lap_features = _multi_year_history('VER')
    quali_results = _quali_results(['VER'])

    race_df = prepare_race_prediction_features(
        upcoming_race={'year': 2024, 'event': 'Test GP', 'circuit': 'Test'},
        driver_lap_features=driver_lap_features,
        quali_results=quali_results,
    )

    row = race_df.iloc[0]
    # Must equal 2023 (the latest prior year) exactly - a [0.6, 0.3, 0.1]
    # blend across 2023/2022/2021 would give mean_lap_time = 95.0, not 90.0.
    assert row['prev_mean_lap_time'] == pytest.approx(90.0)
    assert row['prev_median_lap_time'] == pytest.approx(89.0)
    assert row['prev_std_lap_time'] == pytest.approx(1.0)
    assert row['prev_min_lap_time'] == pytest.approx(88.0)
    assert row['prev_lap_time_range'] == pytest.approx(3.0)
    assert row['prev_consistency'] == pytest.approx(0.011)


def test_prev_lap_stats_missing_when_driver_has_no_history():
    """A driver with zero prior lap-time history should get no prev_* lap
    columns at all (not a blend collapsing to NaN/0), matching training-time
    behavior for a genuinely-unseen driver."""
    quali_results = _quali_results(['ROOKIE'])

    race_df = prepare_race_prediction_features(
        upcoming_race={'year': 2024, 'event': 'Test GP', 'circuit': 'Test'},
        driver_lap_features={},
        quali_results=quali_results,
    )

    assert 'prev_mean_lap_time' not in race_df.columns
