from datetime import date, datetime, time
from hashlib import sha256
import json

from sqlalchemy import select, text, update

from app.core.config import KST
from app.models.tables import Document, Stage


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
    for version in versions:
        if (published_at and version.published_at and checked_at == version.collected_at
                and version.title == record["title"] and version.body == record["body"]
                and version.status == record["status"]):
            # 같은 저장 원본의 날짜 정정은 새 공개본을 만들지 않는다.
            if version.visible_at == version.published_at:
                version.visible_at = published_at
            version.published_at = published_at
            version.content_hash = content_hash
            session.execute(update(Stage).where(Stage.document_id == version.id).values(occurred_at=published_at))
            return "changed_count"
    session.add(Document(
        run_id=run.id, source_type=record["source_type"], key=key, content_hash=content_hash,
        title=record["title"], url=key, status=record["status"], body=record["body"],
        raw={"publisher": record["publisher"]} if record["publisher"] else None,
        published_at=published_at, visible_at=checked_at if versions else published_at,
        collected_at=checked_at,
    ))
    return "changed_count" if versions else "new_count"
