"""저장한 나라장터 구매, 원문, 첨부 추출을 PostgreSQL에 적재한다."""

from calendar import monthrange
from collections import defaultdict
from datetime import date, datetime, time
from hashlib import sha256
from heapq import heappop, heappush
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import KST
from app.core.db import engine
from app.repositories import documents, events, runs
from scripts import g2b_merge as g2b


SOURCE = "나라장터"
SKIP_BODY = re.compile(r"일반\s*조건|특수\s*조건|유의서|서약|각서|동의서|위임장|확약|신청서|집행\s*기준|예규")
RAW_FIELDS = (
    "공고기관", "수요기관", "발주기관", "기관코드", "품목", "규격", "수량", "금액", "금액_종류",
    "업체", "계약방법", "참가제한", "이어진_번호",
)
FACT_FIELDS = {
    "수요기관": ("계약수요기관", "dminsttNm", "rlDminsttNm", "bidDminsttNm", "bfSpecDminsttNm", "demandInsttNm"),
    "발주기관": ("계약기관", "orderInsttNm", "ntceInsttNm", "bfSpecNtceInsttNm"),
    "품목": ("prdctDtlList", "purchsObjPrdctList", "dtilPrdctClsfcNoNm", "prdctClsfcNoNm", "dtilPrdctClsfcNo"),
    "수량": ("prdctQty", "qtyCntnts"),
    "예산": ("sumOrderAmt", "asignBdgtAmt", "presmptPrce"),
    "구매이유": ("purchsRsn", "purchsRson"),
}
UNKNOWN = datetime.max.replace(tzinfo=KST)


