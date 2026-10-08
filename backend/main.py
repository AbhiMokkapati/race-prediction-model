import matplotlib
matplotlib.use("Agg")  # headless: predict.py/track_visualization.py import pyplot

import logging
import os
import threading
import time
from collections import defaultdict, deque

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles

from . import db
from .routers import backtest, jobs, predictions, races, replay, stats
from .services.prefetch import prefetch_common_data
from .services.driver_photos import PHOTO_CACHE_DIR
from .services.snapshot import READ_ONLY, seed_from_snapshot

# The hosted (read-only) deploy is public - don't advertise the interactive
# API explorer there.
app = FastAPI(
    title="F1 Prediction API",
    docs_url=None if READ_ONLY else "/docs",
    redoc_url=None if READ_ONLY else "/redoc",
    openapi_url=None if READ_ONLY else "/openapi.json",
)

logger = logging.getLogger("uvicorn.error")


@app.exception_handler(RequestValidationError)
async def _invalid_request(request, exc):
    # FastAPI's default 422 body spells out field names and parser messages.
    return JSONResponse({"detail": "That request wasn't valid."}, status_code=422)


@app.exception_handler(Exception)
async def _unexpected_error(request, exc):
    # Full traceback goes to the server log; the client only gets this.
    logger.error("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse({"detail": "Something went wrong. Please try again."}, status_code=500)


app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)

RATE_LIMIT_WINDOW_SECONDS = 60
RATE_LIMIT_PER_IP = int(os.environ.get("RATE_LIMIT_PER_IP", "120"))
RATE_LIMIT_GLOBAL = int(os.environ.get("RATE_LIMIT_GLOBAL", "1500"))
_hits = defaultdict(deque)
_global_hits = deque()
_hits_lock = threading.Lock()


def _client_ip(request):
    # Behind Vercel's rewrite + Render's proxy the TCP peer is always a proxy;
    # the original client is the left-most X-Forwarded-For entry. (Spoofable,
    # which is why a global cap backs up the per-IP one.)
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _over_limit(ip, now):
    cutoff = now - RATE_LIMIT_WINDOW_SECONDS
    with _hits_lock:
        for q in (_global_hits, _hits[ip]):
            while q and q[0] < cutoff:
                q.popleft()
        if len(_global_hits) >= RATE_LIMIT_GLOBAL or len(_hits[ip]) >= RATE_LIMIT_PER_IP:
            return True
        _global_hits.append(now)
        _hits[ip].append(now)
        # Drop idle IPs so the table can't grow without bound
        if len(_hits) > 5000:
            for k in [k for k, q in _hits.items() if not q or q[-1] < cutoff]:
                del _hits[k]
        return False


if READ_ONLY:
    # Hosted deploy: data is computed locally and shipped as a snapshot
    # (scripts/publish_snapshot.py), so anything that would recompute is off.
    @app.middleware("http")
    async def block_writes(request, call_next):
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            return JSONResponse({"detail": "Read-only deployment"}, status_code=403)
        return await call_next(request)

    @app.middleware("http")
    async def rate_limit(request, call_next):
        if request.url.path != "/api/health" and _over_limit(_client_ip(request), time.monotonic()):
            return JSONResponse({"detail": "Too many requests"}, status_code=429,
                                headers={"Retry-After": str(RATE_LIMIT_WINDOW_SECONDS)})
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
