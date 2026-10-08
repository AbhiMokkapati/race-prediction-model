"""
Compares stored predictions against stored actual results (backend/db.py's
`predictions` and `race_results` tables) to score model accuracy - no new
FastF1 calls here, this is pure arithmetic over data both other pipelines
already cached. Three grains:

  - compute_race_backtest: one race, driver-by-driver comparison
  - compute_season_backtest: one season, aggregated + a per-race trend list
  - compute_all_time_backtest: every season with data, one point per season

A race only counts as backtestable once BOTH its predictions and its actual
results are cached - schedule_service.get_current_races's "completed" plus
prefetch's auto-fetch (see services/prefetch.py) keeps that pair filled in
as races finish.
"""
import json
from pathlib import Path

from .. import db

MODEL_META_PATH = Path(__file__).resolve().parent.parent.parent / "model_meta.json"


def held_out_years():
    """Seasons the current models never saw in training (written by
    main.train_rankers). Scoring a model on seasons it trained on measures
    memorization, so the backtest reports the two groups separately.
    Returns None if unknown (no metadata file)."""
    try:
        meta = json.loads(MODEL_META_PATH.read_text())
        return {int(y) for y in meta["heldOutYears"]}
    except (OSError, ValueError, KeyError):
        return None


def _race_summary(year, event):
    """Returns None if this race isn't backtestable yet (missing either
    predictions or actual results)."""
    results = db.get_race_results(year, event)
    win = db.get_prediction(year, event, "win")
    podium = db.get_prediction(year, event, "podium")
    grid = db.get_prediction(year, event, "grid")
    if results is None or win is None:
        return None

    actual_by_driver = {r["driver"]: r for r in results["data"]}

    predicted_winner = win["data"][0]["driver"] if win["data"] else None
    actual_winner = next((r["driver"] for r in results["data"] if r["finishPosition"] == 1), None)
    winner_correct = predicted_winner is not None and predicted_winner == actual_winner

    podium_hits = None
    if podium is not None:
        predicted_podium = {r["driver"] for r in podium["data"] if r["podiumRank"] <= 3}
        actual_podium = {r["driver"] for r in results["data"] if r["finishPosition"] and r["finishPosition"] <= 3}
        podium_hits = len(predicted_podium & actual_podium)

    grid_mae = None
    pole_correct = None
    if grid is not None:
        errors = []
        for row in grid["data"]:
            actual = actual_by_driver.get(row["driver"])
            if actual and actual["gridPosition"] is not None:
                errors.append(abs(row["predictedGridPosition"] - actual["gridPosition"]))
        if errors:
            grid_mae = round(sum(errors) / len(errors), 2)

        predicted_pole = next((r["driver"] for r in grid["data"] if r["predictedGridPosition"] == 1), None)
        actual_pole = next((r["driver"] for r in results["data"] if r["gridPosition"] == 1), None)
        pole_correct = predicted_pole is not None and predicted_pole == actual_pole

    return {
        "year": year, "event": event,
        "winnerCorrect": winner_correct,
        "predictedWinner": predicted_winner, "actualWinner": actual_winner,
        "podiumHits": podium_hits,
        "poleCorrect": pole_correct,
        "gridMae": grid_mae,
    }


def _driver_table(year, event):
    """Per-driver predicted-vs-actual rows for a single race's detail view."""
    results = db.get_race_results(year, event)
    win = db.get_prediction(year, event, "win")
    podium = db.get_prediction(year, event, "podium")
    grid = db.get_prediction(year, event, "grid")
    if results is None or win is None:
        return None

    win_by_driver = {r["driver"]: r for r in win["data"]}
    podium_by_driver = {r["driver"]: r for r in podium["data"]} if podium else {}
    grid_by_driver = {r["driver"]: r for r in grid["data"]} if grid else {}

    rows = []
    for actual in results["data"]:
        d = actual["driver"]
        w = win_by_driver.get(d)
        p = podium_by_driver.get(d)
        g = grid_by_driver.get(d)
        rows.append({
            "driver": d, "team": actual["team"],
            "actualFinish": actual["finishPosition"], "actualGrid": actual["gridPosition"],
            "actualPoints": actual["points"], "actualStatus": actual["status"],
            "predictedWinRank": w["winRank"] if w else None,
            "winProbability": w["probability"] if w else None,
            "predictedPodiumRank": p["podiumRank"] if p else None,
            "podiumProbability": p["probability"] if p else None,
            "predictedGrid": g["predictedGridPosition"] if g else None,
        })
    rows.sort(key=lambda r: (r["actualFinish"] is None, r["actualFinish"]))
    return rows


def _is_held_out(year):
    held = held_out_years()
    return None if held is None else year in held


def compute_race_backtest(year, event):
    summary = _race_summary(year, event)
    if summary is None:
        return None
    summary["heldOut"] = _is_held_out(year)
    summary["drivers"] = _driver_table(year, event)
    return summary


def compute_season_backtest(year, schedule_events=None):
    """
    schedule_events: ordered list of event names for the season (for a
    stable, round-order trend line). Falls back to whatever order the DB
    returns if not supplied.
    """
    candidate_events = set(db.get_results_events(year)) & set(db.get_predicted_events(year, "win"))
    if schedule_events:
        ordered = [e for e in schedule_events if e in candidate_events]
    else:
        ordered = sorted(candidate_events)

    races = [r for r in (_race_summary(year, e) for e in ordered) if r is not None]
    if not races:
        return {"year": year, "races": [], "raceCount": 0, "heldOut": _is_held_out(year)}

    n = len(races)
    winner_acc = sum(1 for r in races if r["winnerCorrect"]) / n
    podium_rates = [r["podiumHits"] for r in races if r["podiumHits"] is not None]
    pole_flags = [r["poleCorrect"] for r in races if r["poleCorrect"] is not None]
    grid_maes = [r["gridMae"] for r in races if r["gridMae"] is not None]

    return {
        "year": year,
        "heldOut": _is_held_out(year),
        "raceCount": n,
        "winnerAccuracy": round(winner_acc, 3),
        "avgPodiumHits": round(sum(podium_rates) / len(podium_rates), 2) if podium_rates else None,
        "poleAccuracy": round(sum(pole_flags) / len(pole_flags), 3) if pole_flags else None,
        "avgGridMae": round(sum(grid_maes) / len(grid_maes), 2) if grid_maes else None,
        "races": races,
    }


def _pooled(seasons):
    """Race-weighted winner accuracy over a group of seasons."""
    races = sum(s["raceCount"] for s in seasons)
    if not races:
        return {"raceCount": 0, "winnerAccuracy": None, "years": []}
    weighted = sum(s["winnerAccuracy"] * s["raceCount"] for s in seasons)
    return {"raceCount": races, "winnerAccuracy": round(weighted / races, 3),
            "years": [s["year"] for s in seasons]}


def compute_all_time_backtest():
    years = db.get_all_results_years()
    seasons = [compute_season_backtest(year) for year in years]
    seasons = [s for s in seasons if s["raceCount"] > 0]

    total_races = sum(s["raceCount"] for s in seasons)
    overall = _pooled(seasons)["winnerAccuracy"]

    # In-sample seasons flatter the model; only held-out ones are an honest
    # estimate of how it does on races it hasn't seen.
    split = None
    if held_out_years() is not None:
        split = {
            "heldOut": _pooled([s for s in seasons if s["heldOut"]]),
            "trainedOn": _pooled([s for s in seasons if not s["heldOut"]]),
        }

    return {
        "seasons": seasons,
        "totalRaces": total_races,
        "overallWinnerAccuracy": overall,
        "split": split,
    }
