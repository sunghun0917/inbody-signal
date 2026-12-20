import asyncio
from dataclasses import replace
from datetime import date
import json
import logging
import sys
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import ROOT
from app.models.tables import AiResult, CollectionRun, Document, Judgment, Stage
from app.repositories import documents, events, runs
from app.services import collect, discover, extraction, projects, signals, similar
from app.services.judge import Case, Fact, StageDoc, judge
from app.services.judging import _purchase_facts, _stage_doc, judgment_time
from test_ingest import attachments, counts, db, ingest


DAY = date(2026, 11, 10)
CHUNCHEON = "https://www.chuncheon.go.kr/mayor/newsroom/press-release/"
MINUTES = "https://www.gjcl.go.kr/viewer/minutes.do"
BID = "입찰공고:R26BK01271025:000:"


@pytest.fixture
def originals():
    store = ROOT / "data/local/web-discover"
    snapshot = next(store.glob("*/web-originals.json"), None)
    if not snapshot:
        pytest.skip("웹 검색 원문 저장본이 필요합니다.")
    return list(json.loads(snapshot.read_text(encoding="utf-8")).values())


def _record(originals, key):
    return next(row for row in originals if row["url"].startswith(key) and row["status"] == "원문 확인")


def _original(row):
    return SimpleNamespace(**row, raw={"publisher": row["publisher"]})


def _fact(item, value, quote):
    return {"항목": item, "값": value, "근거": quote, "구분": "사실"}


def _chuncheon_facts(row):
    body = row["body"]
    return [
        _fact("기관", "춘천시", next(line for line in body.splitlines() if "춘천시가 29일" in line)),
        _fact("사업명", "2026년 노쇠예방관리 시범사업", next(line for line in body.splitlines()
                                                     if "2026년 노쇠예방관리 시범사업" in line)),
        _fact("사업 변화", "시범사업 선정", next(line for line in body.splitlines() if "춘천시가 29일" in line)),
        _fact("측정 활동", "체성분", next(line for line in body.splitlines() if "체성분" in line)),
    ]


def test_project_link_requires_all_four_original_conditions(originals):
    record = _record(originals, CHUNCHEON)
    original = _original(record)
    facts = _chuncheon_facts(record)
    city = projects.identify(original, facts)
    assert city.kind == "사업"
    assert city.basis in record["body"]
    assert city.constraints[:2] == ({230}, {(7, 12)})
    media = _original(_record(originals, "https://www.gukjenews.com/"))
    media_facts = [_fact("기관", "춘천시", media.body.split("\n\n")[3])]
    assert all(projects.link_conditions(city, projects.identify(media, media_facts)))

    for changed, position in (
        (replace(city, org="청양군"), 0),
        (replace(city, name=city.name.replace("2026", "2025")), 1),
        (replace(city, change="개소"), 2),
        (replace(city, constraints=({229}, *city.constraints[1:])), 3),
        (replace(city, constraints=(city.constraints[0], {(6, 12)}, *city.constraints[2:])), 3),
        (replace(city, constraints=(*city.constraints[:3], {100000})), 3),
    ):
        left = replace(city, constraints=(*city.constraints[:3], {200000})) if changed.constraints[3] else city
        assert not projects.link_conditions(left, changed)[position]
    kbs = _original(_record(originals, "https://news.kbs.co.kr/"))
    candidate = projects.identify(kbs, [_fact("기관", "춘천시", kbs.body),
                                        _fact("사업명", "노쇠예방관리사업", kbs.body),
                                        _fact("사업 변화", "선정", kbs.body)])
    assert not projects.link_conditions(city, candidate)[1]
    assert projects.is_minutes(_original(_record(originals, MINUTES)))
    guri = _original(_record(originals, "https://www.guri.go.kr/"))
    assert projects.project_title(guri) != guri.title and projects.project_title(guri) in guri.body


