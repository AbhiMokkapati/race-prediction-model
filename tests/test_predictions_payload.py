"""
Regression tests for the NaN-crash bugs found in the 2026-09 correctness
audit: a driver pulled in via the roster fallback (predict.py's
_load_roster) can have no recorded qualifying position for that session,
which flows through as NaN in GridPosition/PredictedGridPosition/
PoleProbability. backend/services/predictions.py's payload builders used to
crash the whole prediction job on int(nan) - _sorted_payload was fixed
first, then the same class of bug was found (and fixed) in its sibling
_grid_payload, which had no guard at all. These tests cover both, since a
bug found once in a sibling function is exactly the kind that hides
unfixed in the other one.
"""
import math

import pandas as pd

from backend.services.predictions import _grid_payload, _sorted_payload


def test_sorted_payload_handles_missing_grid_position():
    race_df = pd.DataFrame({
        'Driver': ['VER', 'HAM'],
        'Team': ['Red Bull Racing', 'Ferrari'],
        'GridPosition': [1, float('nan')],
        'WinProbability': [0.7, 0.3],
    })

    payload = _sorted_payload(race_df, 'WinProbability', 'winRank')

    by_driver = {row['driver']: row for row in payload}
    assert by_driver['VER']['gridPosition'] == 1
    assert by_driver['HAM']['gridPosition'] is None


def test_grid_payload_handles_missing_pole_probability():
    grid_df = pd.DataFrame({
        'Driver': ['VER', 'HAM'],
        'Team': ['Red Bull Racing', 'Ferrari'],
        'PoleProbability': [0.8, float('nan')],
        'PredictedGridPosition': [1, 2],
    })

    payload = _grid_payload(grid_df)

    by_driver = {row['driver']: row for row in payload}
    assert by_driver['VER']['poleProbability'] == 0.8
    assert by_driver['HAM']['poleProbability'] is None
    # PredictedGridPosition is always a clean int (a sorted row index + 1 -
    # never sourced from raw/possibly-missing data), so no None case here.
    assert by_driver['HAM']['predictedGridPosition'] == 2


def test_sorted_payload_with_no_missing_values_is_unaffected():
    race_df = pd.DataFrame({
        'Driver': ['VER'],
        'Team': ['Red Bull Racing'],
        'GridPosition': [1],
        'PodiumProbability': [0.9],
    })

    payload = _sorted_payload(race_df, 'PodiumProbability', 'podiumRank')

    assert payload[0]['gridPosition'] == 1
    assert not math.isnan(payload[0]['probability'])
