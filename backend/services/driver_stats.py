"""
Season-summary driver stats: for every driver who raced in a given season,
wins/podiums/poles/points/average finish/average grid across that season's
races. Walks the full season schedule (same retry/cache-friendly
_load_session used everywhere else), so the first run for a season is slow
and later runs are fast thanks to FastF1's HTTP cache.
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import fastf1
from data_collection import _load_session

from .. import db
from .driver_photos import fetch_photos_for_season_async


def compute_season_stats(year, progress_cb=None):
    def progress(msg):
        if progress_cb:
            progress_cb(msg)

    progress(f"Loading {year} season schedule...")
    schedule = fastf1.get_event_schedule(year)
    schedule = schedule[schedule["RoundNumber"] > 0].sort_values("RoundNumber")
    # Skip rounds that haven't happened yet - they have no session data, so
    # loading them just burns through FastF1's rate-limit retries (up to 40
    # attempts x 60s backoff each) for a result that's guaranteed to fail.
    schedule = schedule[schedule["EventDate"] < pd.Timestamp.now()]

    stats = {}

    for _, event in schedule.iterrows():
        event_name = event["EventName"]
        progress(f"Processing {event_name}...")

        try:
            race = _load_session(year, event_name, "R")
            results = race.results
            if results is None or results.empty:
                continue
        except Exception as e:
            print(f"Error loading race for {event_name} {year}: {e}")
            continue

        try:
            quali = _load_session(year, event_name, "Q")
            quali_results = quali.results.set_index("Abbreviation")
        except Exception:
            quali_results = None

        for _, res in results.iterrows():
            driver = res["Abbreviation"]
            team = res["TeamName"]
            position = res["Position"]
            points = res.get("Points", 0) or 0
            grid_pos = res.get("GridPosition")

            entry = stats.setdefault(driver, {
                "driver": driver, "team": team, "full_name": None, "headshot_url": None,
                "races": 0, "wins": 0, "podiums": 0,
                "poles": 0, "points": 0.0, "finish_sum": 0.0, "finish_count": 0,
                "grid_sum": 0.0, "grid_count": 0,
            })
            entry["team"] = team  # most recent team wins - handles mid-season swaps
            entry["full_name"] = res.get("FullName") or entry["full_name"]
            entry["headshot_url"] = res.get("HeadshotUrl") or entry["headshot_url"]
            entry["races"] += 1
            entry["points"] += float(points)

            if pd.notnull(position):
                entry["finish_sum"] += float(position)
                entry["finish_count"] += 1
                if position == 1:
                    entry["wins"] += 1
                if position <= 3:
                    entry["podiums"] += 1

            if pd.notnull(grid_pos):
                entry["grid_sum"] += float(grid_pos)
                entry["grid_count"] += 1

            if quali_results is not None and driver in quali_results.index:
                if quali_results.loc[driver]["Position"] == 1:
                    entry["poles"] += 1

    progress("Building season stats payload...")
    payload = []
    for e in stats.values():
        payload.append({
            "driver": e["driver"],
            "team": e["team"],
            "fullName": e["full_name"],
            "headshotUrl": e["headshot_url"],
            "races": e["races"],
            "wins": e["wins"],
            "podiums": e["podiums"],
            "poles": e["poles"],
            "points": round(e["points"], 1),
            "avgFinish": round(e["finish_sum"] / e["finish_count"], 2) if e["finish_count"] else None,
            "avgGrid": round(e["grid_sum"] / e["grid_count"], 2) if e["grid_count"] else None,
        })
    payload.sort(key=lambda d: d["points"], reverse=True)

    db.save_season_stats(year, payload)
    fetch_photos_for_season_async(payload)  # fire-and-forget, doesn't block this job
    progress("Done.")
    return payload


def get_cached_season_stats(year):
    cached = db.get_season_stats(year)
    return cached["data"] if cached else None
