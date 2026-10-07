"""
Cheap schedule lookups (event names/dates only, not full session data) used
to resolve "the current race" and browse any season/race for the frontend.
Cached in SQLite with a 12h TTL (see db.SCHEDULE_TTL_SECONDS) since this is
safe to call on every page load - unlike a full session fetch, it's a single
small request.
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import fastf1

from config import ANALYSIS_YEARS
from data_collection import find_current_roster_event

from .. import db


def _fetch_and_cache_schedule(year):
    schedule = fastf1.get_event_schedule(year)
    schedule = schedule[schedule["RoundNumber"] > 0]
    events = [
        {
            "event": row["EventName"],
            "round": int(row["RoundNumber"]),
            "event_date": row["EventDate"].strftime("%Y-%m-%d"),
            "country": row.get("Country"),
            "location": row.get("Location"),
        }
        for _, row in schedule.iterrows()
    ]
    db.save_schedule(year, events)
    return events


def _get_schedule(year):
    cached = db.get_cached_schedule(year)
    if cached is not None:
        return cached
    return _fetch_and_cache_schedule(year)


def _fmt(e):
    if e is None:
        return None
    return {
        "event": e["event"], "round": e["round"], "year": e["year"], "eventDate": e["event_date"],
        "country": e.get("country"), "location": e.get("location"),
    }


def get_seasons():
    """2018 through the current season - matches ANALYSIS_YEARS, the range
    the models are trained on and that's already substantially cached."""
    current_year = datetime.now(timezone.utc).year
    start = min(ANALYSIS_YEARS)
    return list(range(start, current_year + 1))


def get_events(year):
    """All races in a given season - lets the frontend browse any race from
    any season, not just the current/upcoming pair."""
    return [_fmt({**e, "year": year}) for e in _get_schedule(year)]


def _find_completed_event(before_date):
    """
    Reuses data_collection.find_current_roster_event (the single source of
    truth for "most recently completed race", also used by predict.py's
    roster fallback) rather than re-deriving it here.
    """
    result = find_current_roster_event(before_date)
    if result is None:
        return None
    year, event_name = result
    events = [{**e, "year": year} for e in _get_schedule(year)]
    return next((e for e in events if e["event"] == event_name), None)


def get_current_races():
    """
    Returns {"upcoming": {...} | None, "completed": {...} | None} - the next
    race on the calendar and the most recently finished one, each
    {event, round, year, eventDate}.
    """
    today = datetime.now(timezone.utc).date()
    this_year = today.year

    events = [{**e, "year": this_year} for e in _get_schedule(this_year)]

    upcoming = None
    for e in events:
        e_date = datetime.strptime(e["event_date"], "%Y-%m-%d").date()
        if e_date >= today:
            upcoming = e
            break

    if upcoming is None:
        # Season's over for this year - peek at next year's opener
        # Next year's calendar may not be published yet - that just means
        # there's no upcoming race to show, not an error.
        try:
            next_year_events = [{**e, "year": this_year + 1} for e in _get_schedule(this_year + 1)]
        except Exception as e:
            print(f"Could not load {this_year + 1} schedule: {e}")
            next_year_events = []
        upcoming = next_year_events[0] if next_year_events else None

    completed = _find_completed_event(today)

    return {"upcoming": _fmt(upcoming), "completed": _fmt(completed)}
