"""
Driver headshot photos with background removed, sourced directly from
FastF1's HeadshotUrl (official F1.com media - used only within this local
app, not redistributed) rather than a name-search against Wikipedia, which
could occasionally mismatch a driver.

Fetched lazily, in a background thread, the first time a season's stats are
computed - never blocking the stats response. A missing/failed photo just
means the frontend falls back to the existing team-color swatch, not a
broken app.
"""
import threading
from pathlib import Path

import requests

PHOTO_CACHE_DIR = Path(__file__).resolve().parent.parent.parent / "cache" / "driver_photos"

try:
    from rembg import remove as _rembg_remove
    _REMBG_AVAILABLE = True
except Exception:
    _REMBG_AVAILABLE = False


def photo_path(driver_code):
    return PHOTO_CACHE_DIR / f"{driver_code}.png"


def has_photo(driver_code):
    return photo_path(driver_code).exists()


def fetch_driver_photo(driver_code, headshot_url):
    """Downloads and background-removes one driver's headshot, caching it to
    disk. Safe to call repeatedly - skips work if already cached."""
    if not headshot_url or has_photo(driver_code):
        return

    PHOTO_CACHE_DIR.mkdir(parents=True, exist_ok=True)

    try:
        resp = requests.get(headshot_url, timeout=15)
        resp.raise_for_status()
        image_bytes = resp.content
    except Exception as e:
        print(f"Could not download photo for {driver_code}: {e}")
        return

    if _REMBG_AVAILABLE:
        try:
            image_bytes = _rembg_remove(image_bytes)
        except Exception as e:
            print(f"Background removal failed for {driver_code}, using original image: {e}")
    else:
        print(f"rembg not available - saving {driver_code}'s photo with its original background")

    with open(photo_path(driver_code), "wb") as f:
        f.write(image_bytes)


def _fetch_all(payload):
    for row in payload:
        fetch_driver_photo(row["driver"], row.get("headshotUrl"))


def fetch_photos_for_season_async(payload):
    """Fire-and-forget: kicks off photo fetching for every driver in a
    season-stats payload on a background thread, returning immediately."""
    threading.Thread(target=_fetch_all, args=(payload,), daemon=True).start()
