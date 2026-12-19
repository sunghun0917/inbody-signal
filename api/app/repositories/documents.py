from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.models.tables import AiResult, Document


def document_extractions(session, document_ids):
    rows = session.scalars(select(AiResult).where(
        AiResult.document_id.in_(document_ids), AiResult.task == "내용 추출", AiResult.status == "성공",
    ).order_by(AiResult.created_at, AiResult.id))
    return {row.document_id: row.result.get("뽑은 내용", []) for row in rows}


def save_document(session, key, content_hash, fields, run, corrected_at):
    versions = session.scalars(select(Document).where(Document.key == key)).all()
    for version in versions:
        if version.content_hash == content_hash:
            return version, "duplicate_count"

    # 원본에 남아 있던 직전 정정 시각으로 새 변경을 소급하지 않는다.
    if versions and corrected_at and any(v.visible_at == corrected_at for v in versions):
        corrected_at = None
    document = Document(
        run_id=run.id, key=key, source_type="조달 자료", content_hash=content_hash,
        status="원문 확인", collected_at=run.started_at,
        visible_at=corrected_at or (run.started_at if versions else fields["published_at"]),
        **fields,
    )
    session.add(document)
    session.flush()
    return document, "changed_count" if versions else "new_count"


def save_extraction(session, document_id, input_hash, facts):
    if facts:
        statement = insert(AiResult).values(
            task="내용 추출", document_id=document_id, input_hash=input_hash,
            model="기존 추출", prompt_version="기록 없음", status="성공",
            request={"출처": "g2b-attachments-ai.json"}, result={"뽑은 내용": facts},
        )
        session.execute(statement.on_conflict_do_nothing())

