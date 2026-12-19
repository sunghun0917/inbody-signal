from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from app.core.db import get_session
from app.schemas.signals import Scope
from app.services import signals


router = APIRouter(prefix="/api")


@router.get("/signals")
def get_signals(scope: Annotated[Scope, Query()]):
    with get_session() as session:
        session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        try:
            return signals.signal_list(session, scope.mode, scope.as_of)
        except signals.MissingJudgments:
            raise HTTPException(404, "이 기준일의 판정이 없습니다") from None


@router.get("/signals/{event_id}")
def get_signal(event_id: int, scope: Annotated[Scope, Query()]):
    with get_session() as session:
        session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        try:
            return signals.signal_detail(session, scope.mode, scope.as_of, event_id)
        except signals.MissingJudgments:
            raise HTTPException(404, "이 기준일의 판정이 없습니다") from None
        except signals.MissingSignal:
            raise HTTPException(404, "이 시그널을 찾을 수 없습니다") from None


@router.get("/judgment-dates")
def get_judgment_dates():
    with get_session() as session:
        return signals.available_dates(session)
