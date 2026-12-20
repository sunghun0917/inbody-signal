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


def screening_case(kind, title, change="", *, org="시험기관", extra=None):
    facts = dict(extra or {})
    if change:
        facts["사업 변화"] = Fact(change, change, "본문")
    doc = replace(boundary_case().docs[0], kind="소식", title=title, deadline=None, facts=facts)
    return Case(1, kind, None, org, (doc,))


# 과제 안내문의 유형을 옮긴 가상 사례다. 실제 수집 자료는 test_projects에서 확인한다.
@pytest.mark.parametrize(("kind", "title", "change"), [
    ("사업", "한 지역에서 학생 건강검진을 확대", ""),
    ("정책", "학생 검진 계획 발표", "교육부가 전국 초등학생 건강검진 사업을 신설한다."),
])
def test_screening_expansion_checks_unconfirmed_facts(kind, title, change):
    result = judge(screening_case(kind, title, change), at("2026-07-01"))
    assert (result.result, result.direction) == ("추가 확인", "증가")
    assert set(result.missing) == {"체성분 측정 포함 여부", "예산", "장비 구매 여부"}
    assert "건강검진 신설·확대" in result.reason and "체성분 측정 포함 여부는 확인이 필요" in result.reason
    assert next(row["근거 문장"] for row in result.evidence if row["항목"] == "사업 변화") == (change or title)


@pytest.mark.parametrize(("title", "change"), [
    ("학생 건강검진 확대 우수기관 표창", "올해 학생 건강검진을 확대한다."),
    ("학생 건강검진 확대 기관 수상", ""),
    ("학생 건강검진 실시 안내", "매년 운영하는 건강검진을 6월 3일 실시한다."),
    ("병원 건강검진 안내", "병원에서는 매일 종합 건강검진을 실시한다."),
    ("지역 건강 정책", "건강검진을 확대하겠다고 말했다."),
    ("학생 건강검진 제도 개편", "학생 건강검진 기관 선택권을 확대한다."),
    ("건강검진 실시 안내", "신규 생활체육 프로그램을 확대한다."),
    ("학생 건강검진 확대 여부 논의", "학생 건강검진 확대를 검토한다."),
])
@pytest.mark.parametrize("kind", ["사업", "정책"])
def test_screening_without_a_new_or_expanded_service_stays_reference(kind, title, change):
    assert judge(screening_case(kind, title, change), at("2026-07-01")).result == "참고"


def test_screening_missing_institution_age_and_dxa():
    title = "학생 건강검진 대상 확대"
    assert judge(screening_case("사업", title, org=None), at("2026-07-01")).result == "참고"
    assert judge(screening_case("사업", title), at("2027-01-02")).category == "진행 확인 안 됨"
    dxa = {"측정 활동": Fact("DXA", "DXA로 체성분을 측정한다.", "본문")}
    assert judge(screening_case("사업", title, extra=dxa), at("2026-07-01")).category == "걸러냄"


def test_screening_does_not_request_known_facts():
    facts = {
        "측정 활동": Fact("체성분 검사", "체성분 검사를 포함한다.", "본문"),
        "예산": Fact("500만원", "예산은 500만원이다.", "본문"),
        "장비 구매 여부": Fact("구매 확정", "체성분 분석기 구매를 확정했다.", "본문"),
    }
    result = judge(screening_case("사업", "학생 건강검진 대상 확대", extra=facts), at("2026-07-01"))
    assert result.result == "추가 확인"
    assert not result.missing
    assert "체성분 측정 포함 여부는 확인이 필요" not in result.reason
