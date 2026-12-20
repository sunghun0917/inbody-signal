from functools import partial
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query

from app.core.config import ROOT
from app.core.db import get_session
from app.repositories import runs
from app.schemas.signals import RunList, Scope
from app.services.collect import collect_live, start_live
from app.services.ingest import SOURCE, ingest_saved
from app.services.judging import judgment_time, save_judgments


router = APIRouter(prefix="/api/collection-runs")


@router.get("", response_model=RunList)
def get_runs(limit: Annotated[int, Query(ge=1)] = 20):
    with get_session() as session:
        return {"items": runs.recent_runs(session, limit)}


@router.post("", status_code=202)
def collect(scope: Scope, tasks: BackgroundTasks):
    if scope.mode == "현재":
        with get_session() as session:
            bind = session.get_bind()
        run_id = start_live(bind=bind)
        if run_id is None:
            raise HTTPException(409, "이미 수집 중입니다.")
        tasks.add_task(collect_live, run_id=run_id, bind=bind)
        return {"run_ids": [run_id]}
    with get_session() as session, session.begin():
        bind = session.get_bind()
        run_id = runs.start_saved_run(session, SOURCE, scope.as_of, require_idle=True)
        if run_id is None:
            raise HTTPException(409, "이미 수집 중입니다.")
    tasks.add_task(
        ingest_saved, ROOT / "data", scope.as_of, run_id=run_id, bind=bind,
        before_finish=partial(save_judgments, mode=scope.mode, as_of=judgment_time(scope.as_of)),
    )
    return {"run_ids": [run_id]}
