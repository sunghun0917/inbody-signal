from datetime import date
import json
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import ROOT
from app import cli
from app.models.tables import AiResult, CollectionRun, Document, Event, Judgment, Stage
from app.repositories import judgments
from app.repositories.cases import case_events, case_links, confirmed_stages
from app.repositories.events import visible_stages, web_news
from app.services import similar
from app.services.judging import judgment_time, save_judgments
from app.services.judge import Fact, RULE_VERSION
from app.services.signals import signal_detail
from app.services.similar import _question, case_catalog, confirmed_results, display_cases, import_cases
from scripts.g2b_merge import read_json


def test_import_reuses_visible_url_without_exposing_case(connection):
    key = "P-017"
    purchase = next(row for row in read_json(ROOT / "data/processed/purchase-events.json")["자료"] if row["번호"] == key)
    case = {"원문": next(step["원문"] for step in purchase["단계"] if step["연결"] == "확정")}
    source = next(row for row in read_json(ROOT / "data/processed/web-sources.json")["자료"]
                  if row["url"] == case["원문"])
    published = judgment_time(date.fromisoformat(source["발표일"]))
    as_of = judgment_time(date(2026, 11, 10))
    with Session(connection) as session:
        run = CollectionRun(source="Perplexity 검색", status="성공")
        session.add(run)
        session.flush()
        doc = Document(run_id=run.id, title=source["제목"], key=source["url"], url=source["url"],
                       content_hash="원문", status="원문 확인", source_type=source["출처유형"],
                       published_at=published, visible_at=published, raw={"publisher": source["발행처"]})
        session.add(doc)
        session.flush()
        before = web_news(session, as_of)
        assert import_cases(session, {key: case})["재사용한 원문"] == [doc.url]
        run_ids = session.scalars(select(CollectionRun.id).order_by(CollectionRun.id)).all()
        repeated = import_cases(session, {key: case})
        assert (repeated["new_count"], repeated["changed_count"], repeated["duplicate_count"]) == (0, 0, 1)
        assert repeated["run_id"] is None
        assert session.scalars(select(CollectionRun.id).order_by(CollectionRun.id)).all() == run_ids
        assert session.scalars(select(Document.id).where(Document.url == doc.url)).all() == [doc.id]
        assert key in doc.raw["기존 사례"] and len(case_events(session, [key])[key]) == 1
        assert visible_stages(session, as_of) == []
        assert web_news(session, as_of) == before


def test_news_case_requires_one_confirmed_event_for_exact_url(connection):
    urls = {"W-001": "https://example.org/news?id=1", "W-002": "https://example.org/news?id=2"}
    published = judgment_time(date(2026, 11, 10))
    with Session(connection) as session:
        run = CollectionRun(source="Perplexity 검색", status="성공")
        session.add(run)
        session.flush()
        doc = Document(run_id=run.id, key=urls["W-001"], url=urls["W-001"], content_hash="원문",
                       status="원문 확인", source_type="언론", published_at=published, visible_at=published)
        first, second = Event(kind="사업", title="첫 사건"), Event(kind="사업", title="둘째 사건")
        session.add_all([doc, first, second])
        session.flush()
        confirmed = Stage(event_id=first.id, document_id=doc.id, kind="소식", link_status="확정", link_basis="공식 소식")
        candidate = Stage(event_id=second.id, document_id=doc.id, kind="소식", link_status="후보", link_basis="후보 소식")
        session.add_all([confirmed, candidate])
        session.flush()
        assert case_events(session, urls, news_urls=urls) == {"W-001": {first.id}, "W-002": set()}
        assert first.id in {event.id for event, _, _ in visible_stages(session, published)}
        candidate.link_status = "확정"
        session.flush()
        assert case_events(session, urls, news_urls=urls)["W-001"] == {first.id, second.id}


