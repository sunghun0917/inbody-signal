from datetime import datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert

from app.models.tables import Document, Event, Stage


UNDATED_OFFICIAL_PREFIX = "후보: 공식 번호 "


def visible_stages(session, as_of, event_ids=None):
    versions = select(
        Document.id,
        func.row_number().over(
            partition_by=Document.key, order_by=(Document.visible_at.desc(), Document.id.desc()),
        ).label("version"),
    ).where(Document.visible_at <= as_of, or_(Document.published_at.is_(None), Document.published_at <= as_of)).subquery()
    statement = (
        select(Event, Stage, Document).join(Stage, Stage.event_id == Event.id)
        .join(Document, Stage.document_id == Document.id)
        .join(versions, versions.c.id == Document.id)
        .where(versions.c.version == 1, or_(Stage.occurred_at.is_(None), Stage.occurred_at <= as_of))
        .order_by(Event.id, Stage.id)
    )
    if event_ids is not None:
        statement = statement.where(Event.id.in_(event_ids))
    return session.execute(statement).all()


def purchase_stages(session):
    return session.execute(
        select(Stage.event_id, Document.key)
        .join(Document, Stage.document_id == Document.id)
        .join(Event, Stage.event_id == Event.id)
        .where(
            Event.kind == "구매", Document.source_type == "조달 자료",
            or_(Stage.link_status == "확정", Stage.link_basis.startswith(UNDATED_OFFICIAL_PREFIX)),
        )
        .distinct()
    )


def notice_followups(session, as_of):
    latest = {}
    ended = set()
    for event, stage, doc in visible_stages(session, as_of):
        if event.kind != "구매" or doc.source_type != "조달 자료":
            continue
        raw = doc.raw or {}
        if stage.kind == "계약" and (stage.link_status == "확정" or stage.link_basis.startswith(UNDATED_OFFICIAL_PREFIX)):
            numbers = (raw.get("이어진_번호") or {}).get("bidNtceNo", "")
            ended.update(filter(None, numbers.split(",")))
        elif stage.kind == "입찰공고" and stage.link_status == "확정":
            _, number, revision, _ = doc.key.split(":")
            if number not in latest or revision > latest[number][0]:
                latest[number] = (revision, raw)

    # 저장본의 마감 후 계약까지 최장 36일에 여유를 둬 60일까지 확인한다.
    cutoff = as_of - timedelta(days=60)
    pending = set()
    for number, (_, raw) in latest.items():
        deadline = (raw.get("마감") or {}).get("at")
        if raw.get("취소") or (deadline and datetime.fromisoformat(deadline) < cutoff):
            ended.add(number)
        elif deadline:
            pending.add(number)
    return pending - ended, ended


def save_purchase(session, event_id, fields, refresh):
    if event_id is None:
        event = Event(kind="구매", **fields)
        session.add(event)
        session.flush()
        return event.id

    event = session.get(Event, event_id)
    for field, value in fields.items():
        if refresh or (value is not None and getattr(event, field) is None):
            setattr(event, field, value)
    return event.id


def save_stage(session, event_id, kind, document, status, basis):
    statement = insert(Stage).values(
        event_id=event_id, document_id=document.id, kind=kind, occurred_at=document.published_at,
        time_known=document.time_known, link_status=status, link_basis=basis,
    )
    session.execute(statement.on_conflict_do_update(
        index_elements=[Stage.event_id, Stage.document_id, Stage.kind],
        set_={"link_status": status, "link_basis": basis},
        where=(Stage.link_status != status) | (Stage.link_basis != basis),
    ))

