from datetime import datetime

from sqlalchemy import select, text, update

from app.core.config import KST
from app.models.tables import CollectionRun


def lock_ingest(session):
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext('inbody:ingest:g2b'))"))


def _lock_admission(session):
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext('inbody:collection-start'))"))


def start_saved_run(session, source, until, *, require_idle=False):
    return _start_run(session, source, True, {"until": until.isoformat()} if until else None, require_idle)


def start_live_run(session, source):
    return _start_run(session, source, False, None, True)


def start_collection(session, sources, saved_sources, until):
    _lock_admission(session)
    if session.scalar(select(CollectionRun.id).where(CollectionRun.status == "실행 중").limit(1)):
        return None
    return {
        source: _start_run(session, source, source in saved_sources,
                           {"until": until.isoformat()} if until else None, False)
        for source in sources
    }


def _start_run(session, source, from_saved, query, require_idle):
    _lock_admission(session)
    if require_idle and session.scalar(select(CollectionRun.id).where(CollectionRun.status == "실행 중").limit(1)):
        return None
    run = CollectionRun(
        source=source, from_saved=from_saved, status="실행 중", query=query,
        started_at=datetime.now(KST),
    )
    session.add(run)
    session.flush()
    return run.id


def close_interrupted_runs(session):
    _lock_admission(session)
    lock_ingest(session)
    session.execute(update(CollectionRun).where(CollectionRun.status == "실행 중").values(
        status="실패", failed_count=CollectionRun.failed_count + 1,
        error="서버가 종료되어 수집이 중단됐습니다.", finished_at=datetime.now(KST),
    ))


def recent_runs(session, limit):
    return session.scalars(select(CollectionRun).order_by(CollectionRun.started_at.desc(), CollectionRun.id.desc())
                           .limit(limit)).all()


def record_case_search(session, run_id, stats):
    run = session.get(CollectionRun, run_id)
    run.query = (run.query or {}) | {"case_search": stats}


def running_saved_run(session, source, run_id):
    return running_run(session, source, run_id, from_saved=True)


def running_run(session, source, run_id, *, from_saved):
    run = session.get(CollectionRun, run_id)
    if run and run.source == source and run.from_saved == from_saved and run.status == "실행 중":
        return run
    return None


def last_live_success(session, source):
    return session.scalar(select(CollectionRun.started_at).where(
        CollectionRun.source == source, CollectionRun.from_saved.is_(False), CollectionRun.status == "성공",
    ).order_by(CollectionRun.started_at.desc()).limit(1))


def last_live_completion(session, source):
    return session.scalar(select(CollectionRun.finished_at).where(
        CollectionRun.source == source, CollectionRun.from_saved.is_(False),
        CollectionRun.status.in_(("성공", "일부 실패")), CollectionRun.finished_at.is_not(None),
    ).order_by(CollectionRun.finished_at.desc()).limit(1))


def finish_run(run, counts, errors, *, defer=False):
    for field, value in counts.items():
        setattr(run, field, value)
    succeeded = counts["new_count"] + counts["changed_count"] + counts["duplicate_count"]
    status = ("일부 실패" if succeeded else "실패") if errors else "성공"
    run.error = "\n".join(dict.fromkeys(errors)) or None
    if not defer:
        run.status = status
        run.finished_at = datetime.now(KST)
    return {"run_id": run.id, "status": status, **counts, "error": run.error}

