import asyncio
from collections import defaultdict
from datetime import date, datetime, time
from decimal import Decimal
import logging
from os import getenv
from pathlib import Path
import re
from threading import get_ident
from time import monotonic
from urllib.parse import parse_qsl, urlsplit

from sqlalchemy import text

from app.core.config import KST, ROOT
from app.models.tables import CollectionRun
from app.repositories import cases, documents, judgments, runs
from app.repositories.events import HISTORICAL_CASE_PREFIX
from app.services.discover import CONTACT_LABEL, CONTACT_NAME, PRIVATE_PARAMS
from app.services.judge import DIRECT, RULE_VERSION, judge
from app.services.judging import is_case_search_target, judgment_time, load_cases
from app.services.projects import article_body, compact
from scripts.g2b_merge import read_json
from scripts.web_fetch import BYLINE, redact


def case_catalog(directory=ROOT / "data/processed"):
    rows = read_json(directory / "similar-cases.json")["자료"]
    catalog = {row["사례키"]: row for row in rows}
    if len(catalog) != len(rows) or any(not row["색인할_글"].strip() for row in rows):
        raise ValueError("사례 번호가 중복되었거나 색인할 글이 비어 있습니다.")
    return catalog


def _date(value):
    return datetime.combine(date.fromisoformat(value), time.min, KST) if value else None


def import_cases(session, catalog, directory=ROOT / "data/processed"):
    purchases = {row["번호"]: row for row in read_json(directory / "purchase-events.json")["자료"]}
    sources = {row["url"]: row for row in read_json(directory / "web-sources.json")["자료"]}
    counts = dict.fromkeys(("new_count", "changed_count", "duplicate_count", "failed_count"), 0)
    runs.lock_ingest(session)
    run = session.get(CollectionRun, runs.start_saved_run(session, "기존 자료", None))
    reused = set()
    for key, case in catalog.items():
        if not key.startswith("P-"):
            continue
        purchase = purchases[key]
        kind = {"기증": "활용", "구매 여부 모름": "활용", "연구": "사업"}.get(purchase["종류"], purchase["종류"])
        stages = []
        for step in purchase["단계"]:
            if step["연결"] != "확정":
                continue
            source = sources[step["원문"]]
            if source["출처유형"] == "의회 회의록":
                continue
            if source["상태"] != "가져옴" or not source["관련문단"] or not source["제목"] or not source["발행처"]:
                raise ValueError(f"{key}: 원문 제목, 발행처 또는 관련 문단을 확인할 수 없습니다.")
            source_date = source["발표일"] or (step["날짜"] if step["원문"] == case["원문"] else None)
            stages.append((
                {"url": source["url"], "type": source["출처유형"], "title": redact(source["제목"]),
                 "publisher": redact(source["발행처"]), "body": redact("\n\n".join(source["관련문단"])),
                 "published_at": _date(source_date)},
                {"주민참여예산": "예산", "기증": "소식", "구입 계획": "소식",
                 "구매": "소식"}.get(step["단계"], step["단계"]),
                _date(step["날짜"]),
                {"단계": step["단계"], "근거": redact(step["근거"]),
                 "연결 근거": step.get("연결_근거"), "금액": step["금액"], "결과": purchase["결과"]},
            ))
        if not stages:
            raise ValueError(f"{key}: 저장할 수 있는 확정 단계가 없습니다.")
        fields = dict(kind=kind, scope="직접", title=redact(purchase["내용"]),
                      org_name=purchase["기관"], org_type=purchase["기관유형"])
        reused.update(cases.save_case(session, run, key, fields, stages, counts))
    result = runs.finish_run(run, counts, []) | {"재사용한 원문": sorted(reused)}
    if not (counts["new_count"] or counts["changed_count"]):
        session.delete(run)
        result["run_id"] = None
    return result


QUESTION_FIELDS = (("사업명", "사업명"), ("변화", "사업 변화"), ("대상", "대상"),
                   ("목적", "측정 이유"), ("시설", "설치장소·사용부서"))
STAGE_LABELS = {
    "계약": "구매·계약", "낙찰": "구매·계약", "구매": "구매·계약",
    "기증": "기증", "설치": "설치·도입", "사전규격": "사전규격", "입찰공고": "입찰공고",
}
STAGE_PRIORITY = ("발주계획", "예산", "사전규격", "입찰공고", "프로그램 운영", "설치·도입", "기증", "구매·계약")


