from hashlib import sha256
import json

from sqlalchemy import func, select

from app.models.tables import Document, Event, Stage
from app.repositories.events import HISTORICAL_CASE_PREFIX
from app.repositories.web_documents import lock_document


def case_events(session, keys, *, news_urls=None):
    web = {HISTORICAL_CASE_PREFIX + key: key for key in keys if key.startswith("P-")}
    news = {key: (news_urls or {}).get(key) for key in keys if key.startswith("W-")}
    notices = set(keys) - set(web.values()) - news.keys()
    number = func.split_part(Document.key, ":", 2)
    rows = session.execute(
        select(number, Stage.event_id).join(Document, Document.id == Stage.document_id)
        .where(Document.source_type == "조달 자료", Stage.link_status == "확정",
               Stage.kind.in_(("입찰공고", "사전규격")), number.in_(notices))
    )
    matches = {key: set() for key in keys}
    for key, event_id in rows:
        matches[key].add(event_id)
    rows = session.execute(
        select(Stage.link_basis, Stage.event_id)
        .where(Stage.link_status == "확정", Stage.link_basis.in_(web))
    )
    for basis, event_id in rows:
        matches[web[basis]].add(event_id)
    if news:
        rows = session.execute(
            select(Document.url, Stage.event_id).join(Document, Document.id == Stage.document_id)
            .where(Document.url.in_(news.values()), Stage.kind == "소식", Stage.link_status == "확정",
                   ~Stage.link_basis.startswith(HISTORICAL_CASE_PREFIX))
        )
        by_url = {}
        for url, event_id in rows:
            by_url.setdefault(url, set()).add(event_id)
        for key, url in news.items():
            matches[key].update(by_url.get(url, ()))
    return matches


def case_links(session, catalog):
    numbers = {key: case.get("공고번호") or [key] for key, case in catalog.items()}
    matches = case_events(
        session, list(dict.fromkeys(number for group in numbers.values() for number in group)),
        news_urls={key: case["원문"] for key, case in catalog.items() if key.startswith("W-")},
    )
    linked, unresolved = {}, {}
    for key, group in numbers.items():
        missing = {number: sorted(matches[number]) for number in group if len(matches[number]) != 1}
        if missing:
            unresolved[key] = missing
            continue
        event_ids = [next(iter(matches[number])) for number in group]
        if len(set(event_ids)) != len(event_ids):
            unresolved[key] = dict(zip(group, event_ids))
        else:
            linked[key] = event_ids
    return linked, unresolved


def confirmed_stages(session, event_ids):
    return session.execute(
        select(Stage, Document).join(Document, Document.id == Stage.document_id)
        .where(Stage.event_id.in_(event_ids), Stage.link_status == "확정")
    )


def events_by_id(session, event_ids):
    return session.scalars(select(Event).where(Event.id.in_(event_ids)))


def save_case(session, run, key, fields, stages, counts):
    matches = case_events(session, [key])[key]
    if len(matches) > 1:
        raise ValueError(f"{key}: 확정 사건이 여러 개 있습니다.")
    event = session.get(Event, next(iter(matches))) if matches else Event(**fields)
    if not matches:
        session.add(event)
        session.flush()

    reused = set()
    for source, kind, date, evidence in stages:
        url = source["url"]
        lock_document(session, url)
        linked = select(Stage.document_id).where(Stage.event_id == event.id, Stage.kind == kind)
        document = session.scalar(select(Document).where(Document.url == url).order_by(
            Document.id.in_(linked).desc(), Document.visible_at.desc().nulls_last(), Document.id.desc(),
        ).limit(1))
        cases = {key: evidence}
        if document is None:
            digest = sha256(json.dumps(source, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()
            document = Document(
                run_id=run.id, source_type=source["type"], key=f"기존 자료:{url}",
                content_hash=digest, title=source["title"], url=url, status="원문 확인",
                body=source["body"], raw={"publisher": source["publisher"], "기존 사례": cases},
                published_at=source["published_at"],
            )
            session.add(document)
            session.flush()
            counter = "new_count"
        else:
            raw = document.raw or {}
            existing = raw.get("기존 사례", {})
            counter = "duplicate_count"
            if raw.get("publisher") is None or existing.get(key) != evidence:
                document.raw = raw | {"publisher": raw.get("publisher") or source["publisher"],
                                      "기존 사례": existing | cases}
                counter = "changed_count"
            if not document.key.startswith("기존 자료:"):
                reused.add(url)

        already_linked = session.scalar(select(Stage.id).where(
            Stage.event_id == event.id, Stage.document_id == document.id, Stage.kind == kind,
        ))
        if already_linked is None:
            session.add(Stage(event_id=event.id, document_id=document.id, kind=kind, occurred_at=date,
                              link_status="확정", link_basis=HISTORICAL_CASE_PREFIX + key))
            if counter == "duplicate_count":
                counter = "changed_count"
        counts[counter] += 1
    return reused
