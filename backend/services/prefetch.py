"""
Eagerly warms the cache for the common case (today's upcoming/last-completed
race, current season stats) as soon as the backend starts, so opening the
app to its default view usually finds everything already computed instead
of showing a fetch-in-progress banner. Only triggered by the user starting
the app (called once from main.py's startup event) - never a background
schedule while the app isn't running.

Reuses the exact same job-tracking (`jobs._run`) as the on-demand refresh
endpoints, just launched via a plain thread since there's no HTTP request
here to hang a FastAPI BackgroundTasks off of.
"""
import threading

from .. import db
from .jobs import _run
from .predictions import compute_predictions, get_cached_predictions
from .replay import build_replay, get_cached_replay
from .driver_stats import compute_season_stats, get_cached_season_stats
from .results import fetch_and_save_results, get_cached_results
from .schedule import get_current_races


def _maybe_start(kind, year, event, fn, *args):
    if db.find_running_job(kind, year, event):
        return
    job_id = db.create_job(kind, year, event)
    threading.Thread(target=_run, args=(job_id, fn, *args), daemon=True).start()


def prefetch_common_data():
    races = get_current_races()
    upcoming = races.get("upcoming")
    completed = races.get("completed")

    if upcoming and get_cached_predictions(upcoming["year"], upcoming["event"]) is None:
        _maybe_start("predictions", upcoming["year"], upcoming["event"],
                      compute_predictions, upcoming["year"], upcoming["event"])

    if completed:
        if get_cached_predictions(completed["year"], completed["event"]) is None:
            _maybe_start("predictions", completed["year"], completed["event"],
                          compute_predictions, completed["year"], completed["event"])
        if get_cached_replay(completed["year"], completed["event"]) is None:
            _maybe_start("replay", completed["year"], completed["event"],
                          build_replay, completed["year"], completed["event"])
        if get_cached_results(completed["year"], completed["event"]) is None:
            # Persists the actual outcome as soon as a race finishes, so
            # backtest/historical-trend data backfills itself on the next
            # backend startup after a race - no manual "refresh results" click needed.
            _maybe_start("results", completed["year"], completed["event"],
                          fetch_and_save_results, completed["year"], completed["event"])

    current_year = (upcoming or completed or {}).get("year")
    if current_year and get_cached_season_stats(current_year) is None:
        _maybe_start("season_stats", current_year, "", compute_season_stats, current_year)