def test_representative_and_judgment_use_only_visible_news(originals):
    row = _record(originals, CHUNCHEON)
    facts = {fact["항목"]: Fact(fact["값"], fact["근거"], None) for fact in _chuncheon_facts(row)}
    previous = judgment_time(date(2026, 5, 28))
    published = judgment_time(date.fromisoformat(row["date"]))
    media = StageDoc(1, "소식", None, "보도", previous, previous, None, False, False, None, "기준 자료",
                     {key: value for key, value in facts.items() if key != "측정 활동"})
    official = replace(media, document_id=2, title=row["title"], visible_at=published, occurred_at=published,
                       facts=facts, official=True)
    case = Case(1, "사업", None, "춘천시", (official, media))
    assert (judge(case, previous).document_id, judge(case, previous).result) == (1, "참고")
    result = judge(case, published)
    assert (result.document_id, result.result, result.direction) == (2, "추가 확인", "증가")
    assert "장비 구매 여부" in result.missing
    assert any(row["부호"] == "＋" and "체성분" in row["근거 문장"] for row in result.evidence)
    assert judge(case, judgment_time(date(2027, 5, 29))).result == "추가 확인"
    assert judge(case, judgment_time(date(2027, 5, 30))).category == "진행 확인 안 됨"
    for title in ("우수기관 선정", "보건소 장관 표창"):
        assert judge(replace(case, docs=(replace(official, title=title),)), published).result == "참고"
    for text in ("BMI 및 악력 측정", "DXA로 체성분 측정"):
        only_other = replace(official, facts=facts | {"측정 활동": Fact(text, text, None)})
        assert judge(replace(case, docs=(only_other,)), published).result != "추가 확인"
    clinic = _record(originals, "https://im.slmc.co.kr/")
    promo = replace(official, title=clinic["title"], facts={"측정 활동": Fact("체성분", clinic["body"], None)})
    assert judge(replace(case, docs=(promo,)), published).result == "참고"


@pytest.mark.parametrize(("url_part", "expected"), [
    ("kjnews.co.kr/news/111345", "참고"),
    ("jdnews.co.kr/news/view.php?bIdx=20343", "추가 확인"),
    ("news.bucheon.go.kr", "추가 확인"),
    ("20260518500099", "추가 확인"),
    ("www.guri.go.kr", "참고"),
    ("28663099886", "추가 확인"),
    ("2026110613132319479284fa285d_48", "참고"),
    ("newsId=148967369", "추가 확인"),
    ("fileId=198476461", "추가 확인"),
])
def test_news_changes_from_saved_originals(originals, url_part, expected):
    row = next(row for row in originals if url_part in row["url"] and row["status"] == "원문 확인")
    cached = extraction._cached(extraction.AI_EXTRACT_DIR, extraction._identity(row["title"] or "", row["body"]))
    if not cached:
        pytest.skip("원문에 대한 AI 저장본이 필요합니다.")
    extracted = cached.result["뽑은 내용"]
    day = judgment_time(date.fromisoformat(row["date"]))
    doc = SimpleNamespace(**vars(_original(row)), id=1, key=row["url"], visible_at=day)
    news = projects.identify(doc, extracted)
    event = SimpleNamespace(kind=news.kind, scope=None)
    stage = SimpleNamespace(kind="소식", occurred_at=day, link_status="확정", link_basis="기준 자료")
    result = judge(Case(1, news.kind, None, news.org, (_stage_doc(event, stage, doc, extracted, "성공"),)), day)
    assert result.result == expected
    if news.kind == "정책":
        assert ("체성분 측정 포함 여부" in result.missing) == (expected == "추가 확인")
    if "148967369" in url_part:
        evidence = next(item["근거 문장"] for item in result.evidence if item["항목"] == "사업 변화")
        assert "혈액검사 대상을 기존 비만 학생에서 과체중 학생까지 확대한다" in evidence
        assert "선택권" not in evidence
        assert result.direction == "증가"
        assert set(result.missing) == {"체성분 측정 포함 여부", "예산", "장비 구매 여부"}
    if "198476461" in url_part:
        assert projects.is_official(doc, "보건복지부")
        assert "노쇠평가" in result.summary
        assert "지역 보건소" in result.reason


