"""API가 실행 중일 때 한국 시각 오전 6시의 수집을 예약한다."""

import asyncio
from datetime import datetime, timedelta
import logging

from app.core.config import KST
from app.core.db import get_session
from app.repositories.runs import last_live_success
from app.services.collect import collect_live
from app.services.ingest import SOURCE


def latest_slot(now):
    local = now.astimezone(KST)
    slot = local.replace(hour=6, minute=0, second=0, microsecond=0)
    return slot if local >= slot else slot - timedelta(days=1)


def is_due(now, last_success):
    return last_success is None or last_success < latest_slot(now)


def _collect_if_due(now):
    with get_session() as session:
        if not is_due(now, last_live_success(session, SOURCE)):
            return True
        bind = session.get_bind()
    return collect_live(bind=bind)["status"] != "실행 중"


async def daily_collection(stop):
    attempted = None
    while not stop.is_set():
        now = datetime.now(KST)
        slot = latest_slot(now)
        if slot != attempted:
            try:
                if await asyncio.to_thread(_collect_if_due, now):
                    attempted = slot
            except Exception as exc:
                logging.getLogger(__name__).error("나라장터 자동 수집 처리 실패 (%s)", type(exc).__name__)
                attempted = slot
        now = datetime.now(KST)
        next_slot = latest_slot(now) + timedelta(days=1)
        delay = (next_slot - now).total_seconds() if attempted == latest_slot(now) else 30
        try:
            await asyncio.wait_for(stop.wait(), timeout=delay)
        except TimeoutError:
            pass
