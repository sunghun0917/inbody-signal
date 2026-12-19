import csv
from calendar import monthrange
from dataclasses import asdict, replace
from datetime import datetime
import json
from pathlib import Path

import pytest

from app.services.judge import Case, Fact, StageDoc, _last_waiting_day, judge
from test_judge import KST, at


ROOT = Path(__file__).resolve().parents[2]


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))["자료"]


def processed(name):
    return read(ROOT / "data" / "processed" / f"{name}.json")


def stage_key(row):
    return (row["종류"], row["번호"], row["차수"], row.get("순번"))


@pytest.fixture(scope="module")
def procurement():
    records = {stage_key(row): row for row in processed("g2b-records")}
    purchases = {}
    for purchase in processed("g2b-purchases"):
        purchases[purchase["구매건_id"]] = purchase
        for stage in purchase["단계"]:
            if stage["종류"] != "낙찰":
                purchases["-".join(filter(None, stage_key(stage)))] = purchase

    raw = {}
    for family, kind, field in (
        ("order_plan", "발주계획", "orderPlanUntyNo"),
        ("pre_spec", "사전규격", "bfSpecRgstNo"),
        ("bid_notice", "입찰공고", "bidNtceNo"),
    ):
        for path in sorted((ROOT / "data" / "raw").glob(f"*/g2b_{family}*.json")):
            for row in read(path):
                if row.get(field):
                    revision = row.get("bidNtceOrd") if kind == "입찰공고" else None
                    raw.setdefault((kind, row[field], revision, None), {}).update(row)
    return records, purchases, raw


def procurement_case(procurement, key, *, require_link=True):
    records, purchases, raw = procurement
    if key not in purchases:
        return None
    purchase = purchases[key]
    rows = [records[stage_key(stage)] for stage in purchase["단계"]]
    bid_sources = [raw[stage_key(row)] for row in rows if row["종류"] == "입찰공고"
                   and stage_key(row) in raw]
    docs = []
    for index, row in enumerate(rows, 1):
        kind, number, _, _ = stage_key(row)
        source = raw.get(stage_key(row), {})
        if (require_link and not row["원문"]) or not row["날짜"]:
            continue
        day = at(row["날짜"])
        title = row["제목"] or purchase["제목"] or kind
        facts = {}
        for item, normalized, fields in (
            ("수요기관", "수요기관", ("rlDminsttNm", "dminsttNm")),
            ("발주기관", "발주기관", ("orderInsttNm",)),
            ("예산", "금액", ("sumOrderAmt", "asignBdgtAmt", "presmptPrce")),
            ("수량", "수량", ("qtyCntnts", "prdctQty")),
        ):
            if row[normalized]:
                field = next((key for key in fields if str(source.get(key)) == str(row[normalized])), normalized)
                facts[item] = Fact(row[normalized], str(row[normalized]), field)
        parts = row["품목_근거"]
        if parts:
            names = [part["품명"] or part["번호"] for part in row["품목"]]
            direct_parts = [
                part for part in parts
                if any(term in part["값"].replace(" ", "").lower()
                       for term in ("체성분", "채성분", "체지방", "체수분", "인바디", "inbody"))
            ]
            quoted = next((part for part in direct_parts if "^" in part["값"]),
                          direct_parts[0] if direct_parts else parts[0])
            facts["품목"] = Fact(names or [quoted["값"]], f'{quoted["필드"]}: {quoted["값"]}', quoted["필드"])
        for attachment in (purchase.get("첨부_확인") or {}).get("근거", []):
            if all(attachment.get(field) == row[field] for field in ("종류", "번호", "차수")):
                quote = attachment["문장"]
                facts["품목"] = Fact(quote, quote, attachment["파일이름"])
                break
        raw_deadline = source.get({"사전규격": "opninRgstClseDt", "입찰공고": "bidClseDt"}.get(kind))
        deadline = at(raw_deadline) if raw_deadline else None
        if kind == "입찰공고" and source.get("opengDt"):
            opening = source["opengDt"]
            facts["개찰"] = Fact(at(opening).isoformat(), f"opengDt: {opening}", "나라장터 응답")
        if kind == "발주계획" and source.get("orderYear") and source.get("orderMnth"):
            year, month = int(source["orderYear"]), int(source["orderMnth"])
            deadline = day.replace(year=year, month=month, day=monthrange(year, month)[1])
            facts["발주 예정"] = Fact(f"{year:04}-{month:02}", f'{source["orderYear"]} / {source["orderMnth"]}',
                                  "orderYear / orderMnth")
        link_dates = [
            at(bid["bidNtceDt"]) for bid in bid_sources
            if kind in {"발주계획", "사전규격"}
            and bid.get({"발주계획": "orderPlanUntyNo", "사전규격": "bfSpecRgstNo"}[kind]) == number
            and bid.get("bidNtceDt")
        ]
        link_at = min(link_dates, default=None)
        docs.append(StageDoc(
            index, kind, number, title, day, day, deadline,
            len(raw_deadline or "") > 10, source.get("ntceKindNm") == "취소공고",
            link_at, "공고 원본의 발주계획·사전규격 번호" if link_at else "기준 자료", facts,
        ))
    if docs:
        return Case(1, "구매", purchase["구분"], purchase["수요기관"], tuple(docs))
    return None


