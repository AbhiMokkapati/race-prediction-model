"""
Wraps predict.py/model.py's race-order and qualifying-order rankers
(ranking.py) for the API - these replaced the earlier independent Winner/
Podium/Pole classifiers, since a ranker naturally produces one race-relative
ordering instead of per-driver probabilities that needed a post-hoc
normalization hack to look like a coherent field. See ranking.py's module
docstring. The classifier model files (model.pkl / model_podium.pkl /
model_pole.pkl) and predict_upcoming_race()/predict_qualifying() are left in
place, unused here, as a rollback path.

Caches results in SQLite (backend/db.py) so a normal page load is a cheap
read; the expensive FastF1 pull only happens when compute_predictions() is
explicitly invoked by a background job (see services/jobs.py).
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from model import load_model
from predict import predict_upcoming_race_ranked, predict_qualifying_ranked

from .. import db

MODEL_FILES = {"race": "model_race_ranker.pkl", "quali": "model_quali_ranker.pkl"}


def _project_root():
    return Path(__file__).resolve().parent.parent.parent


def _load_models():
    root = _project_root()
    return {
        name: load_model(str(root / filename))
        for name, filename in MODEL_FILES.items()
    }


def _grid_payload(grid_df):
    """Already sorted correctly by PredictedGridPosition (single metric)."""
    # PredictedGridPosition is always a valid int (it's the sorted row index
    # + 1, never sourced from raw data), but PoleProbability is derived from
    # the ranker's raw scores over that driver's features - degenerate to
    # NaN in the same rare all-features-missing scenario _sorted_payload
    # guards against, so guard it here too rather than crashing the whole
    # grid-prediction job over one driver.
    return [
        {
            "driver": row["Driver"],
            "team": row["Team"],
            "poleProbability": None if pd.isna(row["PoleProbability"]) else float(row["PoleProbability"]),
            "predictedGridPosition": int(row["PredictedGridPosition"]),
        }
        for _, row in grid_df.iterrows()
    ]


def _sorted_payload(race_df, prob_col, position_col_out):
    """
    Independently re-sort the race outcome frame by the given probability
    column, so Win and Podium each get their own correctly-ordered list
    instead of sharing one Win-sorted order (the bug the dashboard had).
    """
    sorted_df = race_df.sort_values(prob_col, ascending=False).reset_index(drop=True)
    out = []
    for i, (_, row) in enumerate(sorted_df.iterrows(), start=1):
        grid_position = row["GridPosition"]
        out.append({
            "driver": row["Driver"],
            "team": row["Team"],
            # Occasionally missing for a driver pulled in via the roster
            # fallback (e.g. no recorded qualifying position in that
            # session) - genuinely unknown, not an error, so pass through
            # null rather than crashing on int(NaN).
            "gridPosition": None if pd.isna(grid_position) else int(grid_position),
            "probability": float(row[prob_col]),
            position_col_out: i,
        })
    return out


def compute_predictions(year, event, progress_cb=None):
    """
    Runs the real prediction pipeline for (year, event) and caches the
    result. Returns the three payloads (grid, win, podium).
    """
    def progress(msg):
        if progress_cb:
            progress_cb(msg)

    progress("Loading trained models...")
    models = _load_models()

    progress("Predicting qualifying (pole / grid order)...")
    grid_df = predict_qualifying_ranked(models["quali"], event, year, event)
    grid_payload = _grid_payload(grid_df)
    db.save_prediction(year, event, "grid", grid_payload)

    progress("Predicting race outcome (win / podium)...")
    race_df = predict_upcoming_race_ranked(models["race"], event, year, event)

    win_payload = _sorted_payload(race_df, "WinProbability", "winRank")
    db.save_prediction(year, event, "win", win_payload)

    podium_payload = _sorted_payload(race_df, "PodiumProbability", "podiumRank")
    db.save_prediction(year, event, "podium", podium_payload)

    progress("Done.")
    return {"grid": grid_payload, "win": win_payload, "podium": podium_payload}


def get_cached_predictions(year, event):
    """Returns cached {grid, win, podium} payloads, or None if any are missing."""
    grid = db.get_prediction(year, event, "grid")
    win = db.get_prediction(year, event, "win")
    podium = db.get_prediction(year, event, "podium")
    if grid is None or win is None or podium is None:
        return None
    return {"grid": grid["data"], "win": win["data"], "podium": podium["data"],
            "computedAt": max(grid["computed_at"], win["computed_at"], podium["computed_at"])}