def test_purchase_api_alias_and_ai_failure(db, attachments, originals, monkeypatch, tmp_path):
    assert ingest(db)["status"] == "성공"
    calls = []

    def fail(title, body, *, cache_dir, budget_usd):
        calls.append(title)
        return extraction.ExtractResult(extraction._identity(title, body), {}, error="시험 응답 지연")

    monkeypatch.setattr(extraction, "extract", fail)
    with Session(db) as session, session.begin():
        bid = session.scalar(select(Document).where(Document.key == BID))
        previous = list(session.scalars(select(Document.id).join(AiResult, AiResult.document_id == Document.id)
                                        .where(Document.body.is_not(None), AiResult.model == "기존 추출")))
        assert previous
        run_id = runs.start_live_run(session, discover.SEARCH)
        run = session.get(CollectionRun, run_id)
        minutes = _record(originals, MINUTES)
        discover.web_documents.save_document(session, run, minutes)
        session.flush()
        minute = session.scalar(select(Document).where(Document.key == minutes["url"]))
        reference_event = events.save_purchase(session, None, {"title": bid.title, "scope": "참고"}, False)
        reference = Document(run_id=run_id, key="참고 공고", content_hash="참고", body=bid.body,
                             status="원문 확인", source_type="조달 자료")
        session.add(reference)
        session.flush()
        events.save_stage(session, reference_event, "입찰공고", reference, "확정", "기준 자료")
        ids = [bid.id, reference.id, minute.id, *previous]
        day = bid.published_at.astimezone(collect.KST).date()
        original = next(row for row in bid.raw["사실"] if row["항목"] == "예산")
        ai = _fact("발주금액", str(original["값"]) + "000", bid.body)
        facts, conflicts = _purchase_facts([ai], bid.raw)
        assert facts["예산"].value == original["값"] and conflicts == ("예산",)
        amount = f"금 {int(original['값']):,}원(부가가치세 포함)"
        assert not _purchase_facts([_fact("발주금액", amount, bid.body)], bid.raw)[1]
        assert not any(row["항목"] == "입찰 마감" for row in bid.raw["사실"])
        deadline = bid.raw["마감"]["at"]
        facts, conflicts = _purchase_facts([_fact("입찰 마감", "2030-01-01 09:00", bid.body)], bid.raw, "입찰공고")
        assert facts["입찰 마감"].value == deadline and conflicts == ("입찰 마감",)

    skipped = extraction.analyze(db, ids[1:], cache_dir=tmp_path)
    assert skipped["ai_failed"] == 0 and calls == []
    outcome = extraction.analyze(db, ids, cache_dir=tmp_path)
    assert outcome["ai_failed"] == 1 and len(calls) == 1
    with Session(db) as session, session.begin():
        assert documents.document_extractions(session, {ids[0]}) == {}
        assert session.scalar(select(AiResult.status).where(AiResult.document_id == ids[0])) == "실패"
        run = session.get(CollectionRun, run_id)
        run_counts = dict(new_count=1, changed_count=0, duplicate_count=0, failed_count=0)
        collect._record_analysis(run, outcome, run_counts, errors := [])
        history = runs.finish_run(run, run_counts, errors)
        assert history["error"].startswith("AI 분석 실패 1건")
        assert history["failed_count"] == 1 and history["status"] == "일부 실패"
        collect.save_judgments(session, "재생", judgment_time(day))
        listing = signals.signal_list(session, "재생", day)
        shown = next(row for row in listing["items"] if row["title"] == calls[0])
        assert shown["ai_failed"] and shown["result"] == "우선 대응"
        assert "AI 분석 실패" in signals.signal_detail(session, "재생", day, shown["event_id"])["reason"]