def test_cancer_center_replay_uses_only_pre_spec(procurement):
    case = procurement_case(procurement, "발주계획-R26DD20923098")
    assert next(doc for doc in case.docs if doc.kind == "발주계획").link_visible_at == at("2026-11-16 19:28:11")
    as_of = at("2026-11-10 23:59:59")
    result = judge(case, as_of)
    assert result.result == "우선 대응"
    assert [(stage["kind"], stage["link_status"]) for stage in result.stages] == [
        ("발주계획", "후보"), ("사전규격", "확정"),
    ]
    assert any(item["항목"] == "의견 마감" and item["근거 문장"] == "2026-11-14 23:59:00"
               for item in result.evidence)
    assert all(item.get("문서") != result.stages[0]["document_id"] for item in result.evidence)
    serialized = json.dumps(asdict(result), ensure_ascii=False)
    assert "입찰공고" not in serialized
    assert "R26BK01834287" not in serialized and "R26BK01859128" not in serialized
    assert result == judge(case, as_of)
    assert result == judge(replace(case, docs=tuple(doc for doc in case.docs if doc.visible_at <= as_of)), as_of)


def test_cancer_center_reannouncement_supersedes_closed_bid(procurement):
    case = procurement_case(procurement, "발주계획-R26DD20923098")
    result = judge(case, at("2026-11-27 23:59:59"))
    assert result.result == "우선 대응"
    assert any(item["항목"] == "입찰 마감" and item["내용"] == "2026-12-02 10:00" for item in result.evidence)
    final = judge(case, at("2026-12-19 23:59:59"))
    assert (final.category, final.result) == ("구매 이력", None)


@pytest.mark.parametrize("number", ["R26BK01816069", "R26BK01815860", "R26BK01813148"])
def test_related_equipment_replays_as_reference(procurement, number):
    case = procurement_case(procurement, f"입찰공고-{number}-000")
    result = judge(case, at("2026-11-10 23:59:59"))
    assert result.result == "참고"


def test_real_closed_bid_includes_confirmed_contract(procurement):
    case = procurement_case(procurement, "입찰공고-R26BK01815860-000")
    contract = next(doc for doc in case.docs if doc.kind == "계약")
    result = judge(case, at("2026-12-19"))
    assert (result.category, result.result) == ("구매 이력", None)
    assert any(item["항목"] == "종료 단계" and item["문서"] == contract.document_id for item in result.evidence)


