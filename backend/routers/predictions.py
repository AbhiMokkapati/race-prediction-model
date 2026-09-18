from fastapi import APIRouter, BackgroundTasks, HTTPException

from ..services.jobs import start_predictions_job
from ..services.predictions import get_cached_predictions

router = APIRouter(prefix="/predictions", tags=["predictions"])


@router.get("/{year}/{event}")
def get_predictions(year: int, event: str):
    result = get_cached_predictions(year, event)
    if result is None:
        raise HTTPException(status_code=404, detail="No cached predictions for this race yet")
    return result


@router.post("/{year}/{event}/refresh")
def refresh_predictions(year: int, event: str, background_tasks: BackgroundTasks):
    job_id = start_predictions_job(background_tasks, year, event)
    return {"jobId": job_id}
