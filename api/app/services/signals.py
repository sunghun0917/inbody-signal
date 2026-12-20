from collections import Counter
from datetime import datetime, timedelta
import re
from urllib.parse import urlsplit

from app.core.config import KST
from app.repositories import judgments
from app.services.judge import DIRECT, RULE_VERSION, judge
from app.services.judging import is_case_search_target, load_cases
from app.services.judgment_text import BUDGET_LABELS, DEADLINE_LABEL
from app.services.similar import display_cases


RESULTS = ("우선 대응", "추가 확인", "참고")
AMOUNT = re.compile(r"(?:[+-]?\d+|[+-]?\d{1,3}(?:,\d{3})+)(?:\.\d+)?")
BUNDLE_NAME = re.compile(r"^prdctClsfcNoNm: ([^\n]+? 외 \d+종)(?: 구입)?$", re.M)


class MissingJudgments(LookupError):
    pass


class MissingSignal(LookupError):
    pass


def _value(value):
    if isinstance(value, (list, tuple)):
        return " · ".join(map(str, value))
    return value


def _fact(stages, *keys):
    for key in keys:
        for stage in stages:
            if key in stage.facts:
                return _value(stage.facts[key].value)
    return None


def _amount(value):
    if isinstance(value, str):
        number = value.strip().removeprefix("₩").removesuffix("원").strip()
        if AMOUNT.fullmatch(number):
            number = number.replace(",", "")
            return float(number) if "." in number else int(number)
    return value


def is_urgent(kind, deadline, as_of):
    return kind in {"사전규격", "입찰공고"} and timedelta() <= deadline - as_of <= timedelta(days=7)


def _confirmed(data, evaluation):
    main = evaluation.document_id
    if data.case.kind in {"사업", "정책"}:
        return [doc for doc in data.case.docs if doc.document_id == main]
    confirmed = {stage["document_id"] for stage in evaluation.stages if stage["link_status"] == "확정"}
    return sorted(
        (stage for stage in data.case.docs if stage.document_id in confirmed),
        key=lambda stage: (stage.document_id == main, stage.occurred_at or stage.visible_at, stage.document_id),
        reverse=True,
    )


def _organization(stages, data):
    def raw(*keys):
        return next((value for key in keys for stage in stages
                     if (value := (data.sources[stage.document_id][1].raw or {}).get(key))), None)

    org = {
        "buyer": _fact(stages, "발주기관") or raw("발주기관", "공고기관"),
        "demand": _fact(stages, "수요기관", "기관", "대상") or raw("수요기관"),
        "facility": _fact(stages, "설치장소·사용부서", "시설") or raw("시설"),
    }
    demand = org["demand"]
    code = next((codes.get("수요기관") for stage in stages
                 if (codes := (data.sources[stage.document_id][1].raw or {}).get("기관코드"))
                 and codes.get("수요기관")), None)
    if not code and demand and demand == data.event.org_name:
        code = data.event.org_code
    return org, code


def _source_name(document, stage):
    if document.source_type == "조달 자료":
        return "나라장터"
    if stage.official and (institution := _fact([stage], "기관", "수요기관", "발주기관")):
        return institution
    publisher = (document.raw or {}).get("publisher")
    if publisher:
        name = " ".join(publisher.split()).casefold()
        titles = (" ".join((title or "").split()).casefold() for title in (stage.title, document.title))
        if any(title and title in name for title in titles):
            return urlsplit(document.url or "").hostname or document.source_type
    return publisher or document.source_type


def _evidence_content(entry):
    value = entry["내용"]
    if entry["항목"] == "품목" and not DIRECT.search(value):
        bundle = BUNDLE_NAME.search(entry.get("근거 문장") or "")
        if bundle and DIRECT.search(bundle[1]):
            return bundle[1]
    return value


def _top_evidence_text(entry):
    item, value = entry["항목"], _evidence_content(entry)
    if item == "품목":
        names = value.split(", ")
        if len(names) > 3:
            selected = next((name for name in names if DIRECT.search(name)), names[0])
            value = f"{selected} 외 {len(names) - 1}종"
    return f"{item} · {value}"