def _values(value):
    return value if isinstance(value, (list, tuple)) else [value] if value else []


def _question(row, stage, organization):
    facts = stage.facts
    values = {entry["항목"]: entry["내용"] for entry in row.evidence
              if entry.get("문서") == stage.document_id and entry["부호"] != "？" and entry["내용"]}
    names = {str(name) for name in _values(organization)}
    for label in ("기관", "발주기관", "수요기관", "지역"):
        if label in facts:
            names.update(map(str, _values(facts[label].value)))
    if "지역" in facts:
        names.update(part for region in _values(facts["지역"].value) for part in str(region).split())
    # 기관명에 붙은 일반 시설명은 기관명에서 떼어 질문에 남긴다.
    facility_kind = "건강생활지원센터"
    if any(facility_kind in name for name in names):
        values["설치장소·사용부서"] = facility_kind
    elif "설치장소·사용부서" in values or "시설" in facts:
        facility = values.get("설치장소·사용부서") or " · ".join(map(str, _values(facts["시설"].value)))
        values["설치장소·사용부서"] = facility.split("(", 1)[0].strip()
    names = {name.replace(facility_kind, "").strip() for name in names}
    for name in names.copy():
        parts = name.split()
        for index, part in enumerate(parts):
            if re.fullmatch(r"[가-힣]+(?:시|군|구|도|읍|면|동)", part):
                names.update(parts[:index + 1])
    redact_names = sorted(names - {""}, key=lambda name: (-len(name), name))
    lines = []
    for label, field in QUESTION_FIELDS:
        value = values.get(field)
        if not value and field in facts:
            value = " · ".join(map(str, _values(facts[field].value)))
        if value:
            for name in redact_names:
                value = value.replace(name, "")
            if value := " ".join(value.split()):
                lines.append(f"{label}: {value}")
    return "\n".join(lines)


def search_targets(session, mode, day, stats=None):
    rows = judgments.saved_judgments(session, mode, day, RULE_VERSION)
    if not rows:
        if stats is not None:
            return []
        raise ValueError("해당 기준일에 저장된 판정이 없습니다.")
    reviews = [row for row in rows if row.result == "추가 확인" and row.category == "수요 가능성"]
    loaded = load_cases(session, rows[0].as_of, [row.event_id for row in reviews])
    targets = []
    for row in reviews:
        data = loaded[row.event_id]
        if data.case.kind not in {"사업", "정책"}:
            continue
        evaluation = judge(data.case, row.as_of)
        link, document = data.sources[evaluation.document_id]
        if not is_case_search_target(data.case.kind, row.result, link, document):
            continue
        stage = next(stage for stage in data.case.docs if stage.document_id == document.id)
        query = _question(row, stage, data.event.org_name)
        if not document.published_at or not query:
            if stats is not None:
                stats["skipped_count"] += 1
                continue
            raise ValueError(f"사건 {row.event_id}의 발표일 또는 질문을 확인할 수 없습니다.")
        targets.append((row.event_id, document.published_at.astimezone(KST).date(), query))
    return sorted(targets, key=lambda target: (-target[1].toordinal(), target[0]))


def _case_at(key, event_ids, stages, published, own_event):
    retained = {event_id: max(step for step, _ in eligible)
                for event_id in event_ids if event_id != own_event
                if (eligible := list(_case_steps(key, stages[event_id], published)))}
    if retained:
        _, day, label = max(retained.values())
        result = {"사례 번호": key, "사건 번호": list(retained), "확인된 단계": label, "날짜": day.isoformat()}
        if len(event_ids) > 1:
            result["사건별 단계"] = [
                {"사건 번호": event, "확인된 단계": label, "날짜": day.isoformat()}
                for event, (_, day, label) in retained.items()
            ]
        return result