@pytest.mark.parametrize(("key", "deadline_day", "last_day", "next_day"), [
    ("사전규격-1490793", "2024-09-23", "2025-02-23 23:59:59", "2025-02-24"),
    ("발주계획-R26DD20528598", "2026-03-31", "2026-08-31 23:59:59", "2026-09-01"),
])
def test_real_reference_stages_expire_after_five_calendar_months(procurement, key, deadline_day, last_day, next_day):
    case = procurement_case(procurement, key)
    doc, = case.docs
    assert case.scope == "참고" and doc.deadline.date().isoformat() == deadline_day
    assert judge(case, doc.visible_at).result == "참고"
    assert judge(case, at(last_day)).result == "참고"
    result = judge(case, at(next_day))
    assert (result.category, result.result) == ("진행 확인 안 됨", None)
    assert "5개월" in result.reason
    assert judge(replace(case, docs=(replace(doc, deadline=None),)), at(next_day)).result == "참고"


@pytest.mark.parametrize("number", ["R26BK01309057", "R26BK01831368", "R26BK01833725", "R26BK01904448"])
def test_cancelled_original_when_no_newer_bid_is_visible(procurement, number):
    case = procurement_case(procurement, f"입찰공고-{number}-001")
    cancelled = next(doc for doc in case.docs if doc.number == number and doc.cancelled)
    result = judge(case, cancelled.visible_at)
    assert (result.category, result.result) == ("진행 확인 안 됨", None)


def test_undisclosed_raw_budget_and_quantity_are_missing(procurement):
    case = procurement_case(procurement, "사전규격-1385085")
    doc = case.docs[0]
    assert {"예산", "수량"}.isdisjoint(doc.facts)
    result = judge(case, doc.visible_at)
    assert {"예산", "수량"} <= set(result.missing)
    for item in result.evidence:
        if item["항목"] in {"예산", "수량"}:
            assert item["부호"] == "？" and "문서" not in item and "근거 문장" not in item
        elif item["부호"] in {"＋", "－"}:
            assert item["문서"] == doc.document_id and item["근거 문장"]


def test_real_bundle_budget_explains_amount_scope(procurement):
    case = procurement_case(procurement, "입찰공고-20240103710-000")
    result = judge(case, at("2024-01-05 23:59:59"))
    assert result.result == "우선 대응"
    assert "체성분 장비만의 금액은 별도 확인이 필요합니다." in result.summary
    assert 1 <= len(result.next_actions) <= 4


def test_real_opening_without_deadline_closes_at_opening(procurement):
    case = procurement_case(procurement, "사전규격-1428806")
    early = judge(case, at("2024-05-02 12:59:59"))
    assert early.result == "추가 확인"
    assert any(item["항목"] == "개찰" for item in early.evidence)
    result = judge(case, at("2024-05-02 13:00"))
    assert (result.category, result.result) == ("구매 이력", None)
    assert any(item["항목"] == "개찰" and item["근거 문장"] == "opengDt: 2024-05-02 13:00:00"
               for item in result.evidence)
    assert not any(item["항목"] == "입찰 마감" and item["부호"] != "？" for item in result.evidence)


def test_reference_bid_without_deadline_stays_reference_until_opening(procurement):
    case = procurement_case(procurement, "입찰공고-R26BK01645363-000")
    assert judge(case, case.docs[0].visible_at).result == "참고"


@pytest.mark.parametrize("key", ["입찰공고-R26BK01299072-000", "사전규격-R25BD00080312"])
def test_reference_bundle_is_not_excluded_due_to_one_item(procurement, key):
    case = procurement_case(procurement, key)
    assert judge(case, case.docs[0].visible_at).result == "참고"


@pytest.mark.parametrize("kind", ["발주계획", "사전규격"])
def test_cancer_center_keeps_pre_spec_when_one_link_time_is_none(procurement, kind):
    case = procurement_case(procurement, "발주계획-R26DD20923098")
    docs = tuple(replace(doc, link_visible_at=None) if doc.kind == kind else doc for doc in reversed(case.docs))
    as_of = at("2026-11-10 23:59:59")
    result = judge(replace(case, docs=docs), as_of)
    assert [(stage["kind"], stage["link_status"]) for stage in result.stages] == [
        ("발주계획", "후보"), ("사전규격", "확정"),
    ]
    assert result == judge(case, as_of)