def _signal(row, data, evaluation):
    confirmed = _confirmed(data, evaluation)
    stage = confirmed[0]
    document = data.sources[stage.document_id][1]
    evidence = [entry for entry in row.evidence if entry["부호"] in {"＋", "－"}]
    top = None
    if evidence:
        entry = evidence[0]
        source = data.sources.get(entry.get("문서"))
        evidence_stage = next((doc for doc in data.case.docs if doc.document_id == entry.get("문서")), None)
        top = {"text": _top_evidence_text(entry), "source": _source_name(source[1], evidence_stage)
               if source and evidence_stage else None}
    deadline = None
    if stage.deadline:
        deadline = {
            "label": DEADLINE_LABEL.get(stage.kind), "at": stage.deadline,
            "time_known": stage.deadline_time_known, "urgent": is_urgent(stage.kind, stage.deadline, row.as_of),
        }
    org, _ = _organization(confirmed, data)
    return {
        "event_id": row.event_id, "result": row.result, "category": row.category, "direction": row.direction,
        # 원문 제목에 줄바꿈이 글자 "\n"으로 들어온 공고가 있다.
        "title": next((" ".join(doc.title.replace("\\n", " ").split()) for doc in confirmed if doc.title), None),
        "org_name": org["demand"] or org["buyer"], "region": _fact(confirmed, "지역"),
        "stage": stage.kind, "published_at": document.published_at, "deadline": deadline,
        "budget": _amount(_fact(confirmed, "예산", "기초금액")),
        "budget_bundle": any(entry["항목"] == "예산" and (entry.get("영향") or "").startswith("묶음 구매 전체 금액")
                             for entry in row.evidence),
        "summary": row.summary, "missing": [entry["항목"] for entry in row.evidence if entry["부호"] == "？"],
        "top_evidence": top, "evidence_count": len(evidence), "source_name": _source_name(document, stage),
        "source_url": document.url, "kind": data.case.kind,
        "ai_failed": "AI 분석 실패" in row.reason,
    }


def _sort_key(item):
    level = RESULTS.index(item["result"])
    priority = 0
    deadline = item["deadline"]
    due = datetime.min.replace(tzinfo=KST)
    if level == 0:
        if deadline and deadline["urgent"]:
            due = deadline["at"]
        else:
            priority = {"발주계획": 1, "사전규격": 2, "입찰공고": 3}.get(item["stage"], 4)
    published = item["published_at"]
    return (level, priority, due, -published.timestamp() if published else float("inf"), item["event_id"])


def _read_scope(session, mode, day):
    rows = judgments.saved_judgments(session, mode, day, RULE_VERSION)
    if not rows:
        raise MissingJudgments
    return rows


def signal_list(session, mode, day):
    rows = _read_scope(session, mode, day)
    visible = [row for row in rows if row.result is not None]
    cases = load_cases(session, rows[0].as_of, [row.event_id for row in visible])
    items = []
    for row in visible:
        if (data := cases.get(row.event_id)) and (evaluation := judge(data.case, row.as_of)):
            items.append(_signal(row, data, evaluation))
    counts = Counter(item["result"] for item in items)
    return {
        "mode": mode, "as_of": day, "counts": {"전체": len(items)} | {result: counts[result] for result in RESULTS},
        "items": sorted(items, key=_sort_key),
    }


