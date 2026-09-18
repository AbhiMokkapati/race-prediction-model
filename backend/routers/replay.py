from fastapi import APIRouter, BackgroundTasks, HTTPException

from ..services.jobs import start_replay_job
from ..services.replay import get_cached_replay

router = APIRouter(prefix="/replay", tags=["replay"])


@router.get("/{year}/{event}")
def get_replay(year: int, event: str):
    result = get_cached_replay(year, event)
    if result is None:
        raise HTTPException(status_code=404, detail="No cached replay for this race yet")
    return result


@router.post("/{year}/{event}/build")
def build_replay(year: int, event: str, background_tasks: BackgroundTasks):
    job_id = start_replay_job(background_tasks, year, event)
    return {"jobId": job_id}
