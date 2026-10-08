"""
The backtest used to average every season together, including seasons the
models trained on - an in-sample number that read as real accuracy. It now
reports held-out and trained-on seasons separately (model_meta.json says which
is which; main.train_rankers writes it).
"""
import json

from backend import db
from backend.services import backtest


def _seed(year, event, predicted_winner, actual_winner):
    db.save_prediction(year, event, "win", [
        {"driver": predicted_winner, "team": "T", "gridPosition": 1, "probability": 1.0, "winRank": 1}])
    db.save_race_results(year, event, [
        {"driver": actual_winner, "team": "T", "finishPosition": 1, "gridPosition": 1, "points": 25, "status": "Finished"}])


def test_all_time_backtest_separates_held_out_from_trained(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "app.db")
    db.init_db()
    meta = tmp_path / "model_meta.json"
    meta.write_text(json.dumps({"trainedYears": [2023], "heldOutYears": [2024]}))
    monkeypatch.setattr(backtest, "MODEL_META_PATH", meta)

    _seed(2023, "A GP", "VER", "VER")   # trained season: right
    _seed(2023, "B GP", "VER", "VER")   # trained season: right
    _seed(2024, "A GP", "VER", "HAM")   # held-out season: wrong
    _seed(2024, "B GP", "VER", "VER")   # held-out season: right

    r = backtest.compute_all_time_backtest()
    assert r["overallWinnerAccuracy"] == 0.75           # the misleading blended number
    assert r["split"]["trainedOn"]["winnerAccuracy"] == 1.0
    assert r["split"]["heldOut"]["winnerAccuracy"] == 0.5
    assert r["split"]["heldOut"]["years"] == [2024]
    assert {s["year"]: s["heldOut"] for s in r["seasons"]} == {2023: False, 2024: True}
    assert backtest.compute_race_backtest(2024, "A GP")["heldOut"] is True


def test_missing_metadata_reports_unknown_not_a_guess(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "app.db")
    db.init_db()
    monkeypatch.setattr(backtest, "MODEL_META_PATH", tmp_path / "does_not_exist.json")
    _seed(2024, "A GP", "VER", "VER")

    r = backtest.compute_all_time_backtest()
    assert r["split"] is None
    assert r["seasons"][0]["heldOut"] is None
