from fastapi import APIRouter, BackgroundTasks, HTTPException

from ..services.backtest import compute_race_backtest, compute_season_backtest, compute_all_time_backtest
from ..services.jobs import start_backfill_job
from ..services.schedule import get_events

router = APIRouter(prefix="/backtest", tags=["backtest"])


@router.get("/{year}/{event}")
def race_backtest(year: int, event: str):
    result = compute_race_backtest(year, event)
    if result is None:
        raise HTTPException(
            status_code=404,
            detail="This race isn't backtestable yet - needs both cached predictions and actual results",
        )
    return result


@router.get("/{year}")
def season_backtest(year: int):
    schedule_events = [e["event"] for e in get_events(year)]
    return compute_season_backtest(year, schedule_events=schedule_events)


@router.get("")
def all_time_backtest():
    return compute_all_time_backtest()


@router.post("/{year}/backfill")
def backfill(year: int, background_tasks: BackgroundTasks):
    job_id = start_backfill_job(background_tasks, year)
    return {"jobId": job_id}
