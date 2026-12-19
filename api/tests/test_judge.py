from dataclasses import replace
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.services.judge import Case, Fact, StageDoc, judge


KST = ZoneInfo("Asia/Seoul")


def at(value):
    return datetime.fromisoformat(value).replace(tzinfo=KST)


def boundary_case(kind="입찰공고", deadline="2026-01-31 10:00", time_known=True):
    published = at("2026-01-01")
    doc = StageDoc(
        document_id=1, kind=kind, number=None, title="구매 기한 경계 시험",
        visible_at=published, occurred_at=published, deadline=at(deadline),
        deadline_time_known=time_known, cancelled=False, link_visible_at=None,
        link_basis="기준 자료",
        facts={
            "품목": Fact("체성분분석기", "구매 품목 체성분분석기", "품목"),
            "수요기관": Fact("시험기관", "수요기관 시험기관", "수요기관"),
        },
    )
    return Case(1, "구매", "직접", "시험기관", (doc,))


@pytest.mark.parametrize("kind", ["발주계획", "사전규격"])
def test_boundary_five_calendar_months_include_last_day(kind):
    case = boundary_case(kind)
    assert judge(case, at("2026-06-30 23:59:59")).result == "추가 확인"
    result = judge(case, at("2026-07-01"))
    assert (result.category, result.result) == ("진행 확인 안 됨", None)


def test_boundary_bid_closes_at_exact_deadline():
    case = boundary_case()
    assert judge(case, at("2026-01-31 09:59:59")).result == "우선 대응"
    assert judge(case, at("2026-01-31 10:00")).category == "구매 이력"


def test_boundary_date_only_deadline_includes_last_second_of_day():
    case = boundary_case(deadline="2026-01-31", time_known=False)
    open_result = judge(case, at("2026-01-31 23:59:59.999999"))
    assert open_result.result == "우선 대응"
    assert "시각 미확인" in open_result.summary
    assert judge(case, at("2026-02-01")).category == "구매 이력"


@pytest.mark.parametrize("field", ["visible_at", "occurred_at", "deadline", "link_visible_at"])
def test_boundary_rejects_naive_document_datetimes(field):
    case = boundary_case()
    doc = replace(case.docs[0], **{field: datetime(2026, 1, 1)})
    with pytest.raises(ValueError, match="시간대"):
        judge(replace(case, docs=(doc,)), at("2026-01-31"))


def test_boundary_rejects_naive_as_of():
    with pytest.raises(ValueError, match="시간대"):
        judge(boundary_case(), datetime(2026, 1, 31))


@pytest.mark.parametrize("item", ["BMI", "악력계", "DXA 체성분분석기", "인바디 전극 티슈"])
def test_boundary_other_measurement_alone_cannot_be_priority(item):
    case = boundary_case()
    doc = case.docs[0]
    changed = replace(doc, facts=doc.facts | {"품목": Fact(item, item, "품목")})
    assert judge(replace(case, docs=(changed,)), at("2026-01-10")).result != "우선 대응"


def test_boundary_only_latest_visible_version_of_document_is_used():
    case = boundary_case()
    doc = case.docs[0]
    newer = replace(doc, visible_at=at("2026-01-10"), cancelled=True, title="정정")
    future = replace(doc, visible_at=at("2026-02-01"), title="이후 정정")
    case = replace(case, docs=(future, newer, doc))
    assert judge(case, at("2025-12-31")) is None
    assert judge(case, at("2026-01-09")).result == "우선 대응"
    result = judge(case, at("2026-01-10"))
    assert (result.category, result.result) == ("진행 확인 안 됨", None)
    assert len(result.stages) == 1


def test_boundary_unknown_scope_stays_additional_check():
    assert judge(replace(boundary_case(), scope=None), at("2026-01-10")).result == "추가 확인"


def test_boundary_explicit_dxa_and_separate_bia_in_same_bundle():
    case = boundary_case()
    doc = case.docs[0]
    items = ("DXA 골밀도측정기", "BIA 체성분분석기")
    changed = replace(doc, facts=doc.facts | {"품목": Fact(items, ", ".join(items), "품목")})
    assert judge(replace(case, docs=(changed,)), at("2026-01-10")).result == "우선 대응"


def test_boundary_candidate_cannot_supply_missing_facts():
    case = boundary_case()
    doc = case.docs[0]
    candidate = replace(doc, document_id=2, kind="사전규격", link_visible_at=at("2026-02-01"),
                        link_basis="기준일 이후 발생한 연결")
    bid = replace(doc, facts={})
    result = judge(replace(case, docs=(candidate, bid)), at("2026-01-10"))
    assert result.result == "추가 확인"
    assert {"품목", "수요기관"} <= set(result.missing)
    assert all(entry.get("문서") != candidate.document_id for entry in result.evidence)
