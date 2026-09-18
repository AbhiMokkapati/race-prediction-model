from fastapi import APIRouter, BackgroundTasks, HTTPException

from ..services.driver_stats import get_cached_season_stats
from ..services.jobs import start_season_stats_job

router = APIRouter(prefix="/stats", tags=["stats"])


@router.get("/{year}")
def get_season_stats(year: int):
    result = get_cached_season_stats(year)
    if result is None:
        raise HTTPException(status_code=404, detail="No cached season stats yet")
    return result


@router.post("/{year}/refresh")
def refresh_season_stats(year: int, background_tasks: BackgroundTasks):
    job_id = start_season_stats_job(background_tasks, year)
    return {"jobId": job_id}
