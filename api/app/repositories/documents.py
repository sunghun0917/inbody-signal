from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert

from app.models.tables import AiResult, Document, Event, Stage


def document_extractions(session, document_ids):
    rows = session.scalars(select(AiResult).where(
        AiResult.document_id.in_(document_ids), AiResult.task == "내용 추출", AiResult.status == "성공",
    ).order_by(AiResult.created_at, AiResult.id))
    extracted = {row.document_id: row.result.get("뽑은 내용", []) for row in rows}
    aliases = session.execute(
        select(Document.id, AiResult.result)
        .join(AiResult, AiResult.input_hash == Document.raw["추출 입력"].astext)
        .where(Document.id.in_(set(document_ids) - extracted.keys()),
               AiResult.task == "내용 추출", AiResult.status == "성공")
    )
    return extracted | {doc_id: result.get("뽑은 내용", []) for doc_id, result in aliases}


def extraction_states(session, documents):
    sources = select(Document.raw["추출 입력"].astext).where(Document.id.in_(documents))
    rows = session.execute(
        select(AiResult.document_id, AiResult.input_hash, AiResult.status)
        .where(AiResult.task == "내용 추출",
               or_(AiResult.document_id.in_(documents), AiResult.input_hash.in_(sources)))
        .order_by(AiResult.created_at, AiResult.id)
    )
    states = {}
    for doc_id, identity, status in rows:
        for key in (doc_id, identity):
            if states.get(key) != "성공":
                states[key] = status
    return states | {doc_id: states.get(identity) for doc_id, identity in documents.items()
                     if identity and states.get(doc_id) != "성공"}


def extraction_cost(session):
    return session.scalar(select(func.coalesce(func.sum(AiResult.cost_usd), 0))
                          .where(AiResult.task == "내용 추출"))


def extraction_documents(session, keys, as_of):
    return session.scalars(
        select(Document).where(Document.key.in_(keys), Document.visible_at <= as_of,
                               Document.published_at <= as_of)
        .order_by(Document.visible_at, Document.id)
    ).all()


def direct_purchase_documents(session, ids):
    return set(session.scalars(
        select(Stage.document_id).join(Event, Event.id == Stage.event_id)
        .where(Stage.document_id.in_(ids), Stage.link_status == "확정",
               Event.kind == "구매", Event.scope == "직접")
    ))


def save_analysis(session, document_id, fields, *, attempted):
    if fields["status"] == "실패" and not attempted and session.scalar(select(AiResult.id).where(
        AiResult.task == "내용 추출", AiResult.document_id == document_id,
        AiResult.status == "실패", AiResult.input_hash == fields["input_hash"], AiResult.error == fields["error"],
    ).limit(1)):
        return
    session.execute(insert(AiResult).values(task="내용 추출", document_id=document_id, **fields)
                    .on_conflict_do_nothing())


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

