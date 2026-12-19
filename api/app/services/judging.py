from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, time
import re

from app.core.config import KST
from app.models.tables import Document, Event, Stage
from app.repositories import documents, events, judgments
from app.services.judge import DIRECT, RULE_VERSION, Case, Fact, StageDoc, judge
from app.services.products import PROFESSIONAL_IDS, recommend_products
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


def _stage_doc(event: Event, stage: Stage, doc: Document, extraction):
    raw = doc.raw or {}
    facts = _facts(extraction) | _facts(raw.get("사실", []))
    if event.scope == "직접":
        _supplement_item(facts, doc, stage.kind)
    deadline = raw.get("마감") or {}
    basis = stage.link_basis
    proof = re.search(r"\(공개 ([^)]+)\)", basis) if stage.link_status == "확정" else None
    if stage.link_status == "후보" and not basis.startswith("후보:"):
        basis = "후보: " + basis
    _, _, number = doc.key.partition(":")
    return StageDoc(
        doc.id, stage.kind, number.partition(":")[0] or None, doc.title or "",
        doc.visible_at, stage.occurred_at, datetime.fromisoformat(deadline["at"]) if deadline.get("at") else None,
        bool(deadline.get("time_known")), bool(raw.get("취소")),
        datetime.fromisoformat(proof[1]) if proof else None, basis, facts,
    )


def load_cases(session, as_of, event_ids=None):
    rows = events.visible_stages(session, as_of, event_ids)
    extractions = documents.document_extractions(session, {doc.id for _, _, doc in rows})
    grouped = defaultdict(list)
    for event, stage, doc in rows:
        grouped[event].append((stage, doc))
    cases = {}
    for event, sources in grouped.items():
        stages = tuple(_stage_doc(event, stage, doc, extractions.get(doc.id, [])) for stage, doc in sources)
        org = next((stage.facts["기관"].value for stage in reversed(stages)
                    if stage.kind in {"소식", "협약", "예산"} and "기관" in stage.facts), None)
        cases[event.id] = CaseData(
            event, Case(event.id, event.kind, event.scope, org, stages),
            {doc.id: (stage, doc) for stage, doc in sources},
        )
    return cases


def save_judgments(session, mode, as_of):
    judgments.lock_judgments(session, mode, as_of, RULE_VERSION)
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
        rows.append({
            "event_id": case.event_id, "category": result.category, "result": result.result,
            "direction": result.direction, "summary": result.summary, "reason": result.reason,
            "evidence": result.evidence, "products": recommendations, "next_actions": result.next_actions,
        })
        counts[result.result or result.category] += 1
    judgments.replace_judgments(session, mode, as_of, RULE_VERSION, rows)
    return dict(counts)
