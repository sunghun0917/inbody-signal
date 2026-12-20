from dataclasses import asdict
from decimal import Decimal
from hashlib import sha256
import json
import re
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from inbody_ai import client, extract
from inbody_ai.extract import ExtractResult, INSTRUCTIONS, ITEMS, PROMPT_VERSION

from app.core.config import AI_EXTRACT_DIR
from app.models.tables import Document
from app.repositories import documents


BUDGET = Decimal("3")
MINUTES = re.compile(r"의회\s*회의록|위원회\s*회의록|(?:정례회|임시회|본회의).{0,30}회의록")
ATTACHMENT = re.compile(r"^\[첨부: (.+)\]$", re.M)


def is_minutes(doc):
    return (doc.source_type == "의회 회의록"
            or bool(MINUTES.search((doc.title or "") + "\n" + (doc.body or "")[:1200]))
            or bool(re.search(r"/(?:minutes|mnts)(?:[/.]|$)", urlsplit(doc.url or "").path, re.I)))


def _identity(title, body):
    value = json.dumps([title, body, client.MODEL, PROMPT_VERSION], ensure_ascii=False)
    return sha256(value.encode("utf-8")).hexdigest()


def _cached(cache_dir, identity):
    try:
        result = ExtractResult(**json.loads((cache_dir / f"{identity}.json").read_text(encoding="utf-8")))
    except (OSError, TypeError, ValueError):
        return None
    if (result.status, result.input_hash, result.model, result.prompt_version) == (
        "성공", identity, client.MODEL, PROMPT_VERSION
    ):
        return result
    return None


def _alias_key(doc):
    url = urlsplit(doc.url or "")
    return (url.hostname or "").removeprefix("www."), url.path, url.query, doc.body


def _fields(result, doc):
    fields = asdict(result)
    for flag in ("reused", "api_called"):
        fields.pop(flag)
    if doc.source_type == "조달 자료":
        attachments = list(ATTACHMENT.finditer(doc.body))
        for row in fields["result"]["뽑은 내용"]:
            start = re.match(r"본문 문자 (\d+)", row.get("위치", ""))
            if start:
                match = next((match for match in reversed(attachments) if match.end() < int(start[1])), None)
                if match:
                    row["위치"] = f"{match[1]} · {row['위치']}"
    return fields


def analyze(bind, targets, *, replay=False, cache_dir=None):
    """수집이 끝난 문서를 읽고, 연결을 닫은 뒤 추출한다."""
    cache_dir = AI_EXTRACT_DIR if cache_dir is None else cache_dir
    with Session(bind) as session:
        selected = [session.get(Document, doc_id) for doc_id in targets]
        direct = documents.direct_purchase_documents(session, [doc.id for doc in selected
                                                               if doc and doc.source_type == "조달 자료"])
        eligible = [doc for doc in selected if doc and doc.status == "원문 확인" and doc.body and (
            doc.id in direct if doc.source_type == "조달 자료" else not is_minutes(doc)
        )]
        states = documents.extraction_states(session, {
            doc.id: (doc.raw or {}).get("추출 입력") for doc in eligible
        })
        spent = documents.extraction_cost(session)
    eligible.sort(key=lambda doc: doc.id)
    groups = {}
    for doc in eligible:
        key = _alias_key(doc) if doc.source_type != "조달 자료" else doc.id
        groups.setdefault(key, []).append(doc)

    stats = dict(ai_calls=0, ai_cost_usd=0.0, ai_failed=0, ai_stop_reason=None)
    cost = Decimal(0)
    for group in groups.values():
        pending = [doc for doc in group if states.get(doc.id) != "성공"]
        if not pending:
            continue
        doc = group[0]
        identity = (doc.raw or {}).get("추출 입력") or _identity(doc.title or "", doc.body)
        with Session(bind) as session:
            state = documents.extraction_states(session, {doc.id: identity}).get(doc.id)
        cache = _cached(cache_dir, identity)
        if state != "성공" and cache is None and replay:
            stats["ai_failed"] += len(pending)
            stats["ai_stop_reason"] = "기준일까지의 문서에 저장된 AI 결과가 없습니다."
            continue
        if state != "성공" and cache is None and spent >= BUDGET:
            stats["ai_failed"] += len(pending)
            stats["ai_stop_reason"] = "내용 추출 비용 3달러 한도에 도달했습니다."
            continue
        result = None
        if state != "성공":
            try:
                result = cache or extract(doc.title or "", doc.body, cache_dir=cache_dir, budget_usd=BUDGET - spent)
            except Exception as exc:
                result = ExtractResult(identity, {"지시": INSTRUCTIONS, "항목": list(ITEMS)},
                                       error=f"내용 추출 처리 실패 ({type(exc).__name__})")
            result_cost = Decimal(str(result.cost_usd or 0))
            spent += result_cost
            if result.api_called and not cache:
                stats["ai_calls"] += 1
                cost += result_cost
            if result.status == "실패":
                stats["ai_failed"] += len(pending)
                stats["ai_stop_reason"] = result.error
        with Session(bind) as session, session.begin():
            if result:
                documents.save_analysis(session, doc.id, _fields(result, doc),
                                        attempted=result.api_called and not cache)
            for alias in pending:
                if alias.id != doc.id or result is None:
                    saved = session.get(Document, alias.id)
                    saved.raw = (saved.raw or {}) | {"추출 입력": identity}
    stats["ai_cost_usd"] = float(cost)
    return stats