def _case_steps(key, stages, published):
    for stage, doc in stages:
        if stage.link_basis.startswith(HISTORICAL_CASE_PREFIX) and stage.link_basis != HISTORICAL_CASE_PREFIX + key:
            continue
        dates = [value.astimezone(KST).date() for value in (stage.occurred_at, doc.published_at, doc.visible_at) if value]
        raw = doc.raw or {}
        if not dates or max(dates) >= published or raw.get("취소"):
            continue
        evidence = raw.get("기존 사례", {}).get(key, {})
        kind = evidence.get("단계", stage.kind)
        if kind == "설치" and evidence.get("결과") == "구매 확인":
            kind = "구매"
        label = "프로그램 운영" if key.startswith("W-") and kind == "소식" else STAGE_LABELS.get(kind, kind)
        rank = STAGE_PRIORITY.index(label) if label in STAGE_PRIORITY else -1
        yield (rank, dates[0], label), doc


def confirmed_results(found, linked, stages, published, own_event):
    results = []
    selected = set()
    for level in ("고수준", "저수준"):
        count = 0
        for key in found[level]:
            if key in selected or key not in linked:
                continue
            if result := _case_at(key, linked[key], stages, published, own_event):
                results.append(result | {"검색": level})
                selected.add(key)
                count += 1
                if count == 5:
                    break
    return results


async def search_cases(session, catalog, directory, targets, stats=None):
    from inbody_ai.cases import search

    linked, _ = cases.case_links(session, catalog)
    stages = defaultdict(list)
    for stage, document in cases.confirmed_stages(session, {event for group in linked.values() for event in group}):
        stages[stage.event_id].append((stage, document))
    results = []
    for event, published, query in targets:
        found = await search(directory, query)
        if stats is not None:
            stats["cost_usd"] += Decimal(found["비용 USD"])
        results.append({
            "사건 번호": event, "발표일": published.isoformat(), "질문": query, "검색어": found["검색어"],
            "사례": confirmed_results(found, linked, stages, published, event),
            "호출": found["호출"], "비용 USD": found["비용 USD"],
        })
    return results


def case_search_time_left(session, deadline):
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError()
    session.execute(text("SELECT set_config('statement_timeout', :timeout, true)"),
                    {"timeout": str(max(1, int(remaining * 1000)))})
    return remaining


def run_case_search(session, mode, day, *, query=None, save=False, stats=None, deadline=None):
    directory = Path(getenv("LIGHTRAG_DIR", str(ROOT / "data/local/lightrag")))
    if deadline is not None:
        case_search_time_left(session, deadline)
    if save:
        judgments.lock_judgments(session, mode, judgment_time(day), RULE_VERSION)
    if query is None:
        targets = search_targets(session, mode, day, stats)
        if mode == "재생" and day == date(2026, 11, 10) and len(targets) != 8:
            raise ValueError(f"재생 검색 대상은 8건이어야 합니다. 현재 {len(targets)}건입니다.")
    else:
        targets = [(None, day, query)]
    if stats is not None and not targets:
        return []

    catalog = case_catalog()
    if deadline is None:
        result = asyncio.run(search_cases(session, catalog, directory, targets))
    else:
        remaining = case_search_time_left(session, deadline)
        # LightRAG 로그에는 질문이 섞일 수 있어 자동 검색 스레드의 로그만 막는다.
        rag_logger = logging.getLogger("lightrag")
        search_thread = get_ident()

        def other_thread(record):
            return record.thread != search_thread

        rag_logger.addFilter(other_thread)
        try:
            result = asyncio.run(asyncio.wait_for(search_cases(session, catalog, directory, targets, stats), remaining))
        finally:
            rag_logger.removeFilter(other_thread)
        case_search_time_left(session, deadline)
    if save:
        if [row["사건 번호"] for row in result] != [event for event, _, _ in targets]:
            raise ValueError("일부 소식의 검색 결과가 빠졌습니다.")
        judgments.save_similar_cases(session, mode, day, RULE_VERSION, result)
    return result


def _public_text(value):
    if not value or BYLINE.search(value) or CONTACT_LABEL.search(value) or CONTACT_NAME.search(value):
        return None
    return redact(value)


def _public_url(value):
    if value:
        url = urlsplit(value)
        if (url.scheme in {"http", "https"} and url.hostname and not url.username
                and not any(key.lower() in PRIVATE_PARAMS or redact(part) != part
                            for key, part in parse_qsl(url.query))):
            return value


