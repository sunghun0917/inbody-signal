from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query

from app.core.db import get_session
from app.repositories import runs
from app.schemas.signals import RunList, Scope
from app.services.collect import collect_sources, start_sources


router = APIRouter(prefix="/api/collection-runs")


@router.get("", response_model=RunList)
def get_runs(limit: Annotated[int, Query(ge=1)] = 20):
    with get_session() as session:
        return {"items": runs.recent_runs(session, limit)}


@router.post("", status_code=202)
def collect(scope: Scope, tasks: BackgroundTasks):
    until = scope.as_of if scope.mode == "재생" else None
    with get_session() as session:
        bind = session.get_bind()
    run_ids = start_sources(bind=bind, until=until)
    if run_ids is None:
        raise HTTPException(409, "이미 수집 중입니다.")
    tasks.add_task(collect_sources, run_ids=run_ids, bind=bind, until=until)
    return {"run_ids": list(run_ids.values())}
