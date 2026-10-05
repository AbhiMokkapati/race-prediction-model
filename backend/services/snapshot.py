"""
Read-only hosted mode. Predictions are computed on the developer's machine
(which has the multi-GB FastF1 cache) and shipped as a snapshot under
deploy/ by scripts/publish_snapshot.py. On boot the hosted backend unpacks
that snapshot into its (ephemeral) disk and never recomputes anything.
"""
import gzip
import os
import shutil
from pathlib import Path

from .. import db
from .driver_photos import PHOTO_CACHE_DIR

READ_ONLY = os.environ.get("READ_ONLY") == "1"

ROOT = Path(__file__).resolve().parent.parent.parent
SNAPSHOT_DIR = ROOT / "deploy"
SNAPSHOT_DB = SNAPSHOT_DIR / "app.db.gz"
SNAPSHOT_PHOTOS = SNAPSHOT_DIR / "driver_photos"


def seed_from_snapshot():
    # fastf1.Cache.enable_cache("./cache") (data_collection.py) needs the dir to exist
    (ROOT / "cache").mkdir(exist_ok=True)
    db.DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    if SNAPSHOT_DB.exists():
        with gzip.open(SNAPSHOT_DB, "rb") as src, open(db.DB_PATH, "wb") as dst:
            shutil.copyfileobj(src, dst)
    else:
        print(f"No snapshot at {SNAPSHOT_DB} - starting with an empty database")

    if SNAPSHOT_PHOTOS.exists():
        PHOTO_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        for photo in SNAPSHOT_PHOTOS.glob("*.png"):
            shutil.copy2(photo, PHOTO_CACHE_DIR / photo.name)