def test_group_links_and_uses_only_stages_before_publication(connection):
    case = case_catalog()["S-001"]
    assert len(case["공고번호"]) == 27
    published = date(2026, 11, 10)
    early = judgment_time(date(2026, 11, 9))
    on_day = judgment_time(published)
    with Session(connection) as session:
        run = CollectionRun(source="기존 자료", status="성공")
        session.add(run)
        session.flush()
        for number in case["공고번호"]:
            event = Event(kind="구매", title=number)
            doc = Document(run_id=run.id, source_type="조달 자료", key=f"입찰공고:{number}:000:",
                           content_hash=number, status="원문 확인", published_at=on_day)
            session.add_all([event, doc])
            session.flush()
            session.add(Stage(event_id=event.id, document_id=doc.id, kind="입찰공고", occurred_at=on_day,
                              link_status="확정", link_basis="공식 번호"))
        session.flush()
        linked, missing = case_links(session, {"S-001": case})
        assert not missing and len(linked["S-001"]) == 27
        assert len(set(linked["S-001"])) == 27
        sample = linked["S-001"][:2]
        doc = Document(run_id=run.id, source_type="조달 자료", key="사전규격:예시::",
                       content_hash="사전규격", status="원문 확인", published_at=early)
        session.add(doc)
        session.flush()
        for event_id in sample:
            session.add(Stage(event_id=event_id, document_id=doc.id, kind="사전규격", occurred_at=early,
                              link_status="확정", link_basis="공식 번호"))
        session.flush()
        grouped = {event_id: [] for event_id in linked["S-001"]}
        for stage, document in confirmed_stages(session, linked["S-001"]):
            grouped[stage.event_id].append((stage, document))
        found = {"고수준": ["S-001"], "저수준": []}
        assert confirmed_results(found, linked, grouped, published, sample[0]) == [{
            "사례 번호": "S-001", "사건 번호": [sample[1]], "확인된 단계": "사전규격",
            "날짜": "2026-11-09", "검색": "고수준",
            "사건별 단계": [{"사건 번호": sample[1], "확인된 단계": "사전규격", "날짜": "2026-11-09"}],
        }]
        contract = Document(run_id=run.id, source_type="조달 자료", key="계약:예시::", content_hash="계약",
                            status="원문 확인", published_at=early, url="https://example.org/contract",
                            raw={"수요기관": "시험 기관", "금액": 45000, "금액_종류": "계약금액"})
        session.add(contract)
        session.flush()
        session.add(Stage(event_id=sample[1], document_id=contract.id, kind="계약", occurred_at=early,
                          link_status="확정", link_basis="공식 번호"))
        session.flush()
        stored = {"cases": [{"사례 번호": "S-001", "사건 번호": sample}]}
        [bundle] = display_cases(session, stored, on_day, 0)
        grouped_purchase = bundle["purchase_group"]
        [purchase] = grouped_purchase["purchases"]
        assert grouped_purchase["count"] == 1 and grouped_purchase["from"] == grouped_purchase["through"] == "2026-11-09"
        assert (purchase["org"], purchase["amount"], purchase["url"]) == ("시험 기관", 45000, contract.url)
        assert bundle["reference"] and bundle["amount"] is None
        extra = Event(kind="구매", title="중복 연결")
        session.add(extra)
        session.flush()
        stage, document = grouped[linked["S-001"][2]][0]
        session.add(Stage(event_id=extra.id, document_id=document.id, kind=stage.kind,
                          link_status="확정", link_basis="공식 번호"))
        session.flush()
        linked, missing = case_links(session, {"S-001": case})
        assert not linked and len(missing["S-001"][case["공고번호"][2]]) == 2


def test_filter_then_take_five_and_keep_only_confirmed_outcomes():
    day = date(2026, 11, 10)
    early = judgment_time(date(2026, 11, 8))
    late = judgment_time(date(2026, 11, 11))
    keys = [f"P-{i:03}" for i in range(13)]
    linked = {key: [i] for i, key in enumerate(keys)}

    def step(key, kind, occurred_at, outcome=None):
        stage = SimpleNamespace(kind=kind, occurred_at=occurred_at, link_basis="기존 사례 " + key)
        doc = SimpleNamespace(published_at=occurred_at, visible_at=None,
                              raw={"기존 사례": {key: {"결과": outcome}}})
        return stage, doc

    stages = {i: [step(key, "설치", early)] for i, key in enumerate(keys)}
    stages[0] = [step(keys[0], "설치", late)]
    stages[2] = [step(keys[2], "사전규격", early), step(keys[2], "계약", late)]
    stages[3] = [step(keys[3], "설치", early, "구매 확인")]
    stages[4] = [step(keys[4], "입찰공고", early)]
    found = {"고수준": ["DB에 없는 번호", *keys[:8]], "저수준": keys[2:]}
    result = confirmed_results(found, linked, stages, day, 1)
    assert [item["사례 번호"] for item in result] == keys[2:12]
    assert [item["검색"] for item in result] == ["고수준"] * 5 + ["저수준"] * 5
    assert [item["확인된 단계"] for item in result[:3]] == ["사전규격", "구매·계약", "입찰공고"]


def test_question_removes_organization_and_region_and_keeps_facility_kind():
    row = SimpleNamespace(evidence=[
        {"문서": 1, "항목": "사업 변화", "부호": "＋", "내용": "가람시 솔구건강생활지원센터 개소"},
        {"문서": 1, "항목": "설치장소·사용부서", "부호": "＋", "내용": "달빛체육센터 3층"},
    ])
    stage = SimpleNamespace(document_id=1, facts={"지역": Fact("가람시", "가람시", None)})
    assert _question(row, stage, "솔구건강생활지원센터") == "변화: 건강생활지원센터 개소\n시설: 건강생활지원센터"


