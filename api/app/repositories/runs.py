from datetime import datetime

from sqlalchemy import select, text, update

from app.core.config import KST
from app.models.tables import CollectionRun


def lock_ingest(session):
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext('inbody:ingest:g2b'))"))


def _lock_admission(session):
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext('inbody:collection-start'))"))


def start_saved_run(session, source, until, *, require_idle=False):
    _lock_admission(session)
    if require_idle and session.scalar(select(CollectionRun.id).where(CollectionRun.status == "실행 중").limit(1)):
        return None
    run = CollectionRun(
        source=source, from_saved=True, status="실행 중",
        query={"until": until.isoformat()} if until else None,
        started_at=datetime.now(KST),
    )
    session.add(run)
    session.flush()
    return run.id


def close_interrupted_saved_runs(session):
    _lock_admission(session)
    lock_ingest(session)
    session.execute(update(CollectionRun).where(CollectionRun.from_saved, CollectionRun.status == "실행 중").values(
        status="실패", failed_count=CollectionRun.failed_count + 1,
        error="서버가 종료되어 저장본 수집이 중단됐습니다.", finished_at=datetime.now(KST),
    ))


def recent_runs(session, limit):
    return session.scalars(select(CollectionRun).order_by(CollectionRun.started_at.desc(), CollectionRun.id.desc())
                           .limit(limit)).all()


def running_saved_run(session, source, run_id):
    run = session.get(CollectionRun, run_id)
    if run and run.source == source and run.from_saved and run.status == "실행 중":
        return run
    return None


def finish_run(run, counts, errors):
    for field, value in counts.items():
        setattr(run, field, value)
    succeeded = counts["new_count"] + counts["changed_count"] + counts["duplicate_count"]
    run.status = ("일부 실패" if succeeded else "실패") if errors else "성공"
    run.error = "\n".join(dict.fromkeys(errors)) or None
    run.finished_at = datetime.now(KST)
    return {"run_id": run.id, "status": run.status, **counts, "error": run.error}

