import json
import os
import sqlite3
import time
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(os.environ.get("F1_DB_PATH") or Path(__file__).resolve().parent.parent / "cache" / "app.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS predictions (
    year INTEGER NOT NULL,
    event TEXT NOT NULL,
    kind TEXT NOT NULL,           -- 'grid' | 'race'
    payload_json TEXT NOT NULL,
    computed_at REAL NOT NULL,
    PRIMARY KEY (year, event, kind)
);

CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,           -- 'predictions' | 'replay'
    year INTEGER NOT NULL,
    event TEXT NOT NULL,
    status TEXT NOT NULL,         -- 'running' | 'done' | 'failed'
    progress_text TEXT NOT NULL DEFAULT '',
    error_text TEXT,
    created_at REAL NOT NULL,
    finished_at REAL
);

CREATE TABLE IF NOT EXISTS schedule_cache (
    year INTEGER NOT NULL,
    event TEXT NOT NULL,
    round INTEGER,
    event_date TEXT,
    country TEXT,
    location TEXT,
    checked_at REAL NOT NULL,
    PRIMARY KEY (year, event)
);

CREATE TABLE IF NOT EXISTS replays (
    year INTEGER NOT NULL,
    event TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    computed_at REAL NOT NULL,
    PRIMARY KEY (year, event)
);

CREATE TABLE IF NOT EXISTS season_stats (
    year INTEGER PRIMARY KEY,
    payload_json TEXT NOT NULL,
    computed_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS race_results (
    year INTEGER NOT NULL,
    event TEXT NOT NULL,
    driver TEXT NOT NULL,
    team TEXT NOT NULL,
    finish_position INTEGER,
    grid_position INTEGER,
    points REAL,
    status TEXT,
    computed_at REAL NOT NULL,
    PRIMARY KEY (year, event, driver)
);
"""


@contextmanager
def get_conn():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with get_conn() as conn:
        conn.executescript(SCHEMA)
        # Migrate schedule_cache for existing databases created before
        # country/location were added - CREATE TABLE IF NOT EXISTS above
        # doesn't touch an already-existing table's columns. Existing rows
        # would otherwise sit there with NULL country/location until the
        # normal 12h cache TTL happens to expire - just wipe the cache
        # instead so it's refetched (with the new columns) immediately.
        existing_cols = {row["name"] for row in conn.execute("PRAGMA table_info(schedule_cache)")}
        migrated = False
        for col in ("country", "location"):
            if col not in existing_cols:
                conn.execute(f"ALTER TABLE schedule_cache ADD COLUMN {col} TEXT")
                migrated = True
        if migrated:
            conn.execute("DELETE FROM schedule_cache")


# ---------------------------------------------------------------- predictions

def get_prediction(year, event, kind):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT payload_json, computed_at FROM predictions WHERE year=? AND event=? AND kind=?",
            (year, event, kind),
        ).fetchone()
    if row is None:
        return None
    return {"data": json.loads(row["payload_json"]), "computed_at": row["computed_at"]}


def get_predicted_events(year, kind="win"):
    """Events in a season that already have a cached prediction of the given
    kind - used to find races that are backtestable without recomputing."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT DISTINCT event FROM predictions WHERE year=? AND kind=?", (year, kind)
        ).fetchall()
    return [r["event"] for r in rows]


def save_prediction(year, event, kind, payload):
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO predictions (year, event, kind, payload_json, computed_at)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(year, event, kind) DO UPDATE SET
                 payload_json=excluded.payload_json, computed_at=excluded.computed_at""",
            (year, event, kind, json.dumps(payload), time.time()),
        )


# ---------------------------------------------------------------- replays

def get_replay(year, event):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT payload_json, computed_at FROM replays WHERE year=? AND event=?",
            (year, event),
        ).fetchone()
    if row is None:
        return None
    return {"data": json.loads(row["payload_json"]), "computed_at": row["computed_at"]}


def save_replay(year, event, payload):
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO replays (year, event, payload_json, computed_at)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(year, event) DO UPDATE SET
                 payload_json=excluded.payload_json, computed_at=excluded.computed_at""",
            (year, event, json.dumps(payload), time.time()),
        )


# ---------------------------------------------------------------- season stats

def get_season_stats(year):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT payload_json, computed_at FROM season_stats WHERE year=?",
            (year,),
        ).fetchone()
    if row is None:
        return None
    return {"data": json.loads(row["payload_json"]), "computed_at": row["computed_at"]}


def save_season_stats(year, payload):
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO season_stats (year, payload_json, computed_at)
               VALUES (?, ?, ?)
               ON CONFLICT(year) DO UPDATE SET
                 payload_json=excluded.payload_json, computed_at=excluded.computed_at""",
            (year, json.dumps(payload), time.time()),
        )


# ---------------------------------------------------------------- jobs

def create_job(kind, year, event):
    job_id = uuid.uuid4().hex[:12]
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO jobs (id, kind, year, event, status, progress_text, created_at)
               VALUES (?, ?, ?, ?, 'running', 'Starting...', ?)""",
            (job_id, kind, year, event, time.time()),
        )
    return job_id


