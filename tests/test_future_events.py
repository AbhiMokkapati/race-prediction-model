"""
Regression test for the retrain stall found after the 2026-09 audit: bulk
data collection tried to load sessions for races that hadn't happened yet,
and _load_session's rate-limit retry loop (up to 40 x 60s) can't tell "future
race, will never have data" from "temporarily rate limited", so each future
race burned up to 40 minutes. Loops must skip future events up front.
"""
from datetime import datetime, timedelta, timezone

import pandas as pd

from data_collection import _is_future_event


def _row(days_from_today):
    date = datetime.now(timezone.utc) + timedelta(days=days_from_today)
    return pd.Series({'EventDate': pd.Timestamp(date.date())})


def test_past_event_is_not_future():
    assert _is_future_event(_row(-30)) is False


def test_upcoming_event_is_future():
    assert _is_future_event(_row(30)) is True


def test_missing_date_is_treated_as_not_future():
    assert _is_future_event(pd.Series({'EventDate': pd.NaT})) is False
    assert _is_future_event(pd.Series({})) is False