def test_search_save_replaces_results_rolls_back_and_survives_rejudgment(connection, monkeypatch):
    day = date(2026, 7, 1)
    at = judgment_time(day)

    def open_session(*_):
        return Session(connection, join_transaction_mode="create_savepoint")

    monkeypatch.setattr(cli, "Session", open_session)
    with open_session() as session, session.begin():
        run = CollectionRun(source="Perplexity 검색", status="성공")
        event = Event(kind="사업", title="시험시가 학생 건강검진을 확대")
        session.add_all([run, event])
        session.flush()
        event_id = event.id
        doc = Document(run_id=run.id, key="학생 검진", title=event.title, content_hash="학생 검진",
                       source_type="언론", status="원문 확인", published_at=at, visible_at=at)
        session.add(doc)
        session.flush()
        session.add(Stage(event_id=event.id, document_id=doc.id, kind="소식", link_status="확정",
                          link_basis="공식 소식", occurred_at=at))
        session.add(AiResult(task="내용 추출", document_id=doc.id, input_hash="검진", model="테스트",
                             prompt_version="1", request={}, status="성공", result={"뽑은 내용": [
                                 {"항목": "기관", "값": "시험시", "근거": event.title, "구분": "사실"},
                             ]}))
        session.flush()
        assert save_judgments(session, "재생", at) == {"추가 확인": 1}
        assert signal_detail(session, "재생", day, event_id)["similar_cases"] is None

    selected = []

    async def search(session, catalog, directory, targets):
        assert [target[0] for target in targets] == [event_id]
        return [{"사건 번호": event_id, "사례": selected.copy()}]

    monkeypatch.setattr(similar, "search_cases", search)
    args = SimpleNamespace(mode="재생", as_of=day, query=None, save=True)
    cli._search_cases(args)
    with open_session() as session:
        assert signal_detail(session, "재생", day, event_id)["similar_cases"] == []

    selected.append({"사례 번호": "P-035", "사건 번호": []})
    cli._search_cases(args)
    saved = {"cases": selected.copy()}
    with open_session() as session, session.begin():
        rows = judgments.saved_judgments(session, "재생", day, RULE_VERSION)
        assert len(rows) == 1 and rows[0].similar_cases == saved
        save_judgments(session, "재생", at)
    with open_session() as session:
        assert session.scalar(select(Judgment)).similar_cases == saved

    save = judgments.save_similar_cases

    def fail_after_update(session, *args):
        save(session, *args)
        session.flush()
        raise RuntimeError("저장 중 실패")

    monkeypatch.setattr(judgments, "save_similar_cases", fail_after_update)
    selected.clear()
    with pytest.raises(RuntimeError, match="저장 중 실패"):
        cli._search_cases(args)
    with open_session() as session:
        assert session.scalar(select(Judgment)).similar_cases == saved


def test_cli_replay_requires_eight_search_targets(connection, monkeypatch, capsys):
    day = date(2026, 11, 10)
    targets = [(event, day, "질문") for event in range(7)]
    monkeypatch.setattr(cli, "Session", lambda *_: Session(connection))
    monkeypatch.setattr(similar, "search_targets", lambda *_: targets)

    async def search(session, catalog, directory, selected):
        return [{"사건 번호": event} for event, _, _ in selected]

    monkeypatch.setattr(similar, "search_cases", search)
    args = SimpleNamespace(mode="재생", as_of=day, query=None, save=False)
    with pytest.raises(ValueError, match="재생 검색 대상은 8건이어야 합니다"):
        cli._search_cases(args)
    targets.append((7, day, "질문"))
    cli._search_cases(args)
    assert json.loads(capsys.readouterr().out) == [{"사건 번호": event} for event in range(8)]


def test_display_cases_reads_only_earlier_db_facts_and_filters_contacts(connection):
    key = "R25BD00146966"
    published = judgment_time(date(2026, 1, 5))
    early = judgment_time(date(2025, 11, 28))
    late = judgment_time(date(2026, 1, 6))
    with Session(connection) as session:
        run = CollectionRun(source="나라장터", status="성공")
        event = Event(kind="구매", title="장비 구매", org_name="대전광역시 유성구")
        session.add_all([run, event])
        session.flush()
        early_url = "https://example.org/spec"
        for kind, instant, amount, url, quote in [
            ("사전규격", early, 116600000, early_url, "공개된 사전규격의 품목"),
            ("계약", late, 999999999, "https://example.org/late", "나중에 공개된 계약 근거"),
        ]:
            doc = Document(run_id=run.id, source_type="조달 자료", key=f"{kind}:{key}::", content_hash=kind,
                           status="원문 확인", published_at=instant, title=f"장비 {kind}", url=url,
                           raw={"금액": amount, "사실": [
                               {"항목": "품목", "근거": "담당자: 김테스트 test@example.org"},
                               {"항목": "품목", "근거": quote},
                           ]})
            session.add(doc)
            session.flush()
            session.add(Stage(event_id=event.id, document_id=doc.id, kind=kind, occurred_at=instant,
                              link_status="확정", link_basis="공식 번호"))
        session.flush()
        stored = {"cases": [{"사례 번호": key, "사건 번호": [event.id], "확인된 단계": "계약", "금액": 999999999}]}
        [case] = display_cases(session, stored, published, 0)
        assert (case["stage"], case["amount"], case["date"], case["url"]) == ("사전규격", 116600000, "2025-11-28", early_url)
        assert case["quote"] == "공개된 사전규격의 품목"
        assert case["equipment"]["label"] == "사려는 장비"
        assert "example.org/late" not in str(case) and "김테스트" not in str(case)
