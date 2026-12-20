from datetime import date
from email.message import Message
from html import escape
from io import BytesIO
import json
from os import getenv
from pathlib import Path
import sys
from types import SimpleNamespace
from urllib.parse import urljoin

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import KST, ROOT
from app.models.tables import CollectionRun, Document, Event, Stage
from app.services import discover as web
from app.repositories import events, runs, web_documents
from scripts import web_fetch


@pytest.fixture
def sample():
    rows = web_fetch.read_json(ROOT / "data/raw/2026-12-18/local_gov_documents.json")["자료"]
    return next(row for row in rows if "광역시" in row["lclgvNm"] and "체성분" in str(row))


def test_clients(monkeypatch, sample):
    url = sample["orgnlUrl"]
    payloads = iter([
        {"results": [{"url": url, "snippet": "저장하면 안 되는 발췌문", "date": "1999-01-01"}]},
        {"header": {"resultCode": "K0"}, "body": {"items": {"item": sample}}},
        {"header": {"resultCode": "K3"}, "body": {"totalCount": "0"}},
    ])

    class Opener:
        def open(self, request, timeout):
            return BytesIO(json.dumps(next(payloads)).encode())

    monkeypatch.setattr(web.perplexity, "build_opener", lambda *_: Opener())
    monkeypatch.setattr(web.local_gov, "build_opener", lambda *_: Opener())
    assert web.perplexity.search("체성분", "test-secret") == [url]
    assert web.local_gov.documents("건강", sample["stdgCd"], "test-secret") == [sample]
    assert web.local_gov.documents("노쇠", sample["stdgCd"], "test-secret") == []


def test_replay_keeps_confirmed_originals_across_snapshots(tmp_path):
    saved = next((ROOT / "data/local/web-discover").glob("*/web-originals.json"), None)
    if not saved:
        pytest.skip("웹 검색 원문 저장본이 필요합니다.")
    records = web_fetch.read_json(saved)
    city, other = [row for row in records.values() if row["status"] == "원문 확인"][:2]
    city_url, other_url = city["url"], other["url"]
    alias = city_url + ("&" if "?" in city_url else "?") + "alias=1"
    failed = city | {"status": "읽기 실패", "body": None, "date": None, "checked_at": "2026-12-23T10:00:00+09:00"}
    changed = city | {"title": "수정한 제목", "checked_at": "2026-12-21T11:00:00+09:00"}
    future = city | {"date": "2026-12-22", "checked_at": "2026-12-22T11:00:00+09:00"}
    for name, originals in (("01", {city_url: city, other_url: other}), ("02", {city_url: failed, alias: changed}),
                            ("03", {city_url: future})):
        snapshot = tmp_path / name
        snapshot.mkdir()
        web_fetch.write_json(snapshot / web.ORIGINALS_FILE, originals)
        web_fetch.write_json(snapshot / web.SEARCH_FILE, {"searches": [{"query": "건강", "urls": list(originals)}]})
        web_fetch.write_json(snapshot / web.LOCAL_FILE, {"documents": [], "lookups": []})

    search = {}
    _, replay = web.replay_originals(tmp_path, search, date(2026, 12, 20))
    assert replay == {city_url: changed, alias: changed, other_url: other}
    assert search["searches"][0]["urls"] == [city_url, other_url, alias]
    assert search["search_count"] == search["estimated_cost_usd"] == 0
    assert web.replay_originals(tmp_path, {}, None)[1][alias] == future


