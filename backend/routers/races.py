from fastapi import APIRouter, BackgroundTasks, HTTPException

from ..services.schedule import get_current_races, get_events, get_seasons
from ..services.results import get_cached_results
from ..services.jobs import start_results_job

router = APIRouter(prefix="/races", tags=["races"])


@router.get("/current")
def current_races():
    return get_current_races()


@router.get("/seasons")
def seasons():
    return get_seasons()


@router.get("/{year}")
def events_for_year(year: int):
    return get_events(year)


@router.get("/{year}/{event}/results")
def get_results(year: int, event: str):
    result = get_cached_results(year, event)
    if result is None:
        raise HTTPException(status_code=404, detail="No cached actual results for this race yet")
    return result


@router.post("/{year}/{event}/results/refresh")
def refresh_results(year: int, event: str, background_tasks: BackgroundTasks):
    job_id = start_results_job(background_tasks, year, event)
    return {"jobId": job_id}
