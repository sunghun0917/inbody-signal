from datetime import datetime

from sqlalchemy import text

from app.core.config import KST
from app.models.tables import CollectionRun


def lock_ingest(session):
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext('inbody:ingest:g2b'))"))


def start_saved_run(session, source, until):
    run = CollectionRun(
        source=source, from_saved=True, status="실행 중",
        query={"until": until.isoformat()} if until else None,
        started_at=datetime.now(KST),
    )
    session.add(run)
    session.flush()
    return run.id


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