def _evidence(entries, data):
    stages = {stage.document_id: stage for stage in data.case.docs}
    for no, entry in enumerate(entries, 1):
        source = None
        display_location = None
        fields = []
        item = entry["항목"]
        if stage := stages.get(entry.get("문서")):
            _, doc = data.sources[stage.document_id]
            org, _ = _organization([stage], data)
            location = (entry.get("위치") or "").split(" · ")
            url = next((attachment["링크"] for attachment in doc.attachments or []
                        if attachment.get("이름") in location and attachment.get("링크")), doc.url)
            source = {"title": stage.title, "org": org["demand"] or org["buyer"], "published_at": doc.published_at,
                      "number": stage.number, "url": url}
            fields = [{"label": label, "value": _amount(_value(fact.value)) if label == "예산" else _value(fact.value),
                       "highlighted": label == item}
                      for label, fact in stage.facts.items()]
            if item not in stage.facts:
                fields.append({"label": item, "value": entry["내용"], "highlighted": True})
            if not any(location) and doc.source_type == "조달 자료" and item in DEADLINE_LABEL.values():
                location = ["나라장터 응답"]
            field, _, _ = (entry.get("근거 문장") or "").partition(":")
            label = BUDGET_LABELS.get(field, item) if item == "예산" else item
            display_location = " · ".join(
                f"나라장터 응답 · {label}" if part == "나라장터 응답"
                else "첨부 규격서(파일 이름 없음)" if part == "파일 이름 없음"
                else part
                for part in location if part
            ) or None
        yield {
            "no": no, "sign": entry["부호"], "item": item, "content": _evidence_content(entry), "impact": entry["영향"],
            "quote": entry.get("근거 문장") if source else None, "location": display_location,
            "source": source, "fields": fields,
        }


def _stages(evaluation, data):
    for part in evaluation.stages:
        stage, doc = data.sources[part["document_id"]]
        source = next(value for value in data.case.docs if value.document_id == doc.id)
        yield {
            "kind": stage.kind, "number": source.number, "title": source.title,
            "occurred_at": stage.occurred_at, "time_known": stage.time_known,
            "link_status": part["link_status"], "link_basis": part["link_basis"], "url": doc.url,
        }


def _purchase_history(rows, cases, org, org_code):
    entries = []
    name = org["demand"] or org["buyer"]
    for row in rows:
        data = cases.get(row.event_id)
        if not data or data.case.kind != "구매" or data.case.scope != "직접":
            continue
        evaluation = judge(data.case, row.as_of)
        if evaluation is None:
            continue
        confirmed = _confirmed(data, evaluation)
        other, code = _organization(confirmed, data)
        same = org_code == code if org_code and code else bool(name and name == (other["demand"] or other["buyer"]))
        if same:
            closed = next((entry["문서"] for entry in row.evidence if entry["항목"] == "종료 단계"), None)
            document = data.sources.get(closed, data.sources[evaluation.document_id])[1]
            entries.append({
                "title": document.title, "date": document.published_at, "url": document.url,
                "amount": _amount(_fact(confirmed, "계약금액", "낙찰금액", "예산", "기초금액")),
            })
    return sorted(entries, key=lambda item: item["date"] or datetime.min.replace(tzinfo=KST), reverse=True)


def signal_detail(session, mode, day, event_id):
    rows = _read_scope(session, mode, day)
    row = next((row for row in rows if row.event_id == event_id and row.result is not None), None)
    if row is None:
        raise MissingSignal
    history = [past for past in rows if past.category == "구매 이력" and past.event_id != event_id]
    cases = load_cases(session, row.as_of, [event_id, *(past.event_id for past in history)])
    data = cases.get(event_id)
    evaluation = judge(data.case, row.as_of) if data else None
    if evaluation is None:
        raise MissingSignal
    org, code = _organization(_confirmed(data, evaluation), data)
    catalog = judgments.get_products(session, [item["제품"] for item in row.products])
    products = []
    for item in row.products:
        if product := catalog.get(item["제품"]):
            products.append({
                "id": product.id, "name": product.name, "category": product.category,
                "image_url": f"/products/{product.id}.png", "url": product.url,
                "matched": item["확인한 규격"], "unknown": item["확인 필요"],
            })
    link, document = data.sources[evaluation.document_id]
    similar = {}
    if is_case_search_target(data.case.kind, row.result, link, document):
        similar["similar_cases"] = display_cases(session, row.similar_cases, document.published_at, event_id)
    return _signal(row, data, evaluation) | similar | {
        "reason": row.reason, "next_actions": row.next_actions, "organizations": org,
        "stages": list(_stages(evaluation, data)), "evidence": list(_evidence(row.evidence, data)),
        "products": products, "purchase_history": _purchase_history(history, cases, org, code),
    }


def available_dates(session):
    return {"items": [
        {"mode": mode, "as_of": instant.astimezone(KST).date()}
        for mode, instant in judgments.judgment_dates(session, RULE_VERSION)
    ]}
