"""
Rebuild the training dataset from scratch (new form-cache version, so DNF
history is recomputed) and retrain the rankers used by the app plus the
rollback classifiers.

    python scripts/retrain_all.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import matplotlib
matplotlib.use("Agg")

import main  # noqa: E402

if __name__ == "__main__":
    main.train_rankers(reuse_dataset=False, workers=4)  # rebuilds (4 worker processes, resumable) + saves training_data.csv
    main.train(reuse_dataset=True)
