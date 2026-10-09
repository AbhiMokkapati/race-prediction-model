"""
Retrain the rankers used by the app plus the rollback classifiers.

    python scripts/retrain_all.py                  # rebuild the dataset (4 workers, resumable), then train
    python scripts/retrain_all.py --reuse-dataset  # train from the existing training_data.csv (minutes)

Rebuild the dataset when the underlying data or features changed (bump the form
cache version in data_collection.py if a cached form feature's meaning changed);
reuse it when only the training/imputation code changed.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import matplotlib
matplotlib.use("Agg")

import main  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--reuse-dataset", action="store_true")
    args = ap.parse_args()

    main.train_rankers(reuse_dataset=args.reuse_dataset, workers=4)
    main.train(reuse_dataset=True)  # reads the CSV the line above just wrote/reused