def test_cancer_center_bid_reuses_facts_from_linked_stages(procurement):
    case = procurement_case(procurement, "발주계획-R26DD20923098")
    bid = next(doc for doc in case.docs if doc.kind == "입찰공고")
    pre_spec = next(doc for doc in case.docs if doc.kind == "사전규격")
    plan = next(doc for doc in case.docs if doc.kind == "발주계획")
    omitted = {"예산", "수량", "수요기관", "품목"}
    documents = tuple(replace(doc, facts={key: fact for key, fact in doc.facts.items() if key not in omitted})
                      if doc == bid else doc for doc in case.docs)
    result = judge(replace(case, docs=documents), bid.visible_at)
    assert result.result == "우선 대응"
    assert omitted.isdisjoint(result.missing)
    assert {item["항목"]: item["문서"] for item in result.evidence if item["항목"] in omitted} == {
        "예산": pre_spec.document_id, "수량": plan.document_id,
        "수요기관": pre_spec.document_id, "품목": pre_spec.document_id,
    }


def test_real_pre_spec_shows_product_before_deadline_and_budget(procurement):
    case = procurement_case(procurement, "발주계획-R26DD20923098")
    result = judge(case, at("2026-11-10 23:59:59"))
    assert [item["항목"] for item in result.evidence[:5]] == [
        "품목", "의견 마감", "예산", "수요기관", "발주기관",
    ]


def test_real_pre_spec_has_readable_summary_and_actions(procurement):
    case = procurement_case(procurement, "발주계획-R26DD20923098")
    result = judge(case, at("2026-11-10 23:59:59"))
    assert result.summary.startswith("국립암센터가 체지방측정기를 구매하는 사전규격을 2026-11-09에 공개했습니다.")
    assert "배정예산은 2,396만 원" in result.summary
    assert "수량은 아직 확인하지 못했습니다." in result.summary
    assert "아직 의견을 낼 수 있습니다." in result.reason
    assert "2026-11-14 23:59 전까지" in result.next_actions[0]
    assert "수량·설치 장소를 원문에서 확인하고, 없으면 국립암센터에 문의하세요." in result.next_actions


@pytest.fixture(scope="module")
def web():
    agreements = {row["번호"]: row for row in processed("agreement-cases")}
    sources = {row["url"]: row for row in processed("web-sources")}
    events = {row["사례번호"]: row for row in processed("purchase-events") if row.get("사례번호")}
    local = {row["orgnlUrl"]: row for path in (ROOT / "data" / "raw").glob("*/local_gov_documents.json")
             for row in read(path) if row.get("orgnlUrl")}
    return agreements, sources, events, local


