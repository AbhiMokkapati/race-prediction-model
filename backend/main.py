import matplotlib
matplotlib.use("Agg")  # headless: predict.py/track_visualization.py import pyplot

import os

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles

from . import db
from .routers import backtest, jobs, predictions, races, replay, stats
from .services.prefetch import prefetch_common_data
from .services.driver_photos import PHOTO_CACHE_DIR
from .services.snapshot import READ_ONLY, seed_from_snapshot

app = FastAPI(title="F1 Prediction API")

app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)

if READ_ONLY:
    # Hosted deploy: data is computed locally and shipped as a snapshot
    # (scripts/publish_snapshot.py), so anything that would recompute is off.
    @app.middleware("http")
    async def block_writes(request, call_next):
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            return JSONResponse({"detail": "Read-only deployment"}, status_code=403)
        return await call_next(request)

# Driver headshots (background removed) are cached to disk by driver_photos.py
# and served directly as static files - the directory must exist before
# StaticFiles mounts it, even if it's still empty at startup.
PHOTO_CACHE_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/api/drivers/photos", StaticFiles(directory=PHOTO_CACHE_DIR), name="driver_photos")


@app.on_event("startup")
def on_startup():
    if READ_ONLY:
        seed_from_snapshot()
    db.init_db()
    db.fail_orphaned_jobs()
    if not READ_ONLY:
        prefetch_common_data()


@app.get("/api/health")
def health():
    return {"status": "ok"}


app.include_router(races.router, prefix="/api")
app.include_router(predictions.router, prefix="/api")
app.include_router(replay.router, prefix="/api")
app.include_router(jobs.router, prefix="/api")
app.include_router(stats.router, prefix="/api")
app.include_router(backtest.router, prefix="/api")
