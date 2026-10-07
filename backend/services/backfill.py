"""
Walks a whole season's schedule and fills in whatever's missing for
backtesting - cached predictions (reusing the exact same held-out-safe
compute_predictions used for the current race, which is legitimate for past
races too since qualifying's real grid is already known) and cached actual
results. Skips anything already cached, so re-running a backfill after a new
race completes only does the incremental work.
"""
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from .predictions import compute_predictions, get_cached_predictions
from .results import fetch_and_save_results, get_cached_results
from .schedule import get_events


def backfill_season(year, progress_cb=None):
    def progress(msg):
        if progress_cb:
            progress_cb(msg)

    today = datetime.now(timezone.utc).date()
    events = [
        e for e in get_events(year)
        if datetime.strptime(e["eventDate"], "%Y-%m-%d").date() < today
    ]
    total = len(events)

    for i, e in enumerate(events, start=1):
        event_name = e["event"]
        prefix = f"[{i}/{total}] {event_name}"

        if get_cached_predictions(year, event_name) is None:
            progress(f"{prefix}: computing predictions...")
            try:
                compute_predictions(year, event_name)
            except Exception:
                traceback.print_exc()
                progress(f"{prefix}: predictions failed - skipping")
                continue

        if get_cached_results(year, event_name) is None:
            progress(f"{prefix}: fetching actual results...")
            try:
                fetch_and_save_results(year, event_name)
            except Exception:
                traceback.print_exc()
                progress(f"{prefix}: results failed")

    progress(f"Backfill complete - {total} races processed.")
