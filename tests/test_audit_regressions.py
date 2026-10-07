"""
Regression tests for the 2026-10 correctness audit:

1. Backtest leakage: predicting an already-completed race built "current
   form" from a walk over EVERY completed race, including the target race and
   later ones - so backfilled predictions (and the backtest scored from them)
   had seen the answer. `stop_before` ends the walk just before the target.
2. Duplicate jobs: find_running_job()/create_job() were separate calls, so two
   concurrent requests could both start a FastF1 fetch for the same race.
3. Raw exception text was stored as the job's error_text, which the UI shows
   verbatim.
"""
import pickle
import threading
from datetime import datetime, timedelta, timezone

import pandas as pd

import data_collection
import predict
from backend import db
from backend.services import jobs


def _cached_event(driver, team, position):
    return {
        'season_data': {driver: {}},
        'results': [{'driver': driver, 'team': team, 'position': position, 'points': 0,
                     'quali_position': position, 'dnf': 0}],
    }


def test_walk_stops_before_target_race(tmp_path, monkeypatch):
    past = pd.Timestamp((datetime.now(timezone.utc) - timedelta(days=60)).date())
    schedule = pd.DataFrame({
        'RoundNumber': [1, 2, 3],
        'EventName': ['A GP', 'B GP', 'C GP'],
        'EventDate': [past, past, past],
    })
    monkeypatch.setattr(data_collection.fastf1, 'get_event_schedule', lambda year: schedule)

    cache_path = tmp_path / 'form.pkl'
    cache = {2024: {
        'A GP': _cached_event('VER', 'Red Bull', 1),
        'B GP': _cached_event('VER', 'Red Bull', 2),
        'C GP': _cached_event('VER', 'Red Bull', 3),
    }}
    cache_path.write_bytes(pickle.dumps(cache))

    _, driver_history, *_ = data_collection._walk_season_history(
        [2024], cache_path=str(cache_path), stop_before=(2024, 'B GP'))
    assert [h['position'] for h in driver_history['VER']] == [1], \
        "history must contain only races strictly before the target"

    _, driver_history, *_ = data_collection._walk_season_history([2024], cache_path=str(cache_path))
    assert [h['position'] for h in driver_history['VER']] == [1, 2, 3]


def test_predictions_pass_target_race_as_cutoff(monkeypatch):
    captured = {}

    def fake_snapshot(years, *a, **kw):
        captured['stop_before'] = kw.get('stop_before')
        raise RuntimeError('stop here')

    monkeypatch.setattr(predict, 'get_current_form_snapshot', fake_snapshot)
    monkeypatch.setattr(predict, 'collect_lap_time_features', lambda *a, **kw: {})
    roster = pd.DataFrame({'Abbreviation': ['VER'], 'TeamName': ['RB'], 'Position': [1]})
    monkeypatch.setattr(predict, '_load_roster', lambda c, y, e: (roster, e, {}))

    for fn in (predict.predict_upcoming_race_ranked, predict.predict_qualifying_ranked):
        captured.clear()
        try:
            fn(object(), 'Some GP', 2025, 'Some GP')
        except RuntimeError:
            pass
        assert captured['stop_before'] == (2025, 'Some GP')


def test_claim_job_creates_exactly_one_job_under_concurrency(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DB_PATH', tmp_path / 'app.db')
    db.init_db()

    results = []
    barrier = threading.Barrier(12)

    def worker():
        barrier.wait()
        results.append(db.claim_job('predictions', 2026, 'Test GP'))

    threads = [threading.Thread(target=worker) for _ in range(12)]
    [t.start() for t in threads]
    [t.join() for t in threads]

    assert sum(1 for _, created in results if created) == 1
    assert len({job_id for job_id, _ in results}) == 1


def test_failed_job_error_text_hides_exception_detail(monkeypatch):
    recorded = {}
    monkeypatch.setattr(jobs.db, 'finish_job',
                        lambda job_id, status, error_text=None: recorded.update(status=status, text=error_text))
    monkeypatch.setattr(jobs.db, 'update_job_progress', lambda *a: None)

    def boom(*a, progress_cb=None):
        raise RuntimeError('Request failed with status code 403 at https://internal/secret')

    jobs._run('job1', boom)
    assert recorded['status'] == 'failed'
    assert '403' not in recorded['text'] and 'internal' not in recorded['text']


def test_lapped_finishers_are_not_dnfs():
    # Real statuses from the results table: ~17% of rows are '+N Lap(s)'/'Lapped'
    # classified finishers, which used to be counted as DNFs.
    for finished in ('Finished', 'Lapped', '+1 Lap', '+2 Laps', '+6 Laps'):
        assert data_collection.is_dnf_status(finished) is False, finished
    for dnf in ('Retired', 'Collision', 'Engine', 'Disqualified', 'Did not start', 'Accident'):
        assert data_collection.is_dnf_status(dnf) is True, dnf