@pytest.mark.parametrize("scenario", ["success", "error", "timeout", "no_key", "no_targets", "judgment_error"])
def test_live_collection_case_search(db, monkeypatch, caplog, request, scenario):
    if scenario != "no_targets":
        city = _record(request.getfixturevalue("originals"), CHUNCHEON)
        identity = extraction._identity(city["title"], city["body"])
        if not extraction._cached(extraction.AI_EXTRACT_DIR, identity):
            pytest.skip("춘천시 원문에 대한 AI 저장본이 필요합니다.")
    case = "P-035"
    with Session(db) as session, session.begin():
        similar.import_cases(session, {case: similar.case_catalog()[case]})

    as_of = judgment_time(DAY)
    monkeypatch.setattr(collect, "judgment_time", lambda day=None: as_of)
    if scenario == "no_key":
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    else:
        monkeypatch.setenv("OPENAI_API_KEY", "시험용 키")

    def stored_discovery(store, **kwargs):
        return discover_web(store, **(kwargs | {"until": DAY}))

    def no_targets(store, *, bind, run_ids, **kwargs):
        return discover.save_runs(bind, run_ids, {"searches": []}, {"lookups": [], "documents": []}, {}, defer=True)

    discover_web = discover.discover
    analyze = extraction.analyze
    monkeypatch.setattr(extraction, "analyze", lambda bind, selected, **_: analyze(bind, selected, replay=True))
    monkeypatch.setattr(discover, "discover", no_targets if scenario == "no_targets" else stored_discovery)
    if scenario == "judgment_error":
        def fail_judgment(*_):
            raise ValueError("시험 판정 실패")

        monkeypatch.setattr(collect, "save_judgments", fail_judgment)

    question = similar._question
    skipped = []

    def omit_one(row, stage, organization):
        value = question(row, stage, organization)
        if value and not skipped:
            skipped.append(row.event_id)
            return ""
        return value

    monkeypatch.setattr(similar, "_question", omit_one)
    calls = []

    async def search(directory, query):
        calls.append(query)
        logging.getLogger("lightrag").warning("시험 질문 %s", query)
        with Session(db) as session:
            assert session.scalar(select(Judgment).where(Judgment.mode == "현재")) is not None
            run = session.scalar(select(CollectionRun).where(CollectionRun.source == discover.SEARCH))
            assert run.status == "성공" and run.finished_at is not None
        if scenario == "error":
            raise RuntimeError("로그에 남기면 안 되는 시험 본문")
        if scenario == "timeout":
            await asyncio.sleep(60)
        return {"고수준": [case], "저수준": [], "검색어": {}, "호출": 1, "비용 USD": "0.01"}

    monkeypatch.setitem(sys.modules, "inbody_ai.cases", SimpleNamespace(search=search))
    if scenario == "timeout":
        monkeypatch.setattr(collect, "CASE_SEARCH_TIMEOUT", 1)

    result = collect.collect_sources(bind=db, source="웹")
    assert "시험 질문" not in caplog.text
    returned = result[discover.SEARCH]
    with Session(db) as session:
        run = session.get(CollectionRun, returned["run_id"])
        stats = run.query.get("case_search")
        assert "searches" in run.query
        rows = session.scalars(select(Judgment).where(Judgment.mode == "현재")).all()
        saved = [row for row in rows if isinstance(row.similar_cases, dict)]
        expected = "일부 실패" if scenario == "judgment_error" else "성공"
        assert returned["status"] == run.status == expected
        if scenario in {"no_key", "judgment_error"}:
            assert stats is None and not calls and not saved
        elif scenario == "no_targets":
            assert stats == {"result_count": 0, "skipped_count": 0, "cost_usd": "0", "error": None}
            assert not calls and not saved
        else:
            assert rows and len(skipped) == stats["skipped_count"] == 1
            assert next(row.similar_cases for row in rows if row.event_id == skipped[0]) == []
            assert calls
            if scenario == "success":
                assert len(saved) == len(calls) == stats["result_count"]
                assert stats["error"] is None and float(stats["cost_usd"]) == len(calls) * 0.01
                assert all(row.similar_cases["cases"][0]["사례 번호"] == case for row in saved)
            else:
                kind = "RuntimeError" if scenario == "error" else "TimeoutError"
                assert not saved and stats["result_count"] == 0 and stats["error"] == kind
                assert kind in caplog.text and "시험 본문" not in caplog.text


