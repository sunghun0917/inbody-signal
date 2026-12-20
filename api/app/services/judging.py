from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, time
import re

from app.core.config import KST
from app.models.tables import Document, Event, Stage
from app.repositories import documents, events, judgments
from app.services.judge import DIRECT, RULE_VERSION, Case, Fact, StageDoc, judge
from app.services.products import PROFESSIONAL_IDS, recommend_products
from app.services.projects import article_body, change_kind, compact, identify, is_official, project_title
from scripts.g2b_merge import product_entries


@dataclass(frozen=True)
class CaseData:
    event: Event
    case: Case
    sources: dict[int, tuple[Stage, Document]]


def judgment_time(day=None):
    return datetime.now(KST) if day is None else datetime.combine(day, time(23, 59, 59), KST)


def _facts(rows):
    groups = defaultdict(list)
    for row in rows:
        if row.get("구분", "사실") == "사실" and row.get("값") not in (None, "", [], "-", "확인 필요") and row.get("근거"):
            groups[row["항목"]].append(row)
    facts = {}
    for item, group in groups.items():
        first = group[0]
        values = list(dict.fromkeys(str(row["값"]) for row in group))
        facts[item] = Fact(
            first["값"] if len(values) == 1 else values,
            "\n".join(dict.fromkeys(row["근거"] for row in group)),
            " · ".join(dict.fromkeys(row["위치"] for row in group if row.get("위치"))) or None,
        )
    return facts


def _supplement_item(facts, doc, kind):
    item = facts.get("품목")
    if item and DIRECT.search(f"{item.value} {item.quote}"):
        return
    original = item.value if item else (doc.raw or {}).get("품목")
    names = original if isinstance(original, (list, tuple)) else [original] if original else []
    names = [name.get("품명") if isinstance(name, dict) else str(name) for name in names]
    names = [name for name in names if name]
    quotes = [item.quote] if item else []
    locations = [item.location] if item and item.location else []
    for row in (doc.raw or {}).get("품목_근거", []):
        field, value = row["필드"], row["값"]
        if DIRECT.search(str(value)):
            names.extend(name for _, name, _, _ in product_entries(kind, {field: value}) if name)
            quotes.append(f"{field}: {value}")
            locations.append("나라장터 응답")
    for attachment in doc.attachments or []:
        quote = attachment.get("체성분_근거")
        if quote and DIRECT.search(quote):
            quotes.append(quote)
            locations.append(attachment["이름"])
    if len(quotes) > (1 if item else 0):
        facts["품목"] = Fact(list(dict.fromkeys(names)) or quotes[0], "\n".join(dict.fromkeys(quotes)),
                           " · ".join(dict.fromkeys(locations)) or None)


API_ALIASES = {"발주금액": "예산", "배정예산": "예산", "기초금액": "예산", "추정가격": "예산",
               "공고기관": "발주기관", "입찰마감": "입찰 마감", "의견마감": "의견 마감"}
DATE_VALUE = re.compile(
    r"(?<!\d)(?:(\d{4})[.\-/년]\s*)?(\d{1,2})[.\-/월]\s*(\d{1,2})[.일]?\s*"
    r"(?:\([월화수목금토일]\))?\s*(?:T?\s*(\d{1,2}):(\d{2})(?::(\d{2}))?)?"
)


def _comparable(label, value):
    text = str(value).strip()
    if label == "예산":
        if amount := re.fullmatch(r"(?:일?금|₩)?\s*([\d,]+)\s*원?\s*(?:\([^()]*\))?", text):
            return int(amount[1].replace(",", ""))
    if label == "수량":
        numbers = re.findall(r"\d+", text.replace(",", ""))
        if len(numbers) == 1:
            return int(numbers[0])
    if label in {"의견 마감", "입찰 마감", "개찰"}:
        dates = DATE_VALUE.findall(text)
        if dates and (year := next((date[0] for date in reversed(dates) if date[0]), "")):
            return tuple(int(part) if part else None for part in (year, *dates[-1][1:5])) + (int(dates[-1][5] or 0),)
    return re.sub(r"[\s,]", "", text)


def _purchase_facts(extraction, raw, kind=None):
    api = _facts(raw.get("사실", []))
    extracted = _facts([row | {"항목": API_ALIASES.get(row["항목"], row["항목"])} for row in extraction])
    deadline = raw.get("마감") or {}
    label = {"입찰공고": "입찰 마감", "사전규격": "의견 마감"}.get(kind)
    if label and deadline.get("at"):
        value = deadline["at"] if deadline.get("time_known") else deadline["at"][:10]
        api[label] = Fact(value, value, "나라장터 응답")
    conflicts = []
    for label in sorted(api.keys() & extracted.keys()):
        original, fact = api[label], extracted[label]
        values = lambda entry: {_comparable(label, value) for value in (
            entry.value if isinstance(entry.value, (tuple, list)) else [entry.value]
        )}
        original_values, extracted_values = values(original), values(fact)
        if label in {"입찰 마감", "의견 마감"} and not deadline.get("time_known") and deadline.get("at"):
            original_values = {value[:3] for value in original_values if isinstance(value, tuple)}
            extracted_values = {value[:3] if isinstance(value, tuple) else value for value in extracted_values}
        if not extracted_values <= original_values:
            conflicts.append(label)
    return extracted | api, tuple(conflicts)


