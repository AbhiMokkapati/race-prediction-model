"""
Refresh predictions locally and publish them to the hosted (read-only) app.

    python scripts/publish_snapshot.py            # compute missing data, write deploy/ snapshot
    python scripts/publish_snapshot.py --push     # ...and commit + push (Render/Vercel redeploy)
    python scripts/publish_snapshot.py --no-compute   # just re-snapshot the current DB

Computing mirrors backend/services/prefetch.py (upcoming + last completed
race, current season stats) but runs synchronously so the snapshot is
complete when it's written.
"""
import argparse
import gzip
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import matplotlib
matplotlib.use("Agg")

from backend import db  # noqa: E402
from backend.services.driver_photos import PHOTO_CACHE_DIR  # noqa: E402

DEPLOY_DIR = ROOT / "deploy"


def compute_missing():
    from backend.services.driver_stats import compute_season_stats, get_cached_season_stats
    from backend.services.predictions import compute_predictions, get_cached_predictions
    from backend.services.replay import build_replay, get_cached_replay
    from backend.services.results import fetch_and_save_results, get_cached_results
    from backend.services.schedule import get_current_races

    db.init_db()
    races = get_current_races()
    upcoming, completed = races.get("upcoming"), races.get("completed")

    def step(label, cached, fn, *args):
        """One failing step (e.g. FastF1 missing circuit info for a replay)
        shouldn't stop the rest of the snapshot from being built."""
        if cached(*args) is not None:
            return
        print(f"{label}...")
        try:
            fn(*args)
        except Exception as e:
            print(f"  SKIPPED - {label} failed: {e!r}")

    if upcoming:
        y, e = upcoming["year"], upcoming["event"]
        step(f"Predicting {y} {e}", get_cached_predictions, compute_predictions, y, e)

    if completed:
        y, e = completed["year"], completed["event"]
        step(f"Predicting {y} {e}", get_cached_predictions, compute_predictions, y, e)
        step(f"Fetching results {y} {e}", get_cached_results, fetch_and_save_results, y, e)
        step(f"Building replay {y} {e}", get_cached_replay, build_replay, y, e)

    year = (upcoming or completed or {}).get("year")
    if year:
        step(f"Computing {year} season stats", get_cached_season_stats, compute_season_stats, year)


def write_snapshot():
    DEPLOY_DIR.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "app.db"
        # Online backup = consistent copy even if the local app is running
        src, dst = sqlite3.connect(db.DB_PATH), sqlite3.connect(copy)
        src.backup(dst)
        # Transient job rows are meaningless on the host
        dst.execute("DELETE FROM jobs")
        dst.commit()
        dst.execute("VACUUM")
        src.close()
        dst.close()
        with open(copy, "rb") as f_in, gzip.open(DEPLOY_DIR / "app.db.gz", "wb", compresslevel=9) as f_out:
            shutil.copyfileobj(f_in, f_out)

    photos_out = DEPLOY_DIR / "driver_photos"
    photos_out.mkdir(exist_ok=True)
    for photo in PHOTO_CACHE_DIR.glob("*.png"):
        shutil.copy2(photo, photos_out / photo.name)

    size = (DEPLOY_DIR / "app.db.gz").stat().st_size / 1024 / 1024
    print(f"Wrote deploy/ snapshot ({size:.1f} MB compressed DB)")


def push():
    subprocess.run(["git", "add", "deploy"], cwd=ROOT, check=True)
    if subprocess.run(["git", "diff", "--cached", "--quiet", "--", "deploy"], cwd=ROOT).returncode == 0:
        print("Snapshot unchanged - nothing to push")
        return
    subprocess.run(["git", "commit", "-m", "Update prediction snapshot", "--", "deploy"], cwd=ROOT, check=True)
    subprocess.run(["git", "push"], cwd=ROOT, check=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-compute", action="store_true")
    ap.add_argument("--push", action="store_true")
    args = ap.parse_args()
    if not args.no_compute:
        compute_missing()
    write_snapshot()
    if args.push:
        push()