def test_saved_replay_ignores_keys_and_is_idempotent(db, attachments, originals, monkeypatch):
    city = _record(originals, CHUNCHEON)
    identity = extraction._identity(city["title"], city["body"])
    if not extraction._cached(extraction.AI_EXTRACT_DIR, identity):
        pytest.skip("춘천시 원문에 대한 AI 저장본이 필요합니다.")
    calls = []

    def network(*args, **kwargs):
        calls.append(True)
        raise AssertionError("재생 외부 호출")

    for name in ("OPENAI_API_KEY", "PERPLEXITY_API_KEY", "DATA_GO_KR_KEY"):
        monkeypatch.setenv(name, "테스트 키")
    monkeypatch.setattr(extraction, "extract", network)
    monkeypatch.setattr(discover.perplexity, "search", network)
    monkeypatch.setattr(discover.local_gov, "documents", network)
    monkeypatch.setattr(discover.PublicFetcher, "request", network)
    monkeypatch.setattr(collect.g2b.Client, "rows", network)
    monkeypatch.setattr(similar, "run_case_search", network)
    first = collect.collect_sources(bind=db, until=DAY)
    assert len(first) == 3 and first["나라장터"]["status"] == "성공"
    size = counts(db)
    with Session(db) as session:
        data = signals.signal_list(session, "재생", DAY)["items"]
        purchase = [row["result"] for row in data if row["kind"] == "구매"]
        assert [purchase.count(value) for value in signals.RESULTS] == [1, 3, 13]
        city = next(row for row in data if row["source_url"].startswith(CHUNCHEON))
        ministry = next(row for row in data if "fileId=198476461" in row["source_url"])
        assert (city["kind"], city["result"], city["direction"]) == ("사업", "추가 확인", "증가")
        assert city["source_name"] == "춘천시"
        assert "65세 이상 어르신 230명을 대상으로 7월부터 12월까지 운영합니다." in city["summary"]
        assert "사전·사후 평가에 체성분을 활용합니다." in city["summary"]
        assert (ministry["kind"], ministry["result"]) == ("정책", "추가 확인")
        assert ministry["source_name"] == "보건복지부"
        jdnews = next(row for row in data if "jdnews.co.kr" in row["source_url"])
        assert jdnews["source_name"] == jdnews["top_evidence"]["source"] == "jdnews.co.kr"
        assert "체성분 측정 포함 여부" in ministry["missing"]
        assert city["event_id"] != ministry["event_id"]
        future = session.scalars(select(Document).where(Document.source_type != "조달 자료")).all()
        assert not any(projects.is_minutes(doc) for doc in future)
        assert all(row.published_at.astimezone(collect.KST).date() <= DAY for row in future)
    for name in ("OPENAI_API_KEY", "PERPLEXITY_API_KEY", "DATA_GO_KR_KEY"):
        monkeypatch.delenv(name)
    with Session(db) as session, session.begin():
        guri = next(row for row in data if "www.guri.go.kr" in row["source_url"])
        city_doc = session.scalar(select(Document).where(Document.url == city["source_url"]))
        city_doc_id = city_doc.id
        events.save_stage(session, guri["event_id"], "소식", city_doc, "후보", "후보: 같은 사업일 수 있는 소식")
        candidate = next(stage for stage in signals.signal_detail(session, "재생", DAY, city["event_id"])["stages"]
                         if "news.kbs.co.kr" in stage["url"])
        assert candidate["link_status"] == "후보"
        city_detail = signals.signal_detail(session, "재생", DAY, city["event_id"])
        assert sum(row["link_status"] == "확정" for row in city_detail["stages"]) == 6
        assert "기존 장비를 쓸지" in city_detail["reason"] and "구매 절차" in city_detail["reason"]
        assert "추가 확인으로 분류했습니다" in city_detail["reason"]
        assert "춘천시 사업 담당 부서" in city_detail["next_actions"][0]
    repeated = collect.collect_sources(bind=db, until=DAY)
    assert {run["status"] for run in first.values()} == {run["status"] for run in repeated.values()}
    assert repeated["나라장터"]["status"] == "성공"
    assert counts(db) == size and not calls
    with Session(db) as session:
        assert signals.signal_list(session, "재생", DAY)["items"] == data
        assert session.scalar(select(Stage.id).where(
            Stage.event_id == guri["event_id"], Stage.document_id == city_doc_id, Stage.link_status == "후보",
        )) is None