def _stage_doc(event: Event, stage: Stage, doc: Document, extraction, ai_state):
    raw = doc.raw or {}
    official, conflicts = False, ()
    title = doc.title or ""
    if event.kind in {"사업", "정책"} and stage.kind == "소식":
        title = project_title(doc)
        original = compact((doc.title or "") + "\n\n" + article_body(doc))
        extraction = [row for row in extraction if compact(row.get("근거", "")) in original]
        news = identify(doc, extraction)
        facts = _facts(extraction)
        if news.kind == "사업" and change_kind(title, title=title) and (
            "사업 변화" not in facts or not change_kind(facts["사업 변화"].quote, title=title)
        ):
            facts["사업 변화"] = Fact(title, title, "제목")
        if news.org:
            actor = next((row for row in extraction if row["항목"] in {"기관", "수요기관"}
                          and row.get("구분") == "사실" and row["값"] == news.org), None)
            if actor:
                facts["기관"] = _facts([actor | {"항목": "기관"}])["기관"]
            elif news.kind == "정책":
                quote = next(paragraph for paragraph in article_body(doc).split("\n\n") if news.org in paragraph)
                facts["기관"] = Fact(news.org, quote, "본문")
        official = is_official(doc, news.org)
    else:
        facts, conflicts = _purchase_facts(extraction, raw, stage.kind)
    if event.scope == "직접":
        _supplement_item(facts, doc, stage.kind)
    deadline = raw.get("마감") or {}
    basis = stage.link_basis
    proof = re.search(r"\(공개 ([^)]+)\)", basis) if stage.link_status == "확정" else None
    if stage.link_status == "후보" and not basis.startswith("후보:"):
        basis = "후보: " + basis
    number = doc.key.split(":")[1] if doc.source_type == "조달 자료" else None
    return StageDoc(
        doc.id, stage.kind, number, title,
        doc.visible_at, stage.occurred_at, datetime.fromisoformat(deadline["at"]) if deadline.get("at") else None,
        bool(deadline.get("time_known")), bool(raw.get("취소")),
        datetime.fromisoformat(proof[1]) if proof else None, basis, facts, official,
        ai_state == "실패", conflicts,
    )


def load_cases(session, as_of, event_ids=None):
    rows = events.visible_stages(session, as_of, event_ids)
    extractions = documents.document_extractions(session, {doc.id for _, _, doc in rows})
    states = documents.extraction_states(session, {doc.id: (doc.raw or {}).get("추출 입력") for _, _, doc in rows
                                                    if doc.id not in extractions})
    grouped = defaultdict(list)
    for event, stage, doc in rows:
        grouped[event].append((stage, doc))
    cases = {}
    for event, sources in grouped.items():
        stages = tuple(_stage_doc(event, stage, doc, extractions.get(doc.id, []), states.get(doc.id))
                       for stage, doc in sources)
        org = next((stage.facts["기관"].value for stage in reversed(stages)
                    if stage.kind in {"소식", "협약", "예산"} and "기관" in stage.facts), None)
        cases[event.id] = CaseData(
            event, Case(event.id, event.kind, event.scope, org, stages),
            {doc.id: (stage, doc) for stage, doc in sources},
        )
    return cases


def is_case_search_target(kind, result, stage, document):
    return (kind in {"사업", "정책"} and result == "추가 확인" and stage.kind == "소식"
            and stage.link_status == "확정" and document.source_type != "조달 자료")


def save_judgments(session, mode, as_of):
    judgments.lock_judgments(session, mode, as_of, RULE_VERSION)
    saved = {row.event_id: row.similar_cases for row in judgments.saved_judgments(
        session, mode, as_of.astimezone(KST).date(), RULE_VERSION,
    ) if row.result == "추가 확인" and isinstance(row.similar_cases, dict)}
    products = judgments.get_products(session, PROFESSIONAL_IDS)
    rows = []
    counts = Counter()
    for data in load_cases(session, as_of).values():
        case = data.case
        result = judge(case, as_of)
        if result is None:
            continue
        recommendations = []
        if case.kind == "구매" and case.scope == "직접" and result.result in {"우선 대응", "추가 확인"}:
            specifications = {entry["항목"]: entry["내용"] for entry in result.evidence if entry["부호"] == "＋"}
            recommendations = recommend_products(products.values(), specifications)
        row = {
            "event_id": case.event_id, "category": result.category, "result": result.result,
            "direction": result.direction, "summary": result.summary, "reason": result.reason,
            "evidence": result.evidence, "products": recommendations, "next_actions": result.next_actions,
        }
        if case.event_id in saved and is_case_search_target(case.kind, result.result, *data.sources[result.document_id]):
            row["similar_cases"] = saved[case.event_id]
        rows.append(row)
        counts[result.result or result.category] += 1
    judgments.replace_judgments(session, mode, as_of, RULE_VERSION, rows)
    return dict(counts)