def _display_step(key, step, doc, event, extracted):
    _, day, stage = step
    raw = doc.raw or {}
    evidence = raw.get("기존 사례", {}).get(key, {})
    quote = _public_text(evidence.get("근거"))
    if not quote and doc.source_type == "조달 자료":
        quote = next((public for item in ("품목", "계약금액", "낙찰금액", "예산", "수요기관")
                      for fact in raw.get("사실", []) if fact["항목"] == item
                      and (public := _public_text(fact.get("근거")))), None)
    if not quote and extracted:
        original = compact((doc.title or "") + "\n" + article_body(doc))
        quote = next((public for item in ("측정 활동", "사업명", "측정 이유", "사업 변화")
                      for fact in extracted if fact["항목"] == item and fact.get("구분", "사실") == "사실"
                      and (value := fact.get("근거")) and compact(value) in original
                      and (public := _public_text(value))), None)
    amount = evidence.get("금액") if "금액" in evidence else raw.get("금액")
    return {
        "org": _public_text(raw.get("수요기관") or event.org_name or raw.get("발주기관")),
        "title": _public_text(doc.title), "stage": stage, "date": day.isoformat(),
        "amount": _public_text(amount) if isinstance(amount, str) else amount,
        "amount_label": _public_text(raw.get("금액_종류")), "quote": quote, "url": _public_url(doc.url),
    }


def display_cases(session, stored, published_at, own_event):
    if not isinstance(stored, dict):
        return None
    if not published_at or not stored["cases"]:
        return []
    published = published_at.astimezone(KST).date()
    stored_cases = stored["cases"]
    catalog = case_catalog()
    catalog = {item["사례 번호"]: catalog[item["사례 번호"]] for item in stored_cases if item["사례 번호"] in catalog}
    linked, _ = cases.case_links(session, catalog)
    allowed = {item["사례 번호"]: [event for event in item["사건 번호"]
                              if event != own_event and event in linked.get(item["사례 번호"], [])]
               for item in stored_cases}
    event_ids = {event for group in allowed.values() for event in group}
    stages = defaultdict(list)
    for stage, doc in cases.confirmed_stages(session, event_ids):
        stages[stage.event_id].append((stage, doc))
    events = {event.id: event for event in cases.events_by_id(session, event_ids)}
    extracted = documents.document_extractions(
        session, {doc.id for group in stages.values() for _, doc in group if doc.source_type != "조달 자료"},
    )
    results = []
    for item in stored_cases:
        key = item["사례 번호"]
        selected = []
        for event in allowed[key]:
            if best := max(_case_steps(key, stages[event], published), key=lambda pair: (*pair[0], pair[1].id), default=None):
                step, doc = best
                selected.append((step, _display_step(key, step, doc, events[event], extracted.get(doc.id))))
        if not selected:
            continue
        _, main = max(selected, key=lambda row: row[0])
        fields = {}
        equipment = None
        for line in catalog[key]["색인할_글"].splitlines():
            name, _, value = line.partition(":")
            if name in {"산 장비", "도입한 장비", "사려는 장비"} and (value := _public_text(value.strip())):
                equipment = {"label": name, "value": value}
            elif name in {"정책·사업", "목적", "대상", "설명"} and (value := _public_text(value.strip())):
                fields[name] = value
        if equipment and (
            equipment["label"] == "산 장비" and main["stage"] != "구매·계약"
            or equipment["label"] == "도입한 장비" and main["stage"] not in {"설치·도입", "기증"}
        ):
            equipment = None
            fields.pop("설명", None)
        direct = bool(equipment and DIRECT.search(equipment["value"]))
        group = None
        if catalog[key].get("공고번호"):
            purchases = sorted((row for _, row in selected if row["stage"] == "구매·계약"), key=lambda row: row["date"])
            group = {"count": len(purchases), "from": purchases[0]["date"] if purchases else None,
                     "through": purchases[-1]["date"] if purchases else None, "purchases": purchases}
            main = main | {"org": None, "amount": None, "amount_label": None}
        results.append(main | {
            "case_id": key, "summary": fields, "equipment": equipment, "has_composition_equipment": direct,
            "reference": bool(equipment and not direct), "purchase_group": group,
        })
    return results
