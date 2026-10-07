"""
BackgroundTasks-based job runner. No Celery/Redis - this is a single local
user, so an in-process background task plus a SQLite-backed status row is
enough for the UI to poll instead of blocking on a slow FastF1 fetch.
"""
import traceback

from .. import db
from .predictions import compute_predictions
from .replay import build_replay
from .driver_stats import compute_season_stats
from .results import fetch_and_save_results
from .backfill import backfill_season


USER_FACING_JOB_ERROR = "We couldn't load this data right now. Please try again in a few minutes."


def _run(job_id, fn, *args):
    try:
        fn(*args, progress_cb=lambda msg: db.update_job_progress(job_id, msg))
        db.finish_job(job_id, "done")
    except Exception as e:
        traceback.print_exc()
        # Full detail stays in the server log; the UI shows this job's
        # error_text verbatim, so it must never carry a raw exception string.
        db.finish_job(job_id, "failed", error_text=USER_FACING_JOB_ERROR)


def start_predictions_job(background_tasks, year, event):
    """Returns an existing running job's id if one is already in flight for
    this race, otherwise starts a new one and returns its id."""
    job_id, created = db.claim_job("predictions", year, event)
    if not created:
        return job_id
    background_tasks.add_task(_run, job_id, compute_predictions, year, event)
    return job_id


def start_replay_job(background_tasks, year, event):
    job_id, created = db.claim_job("replay", year, event)
    if not created:
        return job_id
    background_tasks.add_task(_run, job_id, build_replay, year, event)
    return job_id


def start_results_job(background_tasks, year, event):
    job_id, created = db.claim_job("results", year, event)
    if not created:
        return job_id
    background_tasks.add_task(_run, job_id, fetch_and_save_results, year, event)
    return job_id


def start_backfill_job(background_tasks, year):
    """Backfills predictions + actual results for every past race in a
    season that's missing either, so backtesting has data to work with."""
    job_id, created = db.claim_job("backfill", year, "")
    if not created:
        return job_id
    background_tasks.add_task(_run, job_id, backfill_season, year)
    return job_id


def start_season_stats_job(background_tasks, year):
    """Season stats have no single 'event' - the jobs table's event column is
    just left empty for this job kind."""
    job_id, created = db.claim_job("season_stats", year, "")
    if not created:
        return job_id
    background_tasks.add_task(_run, job_id, compute_season_stats, year)
    return job_id
