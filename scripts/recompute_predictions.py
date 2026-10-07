"""
Recompute every stored race prediction with the current models and the
leak-free form window (each race only sees results strictly before it).

    python scripts/recompute_predictions.py             # 4 worker processes
    python scripts/recompute_predictions.py --workers 2
    python scripts/recompute_predictions.py --year 2025 # one season only

Resumable: a race counts as done only if its grid, win AND podium predictions
were all written after the cutoff (default: when cache/app.db.bak-before-recompute
was made), so an interrupted run picks up where it left off and redoes any race
that was cut off between its three writes. Use --all to force everything.

Run after retraining or after a change to how prediction features are built -
older stored predictions otherwise keep reflecting the old behavior, and the
backtest is scored from them.
"""
import argparse
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import matplotlib
matplotlib.use("Agg")


def _recompute(year, event):
    from backend.services.predictions import compute_predictions
    try:
        compute_predictions(year, event)
        return year, event, None
    except Exception as e:
        traceback.print_exc()
        return year, event, repr(e)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--year", type=int, default=None)
    ap.add_argument("--all", action="store_true", help="recompute even races already redone")
    ap.add_argument("--since", type=float, default=None,
                    help="epoch seconds; predictions newer than this count as done")
    args = ap.parse_args()

    from backend import db
    from config import ANALYSIS_YEARS
    from data_collection import get_current_form_snapshot

    db.init_db()
    with db.get_conn() as conn:
        rows = conn.execute("SELECT DISTINCT year, event FROM predictions ORDER BY year, event").fetchall()
    targets = [(r["year"], r["event"]) for r in rows if args.year in (None, r["year"])]

    cutoff = args.since
    backup = ROOT / "cache" / "app.db.bak-before-recompute"
    if cutoff is None and backup.exists():
        cutoff = backup.stat().st_mtime
    if not args.all and cutoff is not None:
        def redone(year, event):
            times = [(db.get_prediction(year, event, k) or {}).get("computed_at", 0)
                     for k in ("grid", "win", "podium")]
            return min(times) > cutoff
        remaining = [t for t in targets if not redone(*t)]
        print(f"{len(targets) - len(remaining)} races already redone - skipping them.")
        targets = remaining
    print(f"Recomputing {len(targets)} races with {args.workers} workers...")

    # Warm the shared form cache once, here, so workers only ever read it
    # instead of racing to write newly completed races into it.
    get_current_form_snapshot(ANALYSIS_YEARS)

    start, done, failed = time.time(), 0, []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(_recompute, y, e) for y, e in targets]
        for f in as_completed(futures):
            y, e, err = f.result()
            done += 1
            if err:
                failed.append((y, e, err))
            elapsed = time.time() - start
            eta = elapsed / done * (len(targets) - done)
            print(f"[{done}/{len(targets)}] {y} {e}: {'FAILED ' + err if err else 'ok'} "
                  f"(elapsed {elapsed/60:.1f}m, ~{eta/60:.1f}m left)", flush=True)

    print(f"\nDone: {len(targets) - len(failed)} recomputed, {len(failed)} failed.")
    for y, e, err in failed:
        print(f"  FAILED {y} {e}: {err}")


if __name__ == "__main__":
    main()