def web_case(web, key, url):
    agreements, sources, events, local = web
    if key.startswith("L-"):
        row = local.get(url)
        if not row or not row.get("pstgDt"):
            return None
        day = datetime.strptime(row["pstgDt"], "%Y%m%d%H%M%S").replace(tzinfo=KST)
        doc = StageDoc(1, "소식", None, row["docTtl"], day, None, None, False, False, None, "기준 자료", {})
        return Case(1, "사업", None, row["lclgvNm"], (doc,))

    case = agreements[key]
    first = case["먼저_나온_소식"] or case["확인한_소식"]
    if not first or not first.get("날짜") or not first.get("원문"):
        return None
    day = at(first["날짜"])
    source = sources.get(first["원문"], {})
    quote = first["근거"]
    recorded = [entry["근거"] for entry in source.get("근거_일치", [])
                if entry["일치"] and entry["근거"] == quote]
    paragraphs = source.get("관련문단", [])
    confirmed = source.get("발표일") == first["날짜"] and bool(recorded)
    event = events.get(key, {})
    stage = next((stage for stage in event.get("단계", []) if stage["원문"] == first["원문"]
                  and stage["날짜"] == first["날짜"]), {})
    raw_kind = stage.get("단계")
    kind = {"기증": "설치", "구매": "계약"}.get(raw_kind, raw_kind or "소식")
    if kind not in {"설치", "협약", "계약", "예산"}:
        kind = "소식"
    if kind == "설치" and event.get("종류") == "협약" and "설치" not in quote:
        kind = "협약"
    title = source.get("제목") or case["내용"]
    facts = {"사업 변화": Fact(stage.get("내용") or quote, quote, "본문")} if confirmed else {}
    for paragraph in (quote, *paragraphs):
        if confirmed and any(term in paragraph.replace(" ", "") for term in ("체성분", "체지방", "인바디", "InBody", "BWA")):
            facts["측정 이유"] = Fact(paragraph, paragraph, "본문")
            break
    if confirmed and case["기관"] in title:
        facts["기관"] = Fact(case["기관"], title, "제목")
    event_kind = "협약" if kind == "협약" or event.get("종류") == "협약" else "사업"
    doc = StageDoc(1, kind, None, title, day, day if confirmed else None,
                   None, False, False, None, "기준 자료", facts)
    return Case(1, event_kind, "참고", case["기관"], (doc,))


def test_sample_table_comparison(procurement, web):
    path = ROOT / "docs" / "plans" / "judgment-rules-sample.csv"
    with path.open(encoding="utf-8-sig", newline="") as source:
        sample = list(csv.DictReader(source))
    assert len(sample) == 208
    different = {}
    unavailable = []
    matches = 0
    for row in sample:
        key = row["자료번호"]
        category = row["종류"]
        case = (procurement_case(procurement, key) if category.startswith("나라장터")
                else web_case(web, key, row["원문"]))
        if case is None:
            unavailable.append((key, row["기준일"]))
            continue
        result = judge(case, at(f'{row["기준일"]} 23:59:59'))
        if result is None:
            unavailable.append((key, row["기준일"]))
            continue
        actual = result.result or {
            "구매 이력": "판정하지 않음(구매 이력)",
            "진행 확인 안 됨": "판정하지 않음(진행 확인 안 됨)",
            "걸러냄": "원문 확인 대기" if "원문·발표일" in result.missing else "걸러냄",
        }[result.category]
        if actual == row["판정"]:
            matches += 1
        else:
            different[(key, row["기준일"])] = (row["판정"], actual, result.reason)
    print(f"사례표 {len(sample)}건 · 일치 {matches}건 · 차이 {len(different)}건 · 제외 {len(unavailable)}건")
    for key, difference in different.items():
        print(*key, *difference, sep=" | ")
    print("제외 자료", ", ".join(f"{key} ({day})" for key, day in unavailable) or "없음")
    expired_references = {
        "사전규격-1385085", "사전규격-1389217", "사전규격-1392142",
        "사전규격-1393626", "사전규격-1396559", "사전규격-1402593",
    }
    # 기존 경계 1건과 웹 근거 6건에 ADR-0035 적용 사례 6건이 더해진다.
    assert {key for key, _ in different} == {
        "발주계획-R26DD20603489",
        "C-03", "C-05", "C-07", "C-19", "C-63", "C-66",
    } | expired_references
    assert (matches, len(different), len(unavailable)) == (188, 13, 7)
    assert different[("발주계획-R26DD20603489", "2026-12-18")][:2] == (
        "추가 확인", "판정하지 않음(진행 확인 안 됨)",
    )
    for key in expired_references:
        assert different[(key, "2026-12-18")][:2] == ("참고", "판정하지 않음(진행 확인 안 됨)")
        case = procurement_case(procurement, key)
        as_of = at("2026-12-18 23:59:59")
        result = judge(case, as_of)
        doc = next(doc for doc in case.docs if doc.document_id == result.document_id)
        assert doc.kind == "사전규격" and doc.deadline and _last_waiting_day(doc.deadline) < as_of.date()