def test_discover_status_cost_fallback_versions_and_replay(connection, tmp_path, monkeypatch, sample):
    secret = "test-search-secret"
    monkeypatch.setenv("PERPLEXITY_API_KEY", secret)
    monkeypatch.setenv("DATA_GO_KR_KEY", "test-local-secret")
    url = web.normalize_url(sample["orgnlUrl"])
    host = web.domain(url)
    listing = f"https://www.{host}/list"
    blocked, undated, failed = (f"https://www.{host}/article/{index}" for index in (1, 2, 3))
    queries = tmp_path / "queries.json"
    web_fetch.write_json(queries, [
        {"query": "범위 검색", "local_title": "건강", "local_code": sample["stdgCd"], "local_domain": host},
        {"query": "실패 검색", "local_title": "건강"},
        {"query": "일반 검색", "local_title": "건강"},
        {"query": "초과 검색", "local_title": "건강"},
    ])
    monkeypatch.setattr(web, "QUERIES", queries)
    searches = []
    lookups = []
    revised = False

    def search(query, key):
        searches.append(query)
        if query == "실패 검색":
            raise RuntimeError()
        return [listing, blocked, undated, failed, f"https://www.{host}/article/{secret}"]

    def lookup(title, code, key):
        lookups.append((title, code))
        return [sample | {"mtxtCn": "담당자: 테스트\n기관 문의 02-1234-5678 info@example.org"}] if code else []

    def request(self, target):
        headers = Message()
        headers["Content-Type"] = "text/html; charset=utf-8"
        if target.endswith("/robots.txt"):
            return b"User-agent: *\nDisallow: /article/1", headers, None
        if target == failed:
            raise web_fetch.FetchError("PDF 미처리", "pypdf가 설치되어 있지 않음")
        assert target != blocked
        when = sample["pstgDt"]
        published = f"{when[:4]}-{when[4:6]}-{when[6:8]}"
        meta = f'<meta property="article:published_time" content="{published}">' if target != undated else ""
        contact = "<p>담당자</p><p>테스트</p><p>문의 02-1234-5678 info@example.org</p>"
        update = "<p>변경된 본문</p>" if revised and target == url else ""
        body = f"<h1>{escape(sample['docTtl'])}</h1>{contact}{update}<p>{secret}</p>"
        return f"<head>{meta}</head><article>{body}</article>".encode(), headers, None

    monkeypatch.setattr(web.perplexity, "search", search)
    monkeypatch.setattr(web.local_gov, "documents", lookup)
    monkeypatch.setattr(web.PublicFetcher, "request", request)
    with Session(connection) as session:
        def event_rows():
            return [session.scalar(select(func.count()).select_from(table)) for table in (Event, Stage)]

        before = event_rows()
        store = tmp_path / "stored"
        first = web.discover(store, max_searches=3, bind=connection)
        assert searches == ["범위 검색", "실패 검색", "일반 검색"]
        assert ("건강", sample["stdgCd"]) in lookups
        assert first[web.SEARCH]["status"] == "일부 실패"
        assert first[web.SEARCH]["failed_count"] == 2
        assert first[web.LOCAL]["new_count"] == 1
        run = session.get(CollectionRun, first[web.SEARCH]["run_id"])
        assert (run.query["search_count"], run.query["estimated_cost_usd"], run.query["stop_reason"]) == (
            3, 0.015, "검색 한도 도달",
        )
        docs = {doc.key: doc for doc in session.scalars(select(Document))}
        assert docs[blocked].status == "수집 금지" and docs[blocked].body is None
        assert docs[undated].status == "원문 확인 대기" and docs[undated].published_at is None
        assert docs[failed].status == "읽기 실패" and docs[failed].body is None
        assert docs[url].status == "원문 확인" and docs[url].published_at == docs[url].visible_at
        assert docs[url].published_at.astimezone(KST).strftime("%Y%m%d") == sample["pstgDt"][:8]
        for written in [*(doc.body or "" for doc in docs.values()),
                        *(path.read_text(encoding="utf-8") for path in store.glob("*/*.json"))]:
            assert all(value not in written for value in ("02-1234-5678", "info@example.org", "테스트", secret))

        repeated = web.discover(store, max_searches=3, bind=connection)
        assert all(run["new_count"] == run["changed_count"] == 0 for run in repeated.values())
        revised = True
        changed = web.discover(store, max_searches=3, bind=connection)
        assert changed[web.LOCAL]["changed_count"] == 1
        versions = session.scalars(select(Document).where(Document.key == url).order_by(Document.id)).all()
        assert len(versions) == 2
        assert versions[-1].visible_at == versions[-1].collected_at
        assert versions[-1].published_at < versions[-1].visible_at

        def network_disabled(*args):
            pytest.fail("저장본 재생이 외부 접속을 시도했습니다.")

        monkeypatch.delenv("PERPLEXITY_API_KEY")
        monkeypatch.delenv("DATA_GO_KR_KEY")
        monkeypatch.setattr(web.perplexity, "search", network_disabled)
        monkeypatch.setattr(web.local_gov, "documents", network_disabled)
        monkeypatch.setattr(web.PublicFetcher, "request", network_disabled)
        web.discover(store, max_searches=0, bind=connection)
        replay = web.discover(store, max_searches=0, bind=connection)
        run = session.get(CollectionRun, replay[web.SEARCH]["run_id"])
        assert run.from_saved and run.query["search_count"] == run.query["estimated_cost_usd"] == 0
        assert all(run["new_count"] == run["changed_count"] == 0 for run in replay.values())
        assert event_rows() == before


