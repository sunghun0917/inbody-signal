from datetime import date, datetime, time
from hashlib import sha256
import json

from sqlalchemy import select, text

from app.core.config import KST
from app.models.tables import CollectionRun, Document


def start_run(session, source, started_at, from_saved):
    run = CollectionRun(source=source, started_at=started_at, from_saved=from_saved, status="실행 중")
    session.add(run)
    session.flush()
    return run


def lock_document(session, key):
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"inbody:web:{key}"})


def save_document(session, run, record):
    key = record["url"]
    versions = session.scalars(select(Document).where(Document.key == key)).all()
    content = {field: record[field] for field in ("status", "title", "body", "date")}
    content_hash = sha256(json.dumps(content, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    if any(version.content_hash == content_hash for version in versions):
        return "duplicate_count"
    published_at = datetime.combine(date.fromisoformat(record["date"]), time.min, KST) if record["date"] else None
    checked_at = datetime.fromisoformat(record["checked_at"])
    session.add(Document(
        run_id=run.id, source_type=record["source_type"], key=key, content_hash=content_hash,
        title=record["title"], url=key, status=record["status"], body=record["body"],
        raw={"publisher": record["publisher"]} if record["publisher"] else None,
        published_at=published_at, visible_at=checked_at if versions else published_at,
        collected_at=checked_at,
    ))
    return "changed_count" if versions else "new_count"
