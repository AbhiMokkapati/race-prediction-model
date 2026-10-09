"""
Imputation used to fill missing values with means over EVERY row, including the
held-out seasons - so the test seasons' values leaked into the numbers the model
trained on. Means must come from the training seasons only.
"""
import numpy as np
import pandas as pd

from feature_engineering import (
    prepare_features, prepare_ranking_features, time_split_years,
)
from ranking import _time_based_group_split


def _data():
    rows = []
    for year, form in [(2021, 1.0), (2022, 3.0), (2023, 100.0)]:  # 2023 will be held out
        for i, driver in enumerate(['AAA', 'BBB']):
            rows.append({
                'Year': year, 'Circuit': 'X GP', 'Driver': driver, 'Team': 'T',
                'GridPosition': i + 1, 'Position': i + 1, 'Winner': int(i == 0),
                'Podium': 1, 'Pole': int(i == 0),
                'driver_recent_avg_finish': np.nan if (year == 2021 and i == 1) else form,
            })
    return pd.DataFrame(rows)


def test_split_years_match_the_split_the_models_use():
    years = pd.Series([2018, 2019, 2020, 2021, 2022, 2023, 2024, 2025, 2026] * 3)
    train, test = time_split_years(years)
    *_, ranker_train, ranker_test = _time_based_group_split(years, [1] * len(years))
    assert list(train) == list(ranker_train) and list(test) == list(ranker_test)


def test_classifier_features_impute_from_training_years_only():
    data = _data()
    train_years, _ = time_split_years(data['Year'])           # [2021, 2022]
    X, _ = prepare_features(data, target='Winner', train_years=train_years)
    filled = X.loc[(data['Year'] == 2021) & (data['Driver'] == 'BBB'), 'driver_recent_avg_finish'].iloc[0]
    # mean of the non-missing training-season values (1.0, 3.0, 3.0) - not
    # polluted by the held-out season's 100.0
    assert abs(filled - (1.0 + 3.0 + 3.0) / 3) < 1e-9


def test_ranker_features_impute_from_training_years_only():
    data = _data()
    train_years, _ = time_split_years(data['Year'])
    X, _, _, meta = prepare_ranking_features(data, target='Race', train_years=train_years)
    mask = (meta['Year'] == 2021) & (meta['Driver'] == 'BBB')
    assert abs(X.loc[mask.values, 'driver_recent_avg_finish'].iloc[0] - 7.0 / 3) < 1e-9


def test_without_train_years_behaviour_is_unchanged():
    data = _data()
    X, _ = prepare_features(data, target='Winner')
    filled = X.loc[(data['Year'] == 2021) & (data['Driver'] == 'BBB'), 'driver_recent_avg_finish'].iloc[0]
    assert filled > 20          # whole-data mean includes the 100.0 - the old behaviour