@pytest.mark.parametrize("failure_phase", ["read", "save"])
def test_interrupted_discovery_closes_committed_runs(test_engine, tmp_path, monkeypatch, sample, failure_phase):
    monkeypatch.setenv("PERPLEXITY_API_KEY", "test-search-secret")
    monkeypatch.delenv("DATA_GO_KR_KEY", raising=False)
    queries = tmp_path / "queries.json"
    web_fetch.write_json(queries, [{"query": "건강", "local_title": "건강"}])
    monkeypatch.setattr(web, "QUERIES", queries)
    url = web.normalize_url(sample["orgnlUrl"])
    second_url = urljoin(url, "/article/12345")
    monkeypatch.setattr(web.perplexity, "search", lambda *_: [url, second_url])
    run_ids = []
    with test_engine.connect() as observer:
        def read_original(fetcher, target, secrets):
            if target == url:
                running = observer.execute(select(CollectionRun.id, CollectionRun.source).where(
                    CollectionRun.status == "실행 중",
                )).all()
                assert {row.source for row in running} == {web.SEARCH, web.LOCAL}
                run_ids.extend(row.id for row in running)
                if failure_phase == "read":
                    raise LookupError("원문 읽기 테스트 중단")
            return {
                "url": target, "title": sample["docTtl"], "body": None, "date": None,
                "publisher": sample["lclgvNm"], "error": None, "status": "원문 확인 대기",
                "checked_at": "2026-12-19T12:00:00+09:00", "source_type": "지자체·공공기관",
            }

        monkeypatch.setattr(web, "read_original", read_original)
        if failure_phase == "save":
            save_document = web.web_documents.save_document

            def interrupted_save(session, run, record):
                if record["url"] == second_url:
                    session.flush()
                    raise LookupError("문서 저장 테스트 중단")
                return save_document(session, run, record)

            monkeypatch.setattr(web.web_documents, "save_document", interrupted_save)

        try:
            with pytest.raises(LookupError, match="테스트 중단"):
                web.discover(tmp_path / "stored", max_searches=1, bind=test_engine)
            assert len(run_ids) == 2
            with Session(observer) as session:
                rows = session.scalars(select(CollectionRun).where(CollectionRun.id.in_(run_ids))).all()
                assert {run.status for run in rows} == {"실패"}
                assert all(run.finished_at and run.failed_count == 1 for run in rows)
                search_run = next(run for run in rows if run.source == web.SEARCH)
                assert search_run.query["search_count"] == 1
                assert search_run.query["estimated_cost_usd"] == 0.005
                assert search_run.query["stop_reason"] == "수집 중단"
                assert not session.scalars(select(Document).where(Document.run_id.in_(run_ids))).all()
        finally:
            if run_ids:
                with test_engine.begin() as cleanup:
                    cleanup.execute(delete(Document).where(Document.run_id.in_(run_ids)))
                    cleanup.execute(delete(CollectionRun).where(CollectionRun.id.in_(run_ids)))


def test_original_html_from_saved_sample(monkeypatch):
    local = Path(getenv("INBODY_T7_WEB_SAMPLES", ROOT / "data/local/web"))
    sample = local / "06dfb600f4fe793e.html"
    if not sample.is_file():
        pytest.skip("로컬 웹 원본이 없습니다.")
    source = next(row for row in web_fetch.read_json(ROOT / "data/processed/web-sources.json")["자료"]
                  if row["본문_파일"] and sample.stem in row["본문_파일"])
    headers = Message()
    headers["Content-Type"] = "text/html"
    url = source["url"]
    fetcher = web.PublicFetcher(())
    monkeypatch.setattr(fetcher, "follow", lambda _: (sample.read_bytes(), headers, url))
    record = web.read_original(fetcher, url, ())
    assert record["status"] == "원문 확인"
    assert record["date"] == "2026-10-22"
    assert "장비 교체" in record["title"]
    assert "체력" in record["body"]
    assert not web_fetch.CONTACT.search(record["body"])


