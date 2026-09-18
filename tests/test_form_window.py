"""
Regression tests for the stale "current form" window found in the 2026-09
correctness audit: predict.py's four prediction entry points built
`prev_years = range(2018, year)` and passed it straight to
get_current_form_snapshot, which excludes `year` itself - so a driver's
"recent form" never reflected any race already run in the season currently
being predicted, and got progressively staler the later in the season a
prediction was made. These tests pin the range actually passed to
get_current_form_snapshot to include the current year.
"""
import numpy as np
import pandas as pd

import predict


def _empty_roster():
    return pd.DataFrame({'Abbreviation': ['VER'], 'TeamName': ['Red Bull Racing'], 'Position': [1]})


def _patched(monkeypatch, fn_name):
    """Patch every network/model-touching dependency of a predict.py function
    except get_current_form_snapshot, whose call arguments we want to inspect,
    and collect_lap_time_features (also inspected in one test)."""
    captured = {}

    def fake_form_snapshot(years, *a, **kw):
        captured['years'] = years
        return {}, {}, {}, {}

    monkeypatch.setattr(predict, 'get_current_form_snapshot', fake_form_snapshot)
    monkeypatch.setattr(predict, 'collect_lap_time_features', lambda *a, **kw: {})
    monkeypatch.setattr(predict, '_load_roster',
                         lambda circuit, year, event: (_empty_roster(), event, {}))
    monkeypatch.setattr(predict, 'prepare_race_prediction_features',
                         lambda *a, **kw: pd.DataFrame({'Driver': ['VER'], 'Team': ['Red Bull Racing'],
                                                         'GridPosition': [1]}))
    monkeypatch.setattr(predict, 'prepare_quali_prediction_features',
                         lambda *a, **kw: pd.DataFrame({'Driver': ['VER'], 'Team': ['Red Bull Racing']}))
    return captured


class _FakeModel:
    feature_names_in_ = []

    def predict(self, X):
        return np.array([1.0] * len(X))

    def predict_proba(self, X):
        return np.array([[0.0, 1.0]] * len(X))


def test_predict_upcoming_race_ranked_includes_current_season(monkeypatch):
    captured = _patched(monkeypatch, 'predict_upcoming_race_ranked')
    predict.predict_upcoming_race_ranked(_FakeModel(), 'Test Circuit', 2026, 'Test GP')
    years = list(captured['years'])
    assert 2026 in years, (
        "get_current_form_snapshot must be called with the current season "
        "included - races already run this year would otherwise be invisible "
        "to the 'recent form' features"
    )


def test_predict_upcoming_race_includes_current_season(monkeypatch):
    captured = _patched(monkeypatch, 'predict_upcoming_race')
    predict.predict_upcoming_race(_FakeModel(), 'Test Circuit', 2026, 'Test GP')
    assert 2026 in list(captured['years'])


def test_predict_qualifying_ranked_includes_current_season(monkeypatch):
    captured = _patched(monkeypatch, 'predict_qualifying_ranked')
    predict.predict_qualifying_ranked(_FakeModel(), 'Test Circuit', 2026, 'Test GP')
    assert 2026 in list(captured['years'])


def test_predict_qualifying_includes_current_season(monkeypatch):
    captured = _patched(monkeypatch, 'predict_qualifying')
    predict.predict_qualifying(_FakeModel(), 'Test Circuit', 2026, 'Test GP')
    assert 2026 in list(captured['years'])