def update_job_progress(job_id, progress_text):
    with get_conn() as conn:
        conn.execute("UPDATE jobs SET progress_text=? WHERE id=?", (progress_text, job_id))


def finish_job(job_id, status, error_text=None):
    with get_conn() as conn:
        conn.execute(
            "UPDATE jobs SET status=?, error_text=?, finished_at=? WHERE id=?",
            (status, error_text, time.time(), job_id),
        )


def get_job(job_id):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    return dict(row) if row else None


def fail_orphaned_jobs():
    """Jobs run as in-process BackgroundTasks, so nothing can be 'running'
    across a process restart - any row still marked running when this starts
    up belongs to a background task that died with the previous process
    and will never call finish_job. Left alone, find_running_job() would
    keep handing out that dead job's id forever, so the frontend polls a
    progress_text that never changes again."""
    with get_conn() as conn:
        conn.execute(
            "UPDATE jobs SET status='failed', error_text='Interrupted by server restart', finished_at=? "
            "WHERE status='running'",
            (time.time(),),
        )


_JOB_CLAIM_LOCK = threading.Lock()


def claim_job(kind, year, event):
    """Atomically 'find the running job for this race, else create one' -
    separate find_running_job()/create_job() calls let two concurrent requests
    (e.g. a double-fired effect) both see nothing running and both start a
    duplicate FastF1 fetch. Returns (job_id, created)."""
    with _JOB_CLAIM_LOCK:
        existing = find_running_job(kind, year, event)
        if existing:
            return existing, False
        return create_job(kind, year, event), True


def find_running_job(kind, year, event):
    """Avoid launching a duplicate job if one is already in flight for this race."""
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id FROM jobs WHERE kind=? AND year=? AND event=? AND status='running' "
            "ORDER BY created_at DESC LIMIT 1",
            (kind, year, event),
        ).fetchone()
    return row["id"] if row else None


# ---------------------------------------------------------------- race results (actual outcomes)

def save_race_results(year, event, results):
    """results: list of {driver, team, finishPosition, gridPosition, points, status}"""
    now = time.time()
    with get_conn() as conn:
        conn.execute("DELETE FROM race_results WHERE year=? AND event=?", (year, event))
        conn.executemany(
            """INSERT INTO race_results
               (year, event, driver, team, finish_position, grid_position, points, status, computed_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [(year, event, r["driver"], r["team"], r.get("finishPosition"), r.get("gridPosition"),
              r.get("points"), r.get("status"), now) for r in results],
        )


def get_race_results(year, event):
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT driver, team, finish_position, grid_position, points, status, computed_at "
            "FROM race_results WHERE year=? AND event=? ORDER BY finish_position",
            (year, event),
        ).fetchall()
    if not rows:
        return None
    return {
        "data": [
            {"driver": r["driver"], "team": r["team"], "finishPosition": r["finish_position"],
             "gridPosition": r["grid_position"], "points": r["points"], "status": r["status"]}
            for r in rows
        ],
        "computed_at": rows[0]["computed_at"],
    }


def get_results_events(year):
    """(event) list for a season that already have stored actual results -
    used to know which races are backtestable without a network round-trip."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT DISTINCT event FROM race_results WHERE year=?", (year,)
        ).fetchall()
    return [r["event"] for r in rows]


def get_all_results_years():
    """Every year that has at least one race with stored actual results -
    the set of seasons the all-time backtest trend can be computed over."""
    with get_conn() as conn:
        rows = conn.execute("SELECT DISTINCT year FROM race_results ORDER BY year").fetchall()
    return [r["year"] for r in rows]


# ---------------------------------------------------------------- schedule cache

SCHEDULE_TTL_SECONDS = 12 * 60 * 60  # schedule data changes rarely; refresh twice a day at most


def get_cached_schedule(year):
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT event, round, event_date, country, location, checked_at "
            "FROM schedule_cache WHERE year=? ORDER BY round",
            (year,),
        ).fetchall()
    if not rows:
        return None
    if time.time() - rows[0]["checked_at"] > SCHEDULE_TTL_SECONDS:
        return None
    return [dict(r) for r in rows]


def save_schedule(year, events):
    """events: list of {event, round, event_date, country, location}"""
    now = time.time()
    with get_conn() as conn:
        conn.execute("DELETE FROM schedule_cache WHERE year=?", (year,))
        conn.executemany(
            "INSERT INTO schedule_cache (year, event, round, event_date, country, location, checked_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(year, e["event"], e["round"], e["event_date"], e.get("country"), e.get("location"), now)
             for e in events],
        )