def test_chosun_publication_date_applies_timezone(connection):
    # 원문에서 확인한 조선비즈 발표 시각이다.
    timestamp = "2026-05-27T23:55:59.558Z"
    title = "“어르신, 보건소에서 건강 관리하세요”…시범 기관 10곳 선정"
    paragraph = "보건복지부는 초고령 사회 보건소에서 어르신 건강 관리를 강화한다고 28일 밝혔다."
    html = f'<meta property="article:published_time" content="{timestamp}"><h1>{title}</h1><p>{paragraph}</p>'
    headers = Message()
    headers["Content-Type"] = "text/html; charset=utf-8"
    url = "https://biz.chosun.com/science-chosun/bio/2026/05/28/67V47CMKSRGCNAQQHM44ISU3GM/"
    published = web_fetch.extract(html.encode(), headers, url, (), publication_only=True)[-1]
    assert published == "2026-05-28"
    assert web_fetch.date_from("2026-05-28T08:55:59.558+09:00") == published
    assert web_fetch.date_from("2026.05.28") == published
    record = dict(url=url, title=title, body=paragraph, status="원문 확인", publisher="조선비즈",
                  date="2026-05-27", source_type="언론", checked_at="2026-12-19T12:00:00+09:00")
    with Session(connection) as session, session.begin():
        run = session.get(CollectionRun, runs.start_saved_run(session, web.SEARCH, None))
        assert web_documents.save_document(session, run, record) == "new_count"
        doc = session.scalar(select(Document).where(Document.url == url))
        event_id = events.save_news(session, "정책", title, "보건복지부")
        events.save_stage(session, event_id, "소식", doc, "확정", "기준 자료")
        record["date"] = published
        assert web_documents.save_document(session, run, record) == "changed_count"
        assert web_documents.save_document(session, run, record) == "duplicate_count"
        assert doc.visible_at.date() == doc.published_at.date() == date(2026, 5, 28)
        assert session.scalar(select(Stage.occurred_at).where(Stage.document_id == doc.id)).astimezone(KST).date() == date(2026, 5, 28)


def test_publication_date_applies_timezone():
    # 원문에서 확인한 조선비즈 발표 시각이다.
    assert web_fetch.date_from("2026-05-27T23:55:59.558Z") == "2026-05-28"
    assert web_fetch.date_from("2026.05.28") == "2026-05-28"


def test_korean_structured_date_wins_over_mislabeled_utc_meta():
    # 정책브리핑 148967369 원문의 두 표기. 화면의 발표일은 2026.06.30이다.
    html = ('<html><head><meta property="article:published_time" content="2026-06-30T16:47:00Z">'
            '<script type="application/ld+json">{"datePublished": "2026-06-30T16:47:00+09:00"}</script></head>'
            '<body><p>학생건강검진, 내년부터 원하는 시간·장소서</p></body></html>').encode()
    headers = Message()
    headers["Content-Type"] = "text/html; charset=utf-8"
    assert web_fetch.extract(html, headers, "https://www.korea.kr/news", [])[3] == "2026-06-30"


def test_publication_date_from_press_pdf(monkeypatch):
    # 정책브리핑에 게시된 복지부 보도자료 첫 페이지의 보도시점과 제목.
    page = "\n".join([
        "- 1 -", "보도시점 2026. 5. 28.(목) 석간", "2026. 5. 28.(목) 06:00", "배포 2026. 5. 27.(수)",
        "보건소 중심 노쇠예방관리로", "어르신 건강수명 높인다",
        "- 2026년 보건소 노쇠예방관리 시범사업 참여 기관 10개소 선정-",
    ])
    monkeypatch.setitem(sys.modules, "pypdf", SimpleNamespace(PdfReader=lambda _: SimpleNamespace(
        pages=[SimpleNamespace(extract_text=lambda: page)],
    )))
    headers = Message()
    headers["Content-Type"] = "application/pdf"
    fetcher = web.PublicFetcher(())
    url = "https://www.korea.kr/common/download.do?fileId=198476461&tblKey=GMN"
    monkeypatch.setattr(fetcher, "follow", lambda _: (b"%PDF-", headers, url))
    record = web.read_original(fetcher, url, ())
    assert record["status"] == "원문 확인"
    assert record["date"] == "2026-05-28"
    assert record["title"] == "보건소 중심 노쇠예방관리로 어르신 건강수명 높인다"