def _clean(value):
    if isinstance(value, str):
        return g2b.redact(value.replace("\x00", ""))
    if isinstance(value, dict):
        return {_clean(key): _clean(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_clean(item) for item in value]
    return value


def _hash(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _when(value):
    if value is None or str(value).strip() in {"", "-", "0000-00-00 00:00:00"}:
        return None, False
    value = value.strip()
    if len(value) == 10:
        return datetime.combine(date.fromisoformat(value), time(23, 59, 59), KST), False
    at = datetime.fromisoformat(value)
    return at.astimezone(KST) if at.tzinfo else at.replace(tzinfo=KST), True


def _link_node(kind, number):
    return ("입찰공고" if kind in {"낙찰", "계약과정통합"} else kind, number)


def _edge(graph, left, right, at, number):
    if left == right:
        return
    proof = (at or UNKNOWN, number)
    if right not in graph[left] or proof < graph[left][right]:
        graph[left][right] = graph[right][left] = proof


def _read_raw(raw, extra_raw=None):
    files = list(g2b.raw_paths(raw, extra_raw))
    if not files:
        raise ValueError("나라장터 원본 파일이 없습니다.")
    fields_by_key = defaultdict(dict)
    graph = defaultdict(dict)
    invalid = set()
    for _, path in files:
        payload = g2b.read_json(path)
        kind, id_field = next((g2b.APIS[part] for part in urlsplit(payload["API"]).path.split("/")
                               if part in g2b.APIS), (None, None))
        if kind is None:
            raise ValueError("나라장터 원본의 API 종류를 확인할 수 없습니다.")
        for row in payload["자료"]:
            try:
                variants = list(g2b.variants(row, kind, id_field))
            except (KeyError, TypeError, ValueError):
                # 번호를 읽을 수 있는 경우에는 해당 문서의 실패로 돌린다.
                revision = str(row.get("bidNtceOrd") or "000").zfill(3) if id_field == "bidNtceNo" else ""
                invalid.add(g2b.identity(kind, str(row.get(id_field) or "").strip(), revision))
                continue
            for key, fields in variants:
                stage_kind, number, _, _ = key
                source = _link_node(stage_kind, number)
                date_field = g2b.RECORD_FIELDS.get(stage_kind, (None, None, None))[1]
                try:
                    published = _when(fields.get(date_field))[0]
                    corrected = _when(row.get("chgDt"))[0] if stage_kind == kind else None
                    if stage_kind == kind:
                        fields.update({name: row[name] for name in (
                            "chgDt", "orderYear", "orderMnth", *FACT_FIELDS["구매이유"],
                        ) if name in row})
                except (AttributeError, TypeError, ValueError):
                    invalid.add(key)
                    continue
                invalid.discard(key)
                fields_by_key[key].update(fields)
                # 계약과정 응답의 bidNtceDt는 공고일이다. 이 응답에만 있는 연결의 공개일은 확인할 수 없다.
                if stage_kind == "계약과정통합":
                    published = None
                at = max(filter(None, (published, corrected)), default=None)
                if stage_kind == "계약":
                    _edge(graph, source, ("입찰공고", fields["bidNtceNo"]), at, fields["bidNtceNo"])
                    continue
                if stage_kind == "낙찰":
                    continue
                for field, target_kind in g2b.REF_FIELDS.items():
                    if target_kind == "조달요청" or not fields.get(field):
                        continue
                    for target in g2b.reference_numbers(field, fields[field]):
                        link_number = number if source[0] == "입찰공고" else target
                        # 앞 단계 응답의 후속 공고 목록은 최초 게시보다 나중에 채워질 수 있다.
                        edge_at = None if field == "bidNtceNoList" else at
                        _edge(graph, source, (target_kind, target), edge_at, link_number)
    return fields_by_key, graph, invalid


def _official_proofs(graph, anchor):
    # 여러 경로가 있으면 모든 연결을 알 수 있게 된 시각이 가장 이른 경로를 쓴다.
    first = datetime.min.replace(tzinfo=KST)
    best = {anchor: (first, anchor[1])}
    queue = [(first, anchor[1], anchor)]
    while queue:
        at, number, node = heappop(queue)
        if (at, number) != best[node]:
            continue
        for neighbor, edge in graph.get(node, {}).items():
            proof = max((at, number), edge)
            if neighbor not in best or proof < best[neighbor]:
                best[neighbor] = proof
                heappush(queue, (*proof, neighbor))
    return best


def _link_basis(key, anchor_key, proofs, published):
    kind, number, _, _ = key
    if key == anchor_key:
        return "확정", f"자체 번호 {number}"
    node = _link_node(kind, number)
    anchor = _link_node(*anchor_key[:2])
    if node == anchor and published:
        return "확정", f"공식 번호 {number} (공개 {published.isoformat()})"
    at, link_number = proofs.get(node, (UNKNOWN, number))
    if at == UNKNOWN or node == anchor:
        return "후보", f"{events.UNDATED_OFFICIAL_PREFIX}{link_number}의 공개 시각 확인 필요"
    return "확정", f"공식 번호 {link_number} (공개 {at.isoformat()})"


def _deadline(kind, source):
    if kind == "발주계획" and source.get("orderYear") and source.get("orderMnth"):
        year, month = int(source["orderYear"]), int(source["orderMnth"])
        at = datetime(year, month, monthrange(year, month)[1], 23, 59, 59, tzinfo=KST)
        return {"at": at.isoformat(), "time_known": False}
    field = {"입찰공고": "bidClseDt", "사전규격": "opninRgstClseDt"}.get(kind)
    at, known = _when(source.get(field))
    return {"at": at.isoformat() if at else None, "time_known": known}


def _facts(record, source, deadline):
    facts = []
    kind = record["종류"]
    for label, fields in FACT_FIELDS.items():
        for field in fields:
            value = source.get(field)
            # 나라장터는 예산이나 수량을 적지 않으면 0을 준다.
            if value not in (None, "", "-") and str(value).strip() != "0":
                quote = f"{field}: {value}"
                if label == "품목":
                    products = g2b.product_entries(kind, {field: value})
                    value = list(dict.fromkeys(name for _, name, _, _ in products if name)) or value
                facts.append({"항목": label, "값": value, "근거": quote, "위치": "나라장터 응답"})
                break
    restrictions = [
        (field, label) for field, label in (
            ("prdctClsfcLmtYn", "물품분류 제한"),
            ("cmmnSpldmdCorpRgnLmtYn", "공동수급업체 지역 제한"),
        ) if source.get(field) == "Y"
    ]
    if restrictions:
        facts.append({
            "항목": "참가제한", "값": ", ".join(label for _, label in restrictions),
            "근거": ", ".join(f"{field}: Y" for field, _ in restrictions), "위치": "나라장터 응답",
        })
    if kind == "발주계획" and deadline["at"]:
        facts.append({
            "항목": "발주 예정", "값": deadline["at"][:7], "위치": "나라장터 응답",
            "근거": f'orderYear: {source["orderYear"]}, orderMnth: {source["orderMnth"]}',
        })
    if kind == "입찰공고":
        opened_at, _ = _when(source.get("opengDt"))
        if opened_at:
            facts.append({
                "항목": "개찰", "값": opened_at.isoformat(), "위치": "나라장터 응답",
                "근거": f'opengDt: {source["opengDt"]}',
            })
    return facts


def _attachment_fields(local, files, extractions, read_body, extra_local=None):
    attachments, sections, facts = [], [], []
    seen = set()
    for link, item in files.items():
        name = item.get("파일이름") or item.get("이름") or "파일 이름 없음"
        digest = item.get("sha256")
        status = item.get("상태", "미수집")
        evidence = item.get("체성분_근거")
        inspected = "체성분_근거" in item and status == "읽음" and not (
            item.get("일부_읽기_실패") or item.get("압축_내부_미확인")
        )
        attachments.append({
            "이름": name, "링크": link, "해시": digest, "상태": status, "체성분_근거": evidence,
            "체성분_확인": "있음" if evidence else "없음" if inspected else "확인 불가",
        })
        facts.extend({field: row[field] for field in ("항목", "값", "근거", "구분")} | {"위치": name}
                     for row in extractions.get(link, []))
        if not read_body or status != "읽음" or SKIP_BODY.search(name.replace("\x00", "")):
            continue
        if digest and digest in seen:
            continue
        path = local / f"{sha256(link.encode('utf-8')).hexdigest()}.txt"
        if not path.is_file() and extra_local is not None:
            path = extra_local / path.name
        if not path.is_file():
            raise FileNotFoundError("필요한 첨부 글이 없습니다.")
        if digest:
            seen.add(digest)
        sections.append(f"[첨부: {name}]\n{path.read_text(encoding='utf-8')}")
    return attachments, "\n\n".join(sections) or None, facts


def _document_fields(record, source, files, extractions, local, direct, published, known, extra_local=None):
    kind = record["종류"]
    deadline = _deadline(kind, source)
    attachments, body, facts = _attachment_fields(local, files, extractions, direct, extra_local)
    raw = {name: record[name] for name in RAW_FIELDS if record.get(name)}
    if record.get("구분") == "직접" and record.get("품목_근거"):
        raw["품목_근거"] = record["품목_근거"]
    raw.update({
        "마감": deadline, "취소": kind == "입찰공고" and bool(re.search(r"취소|삭제", source.get("ntceKindNm") or "")),
        "사실": _facts(record, source, deadline),
    })
    return _clean({
        "title": record.get("제목"), "url": record.get("원문"), "body": body,
        "attachments": attachments, "raw": raw,
    }) | {"published_at": published, "time_known": known}, _clean(facts)


def _purchase_fields(purchase, eligible, records, organizations):
    fields = {name: purchase.get(name) for name in ("제목", "수요기관", "발주기관")}
    if len(eligible) != len(purchase["단계"]):
        available = [records[key] for key in eligible if key in records]
        available.sort(key=lambda r: r["종류"] != "입찰공고")
        fields = {name: next((r[name] for r in available if r.get(name)), None) for name in fields}
    demand = fields["수요기관"]
    purchaser = fields["발주기관"] or next(
        (records[key]["공고기관"] for key in eligible if records.get(key, {}).get("공고기관")), None
    )
    org = organizations.get(demand, {})
    return _clean({
        "scope": purchase["구분"], "title": fields["제목"] or purchase["구매건_id"],
        "org_name": demand, "org_type": org.get("기관유형"), "org_code": org.get("나라장터_기관코드"),
        "region": org.get("시도"), "buyer_org_name": purchaser,
    })


def _load_saved(processed):
    def load(name):
        return g2b.read_json(processed / f"{name}.json")["자료"]

    records = {g2b.stage_key(r): r for r in load("g2b-records")}
    # 구매 소속은 g2b_merge가 만든 저장본을 따르고 공개 시각만 원본에서 확인한다.
    purchases = [p for p in load("g2b-purchases") if p["구분"] in {"직접", "참고"}]
    organizations = {name: row for row in load("organizations") for name in [row["이름"], *row["다른_표기"]]
                     if isinstance(name, str)}
    files = defaultdict(dict)
    for key, record in records.items():
        for item in record.get("첨부", []):
            files[key][item["링크"]] = item
    extracted = defaultdict(lambda: defaultdict(list))
    for row in load("g2b-attachments"):
        files[g2b.stage_key(row)][row["링크"]] = row
    for row in load("g2b-attachments-ai"):
        extracted[g2b.stage_key(row)][row["링크"]].append(row)
    return records, purchases, organizations, files, extracted


def ingest_purchases(session, saved, until, run, counts, errors, warnings, *, processed=None, live=None,
                     analysis_targets=None):
    records, purchases, organizations, files, extractions = _load_saved(processed or saved / "processed")
    raw, graph, invalid = _read_raw(saved / "raw", live / "raw" if live else None)
    baseline = _read_raw(saved / "raw")[0] if analysis_targets is not None else {}
    local = saved / "local/g2b-attach/redacted"
    extra_local = live / "attachments" if live else None
    cutoff = datetime.combine(until, time(23, 59, 59), KST) if until else None
    owners = defaultdict(set)
    for event_id, saved_key in events.purchase_stages(session):
        owners[_link_node(*saved_key.split(":")[:2])].add(event_id)

    inserted = {}
    for purchase in purchases:
        stages = sorted(purchase["단계"], key=g2b.stage_order)
        anchor_key = g2b.stage_key(next((s for s in stages if s["종류"] == "입찰공고"), stages[0]))
        proofs = _official_proofs(graph, _link_node(*anchor_key[:2]))
        keys = [g2b.stage_key(s) for s in stages]
        eligible = {}
        for key, stage in zip(keys, stages):
            try:
                at, known = _when(stage["날짜"])
                if cutoff is None or (at is not None and at <= cutoff):
                    eligible[key] = (at, known)
            except (AttributeError, TypeError, ValueError):
                _record_error(key, counts, errors, "발표 시각 형식 확인 필요")
        if not eligible:
            continue

        nodes = {_link_node(*key[:2]) for key in keys} | {node for node, proof in proofs.items() if proof[0] != UNKNOWN}
        matches = set().union(*(owners[node] for node in nodes))
        if len(matches) > 1:
            # shortcut: 기존 사건을 합치는 규칙은 판정과 AI 결과 이전이 필요할 때 추가한다.
            for key in eligible:
                _record_error(key, counts, errors, "공식 번호에 기존 사건이 여러 개 연결되어 있습니다")
            continue
        event_id = next(iter(matches), None)
        fields = _purchase_fields(purchase, eligible, records, organizations)
        saved_docs = []
        for key, (at, known) in eligible.items():
            try:
                with session.begin_nested():
                    if key not in raw or key in invalid:
                        raise ValueError("나라장터 원본의 문서 번호나 필드를 확인할 수 없습니다.")
                    source = raw[key]
                    document_fields, facts = _document_fields(
                        records[key], source, files[key], extractions[key], local, fields["scope"] == "직접", at, known,
                        extra_local,
                    )
                    key_text = ":".join(key)
                    digest = _hash(document_fields | {"published_at": at.isoformat() if at else None})
                    corrected, _ = _when(source.get("chgDt"))
                    if corrected and at and corrected <= at:
                        corrected = None
                    document, counter = documents.save_document(
                        session, key_text, digest, document_fields, run, corrected,
                    )
                    documents.save_extraction(session, document.id, _hash([key_text, digest]), facts)
                    saved_event_id = events.save_purchase(session, event_id, fields, refresh=cutoff is None)
                    status, basis = _link_basis(key, anchor_key, proofs, at)
                    events.save_stage(session, saved_event_id, key[0], document, status, basis)
                event_id = saved_event_id
                counts[counter] += 1
                saved_docs.append((key[0], document))
                if (analysis_targets is not None and fields["scope"] == "직접" and document.body
                        and source != baseline.get(key)):
                    analysis_targets.append(document.id)
                if status == "확정":
                    owners[_link_node(*key[:2])].add(event_id)
                else:
                    warnings.append(_clean(f'{":".join(key)} {basis}'))
            except FileNotFoundError:
                _record_error(key, counts, errors, "필요한 첨부 글이 없습니다")
            except (KeyError, TypeError, ValueError, OSError, SQLAlchemyError) as exc:
                _record_error(key, counts, errors, f"자료 확인 필요 ({type(exc).__name__})")
        if saved_docs:
            inserted[purchase["구매건_id"]] = (event_id, saved_docs, purchase["후보_연결"])

    for event_id, _, candidates in inserted.values():
        for candidate in candidates:
            other = inserted.get(candidate["구매건_id"])
            if other and other[0] != event_id:
                for kind, document in other[1]:
                    events.save_stage(session, event_id, kind, document, "후보", _clean(f'후보: {candidate["근거"]}'))


def _record_error(key, counts, errors, message):
    counts["failed_count"] += 1
    errors.append(_clean(f'{":".join(key)} {message}'))


def start_run(until: date | None = None, *, bind: Engine = engine) -> int:
    """다른 연결에서 조회할 수 있도록 수집 실행을 먼저 저장한다."""
    with Session(bind) as session, session.begin():
        return runs.start_saved_run(session, SOURCE, until)


def ingest_saved(saved: Path, until: date | None = None, *, run_id: int | None = None, bind: Engine = engine,
                 before_finish=None) -> dict:
    """저장한 나라장터 자료를 넣고 출처별 실행 번호와 건수를 반환한다."""
    if run_id is None:
        run_id = start_run(until, bind=bind)
    counts = dict.fromkeys(("new_count", "changed_count", "duplicate_count", "failed_count"), 0)
    errors, warnings = [], []
    try:
        with Session(bind) as session, session.begin():
            runs.lock_ingest(session)
            run = runs.running_saved_run(session, SOURCE, run_id)
            if run is None:
                raise ValueError("진행 중인 나라장터 저장본 실행이 없습니다.")
            cutoff = (run.query or {}).get("until")
            if until is not None and until.isoformat() != cutoff:
                raise ValueError("미리 만든 실행의 기준일과 다릅니다.")
            ingest_purchases(session, Path(saved), date.fromisoformat(cutoff) if cutoff else None, run, counts, errors, warnings)
            if before_finish is not None:
                before_finish(session)
            result = runs.finish_run(run, counts, errors)
    except BaseException as exc:
        # 문서 트랜잭션이 롤백된 뒤 별도 트랜잭션으로 실행을 닫는다.
        with Session(bind) as session, session.begin():
            runs.lock_ingest(session)
            run = runs.running_saved_run(session, SOURCE, run_id)
            if run is None:
                raise
            failed = dict.fromkeys(counts, 0) | {"failed_count": 1}
            result = runs.finish_run(run, failed, [f"저장본 처리 실패 ({type(exc).__name__})"])
        if not isinstance(exc, Exception):
            raise
        warnings = []
    return {SOURCE: result | {"warnings": list(dict.fromkeys(warnings))}}

