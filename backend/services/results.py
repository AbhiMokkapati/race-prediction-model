"""
Actual race outcomes (finishing position, points, status) for a COMPLETED
race, pulled from FastF1's session.results - the same source driver_stats.py
already uses for season summaries. Cached in SQLite (race_results table) so
backtesting predictions against reality doesn't need a network round-trip
every time.
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from data_collection import _load_session

from .. import db


def fetch_and_save_results(year, event, progress_cb=None):
    def progress(msg):
        if progress_cb:
            progress_cb(msg)

    progress(f"Loading race results for {event} {year}...")
    race = _load_session(year, event, "R")
    results = race.results
    if results is None or results.empty:
        raise ValueError(f"No results available yet for {event} {year} - race may not be complete")

    payload = []
    for _, res in results.iterrows():
        position = res["Position"]
        grid_pos = res.get("GridPosition")
        payload.append({
            "driver": res["Abbreviation"],
            "team": res["TeamName"],
            "finishPosition": int(position) if pd.notnull(position) else None,
            "gridPosition": int(grid_pos) if pd.notnull(grid_pos) else None,
            "points": float(res.get("Points", 0) or 0),
            "status": res.get("Status"),
        })

    db.save_race_results(year, event, payload)
    progress("Done.")
    return payload


def get_cached_results(year, event):
    cached = db.get_race_results(year, event)
    return cached["data"] if cached else None
