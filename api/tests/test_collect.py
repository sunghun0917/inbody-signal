from datetime import datetime, timedelta, timezone
from shutil import copytree
from urllib.error import HTTPError

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import g2b
from app.core.config import KST, ROOT
from app.main import app
from app.models.tables import AiResult, CollectionRun, Document, Judgment, Stage
from app.repositories import events, runs
from app.services import collect, extraction, judging, schedule
from app.services.discover import LOCAL, SEARCH
from app.services.ingest import ingest_saved
from scripts import g2b_merge
from test_ingest import attachments, counts, db, saved_subset


def test_schedule_kst_boundary_and_missed_run():
    six = datetime(2026, 12, 19, 6, tzinfo=KST)
    assert schedule.latest_slot(six.astimezone(timezone.utc)) == six
    assert schedule.latest_slot(six - timedelta(seconds=1)) == six - timedelta(days=1)
    assert schedule.is_due(six, six - timedelta(seconds=1))
    assert schedule.is_due(six, None)
    assert not schedule.is_due(six + timedelta(hours=10), six)


def test_partial_web_run_does_not_start_another_paid_search(db, monkeypatch):
    slot = datetime(2026, 12, 20, 6, tzinfo=KST)
    with Session(db) as session, session.begin():
        session.add_all([
            CollectionRun(source=SEARCH, started_at=slot, finished_at=slot + timedelta(minutes=1),
                          status="일부 실패", failed_count=17, from_saved=False),
            CollectionRun(source=LOCAL, started_at=slot, finished_at=slot + timedelta(minutes=1),
                          status="실패", failed_count=1, from_saved=False),
        ])
    calls = []
    monkeypatch.setattr(schedule, "get_session", lambda: Session(db))
    monkeypatch.setattr(schedule, "collect_sources", lambda *, bind, source: calls.append(source) or {})
    assert schedule._collect_if_due(slot + timedelta(minutes=2))
    assert calls == ["나라장터"]
    assert schedule._collect_if_due(slot + timedelta(days=1))
    assert calls == ["나라장터", None]


def test_purchase_only_collection_records_case_search_on_purchase_run(db, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "시험용 키")

    def stored_purchase(*, bind, run_id, defer):
        with Session(bind) as session, session.begin():
            run = session.get(CollectionRun, run_id)
            run.query = {"calls": {}}
            return runs.finish_run(run, dict(new_count=0, changed_count=0, duplicate_count=0, failed_count=0),
                                   [], defer=defer) | {"analysis_targets": [], "collected": True}

    result = collect.collect_sources(bind=db, source=collect.SOURCE, purchase_collection=stored_purchase)
    with Session(db) as session:
        run = session.get(CollectionRun, result[collect.SOURCE]["run_id"])
        assert run.status == "성공"
        assert run.query["calls"] == {} and run.query["case_search"]["result_count"] == 0


def test_live_purchase_retries_failed_extraction_from_duplicate(db, attachments, tmp_path, monkeypatch):
    number = "R26BK01271025"
    saved = saved_subset(tmp_path / "saved", {number})
    copytree(ROOT / "data/local/g2b-attach/redacted", saved / "local/g2b-attach/redacted")
    incoming = []
    for path in (saved / "raw").glob("*/g2b_bid*.json"):
        payload = g2b_merge.read_json(path)
        original = [row for row in payload["자료"] if row.get("bidNtceNo") == number]
        if original:
            incoming.append((path.name, payload | {"자료": original}))
            g2b_merge.write_json(path, payload | {"자료": [row for row in payload["자료"] if row not in original]})
    assert incoming

    def stored_response(client, saved, live, output, directory, *args):
        assert client.daily_limit == 1000
        for name, payload in incoming:
            g2b_merge.write_json(directory / name, payload)
        copytree(saved / "processed", output, dirs_exist_ok=True)
        return True

    attempts = []

    def reply(title, body, **kwargs):
        attempts.append(title)
        return extraction.ExtractResult(extraction._identity(title, body), {},
                                        status="실패" if len(attempts) == 1 else "성공",
                                        error="시험 연결 끊김" if len(attempts) == 1 else None)

    monkeypatch.delenv("G2B_DAILY_LIMIT", raising=False)
    monkeypatch.setattr(collect, "_download", stored_response)
    monkeypatch.setattr(extraction, "_cached", lambda *args: None)
    monkeypatch.setattr(extraction, "extract", reply)
    first, second, third = [collect.collect_live(bind=db, saved=saved, live=tmp_path / "live") for _ in range(3)]
    assert "AI 분석 실패 1건" in first["error"]
    assert second["duplicate_count"] and second["status"] == third["status"] == "성공"
    assert len(attempts) == 2 and attempts[0] == attempts[1]
    with Session(db) as session:
        assert set(session.scalars(select(AiResult.status).where(AiResult.model != "기존 추출"))) == {"실패", "성공"}


@pytest.mark.parametrize("failure", [429, 22])
def test_daily_limit_survives_another_run(tmp_path, monkeypatch, failure):
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def read(self):
            return b"<OpenAPI_ServiceResponse><cmmMsgHeader><returnReasonCode>22</returnReasonCode></cmmMsgHeader></OpenAPI_ServiceResponse>"

    def response(request, *, timeout):
        if failure == 429:
            raise HTTPError("", 429, "", {}, None)
        return Response()

    monkeypatch.setattr(g2b, "urlopen", response)
    url = "https://apis.data.go.kr/1230000/ao/OrderPlanSttusService/getOrderPlanSttusListThngPPSSrch"
    client = g2b.Client("test", tmp_path)
    with pytest.raises(g2b.DailyLimit):
        list(client.rows(url, {}))
    assert client.calls.total() == 1
    retry = g2b.Client("test", tmp_path)
    with pytest.raises(g2b.DailyLimit):
        list(retry.rows(url, {}))
    assert retry.calls.total() == 0


def test_redacts_before_saving():
    row = {"ofclNm": "담당이름", "bidNtceNm": "담당이름 010-1234-5678 replace@example.invalid key%2Bvalue",
           "bidwinrInfoList": "[1^업체^123^대표이름^1^0^0^2026-12-18]", "ntceInsttNm": "기관"}
    safe = g2b.clean(row, ["key%2Bvalue"])
    assert safe["bidNtceNm"] == "[가림] [가림] [가림] [가림]"
    assert safe["ofclNm"] == "[가림]"
    assert safe["ntceInsttNm"] == "기관"
    assert "대표이름" not in safe["bidwinrInfoList"]


def test_followup_after_deadline_adds_award_and_contract_to_same_purchase(db, attachments, tmp_path, monkeypatch):
    saved, live = tmp_path / "saved", tmp_path / "live"
    for name in ("raw", "processed", "local/g2b-attach/redacted"):
        copytree(ROOT / "data" / name, saved / name)
    number = "R26BK01831529"
    contract_number = "R26TA0253758600"
    deadline = datetime(2026, 11, 27, 10, tzinfo=KST)
    now = datetime(2026, 12, 15, 6, tzinfo=KST)
    response = None
    for path in saved.glob("raw/*/g2b_contract*.json"):
        payload = g2b_merge.read_json(path)
        removed = [row for row in payload["자료"] if row.get("bidNtceNo") == number]
        if removed:
            response = next((row for row in removed if contract_number in row.get("cntrctInfoList", "")), response)
            payload["자료"] = [row for row in payload["자료"] if row not in removed]
            g2b_merge.write_json(path, payload)
    assert response and response["bidwinrInfoList"]
    path = saved / "processed" / g2b_merge.PURCHASES
    purchases = g2b_merge.read_json(path)
    for purchase in purchases["자료"]:
        purchase["단계"] = [stage for stage in purchase["단계"] if
                          (stage["종류"], stage["번호"]) not in {("낙찰", number), ("계약", contract_number)}]
    g2b_merge.write_json(path, purchases)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz) if tz else now.replace(tzinfo=None)

    def sample(self, url, params):
        if url.endswith("/getCntrctProcssIntgOpenThng") and params["bidNtceNo"] == number:
            yield response

    assert ingest_saved(saved, bind=db)["나라장터"]["status"] == "성공"
    with Session(db) as session, session.begin():
        last = now - timedelta(days=1)
        assert last > deadline
        session.add(CollectionRun(source=collect.SOURCE, from_saved=False, status="성공",
                                  started_at=last, finished_at=last))
        event_id = session.scalar(select(Stage.event_id).join(Document, Document.id == Stage.document_id)
                                  .where(Document.key == f"입찰공고:{number}:000:", Stage.link_status == "확정"))
        assert event_id is not None
        pending, ended = events.notice_followups(session, now)
        assert number in pending
        assert {"R26BK01833926", "R26BK01831368"} <= ended
        edge = deadline + timedelta(days=60)
        assert number in events.notice_followups(session, edge)[0]
        assert number not in events.notice_followups(session, edge + timedelta(seconds=1))[0]

    monkeypatch.setattr(runs, "datetime", Clock)
    monkeypatch.setattr(judging, "datetime", Clock)
    monkeypatch.setattr(collect, "_conditions", lambda _: ())
    monkeypatch.setattr(g2b.Client, "rows", sample)
    monkeypatch.setattr(collect.g2b_attach, "fetch", lambda **_: None)
    result = collect.collect_live(bind=db, saved=saved, live=live)
    assert result["status"] == "성공" and result["new_count"] == 2
    with Session(db) as session:
        stages = session.execute(select(Stage.kind, Stage.event_id, Stage.occurred_at)
                                 .join(Document, Document.id == Stage.document_id)
                                 .where(Document.key.in_((f"낙찰:{number}:000:1", f"계약:{contract_number}::")))).all()
        assert {kind for kind, _, _ in stages} == {"낙찰", "계약"}
        assert all(owner == event_id and at > deadline for _, owner, at in stages)
        assert number in events.notice_followups(session, now)[1]


def test_current_button_keeps_partial_results_and_retries_real_cancellation(db, attachments, tmp_path, monkeypatch):
    saved, live = tmp_path / "saved", tmp_path / "live"
    for name in ("raw", "processed"):
        copytree(ROOT / "data" / name, saved / name)
    copytree(ROOT / "data/local/g2b-attach/redacted", saved / "local/g2b-attach/redacted")
    number = "R26BK01831368"
    cancelled = None
    for path in saved.glob("raw/*/g2b_bid*.json"):
        payload = g2b_merge.read_json(path)
        for row in list(payload["자료"]):
            if row["bidNtceNo"] == number and row["bidNtceOrd"] == "001":
                cancelled = row
                payload["자료"].remove(row)
        g2b_merge.write_json(path, payload)
    assert cancelled and cancelled["ntceKindNm"] == "취소공고"
    path = saved / "processed" / g2b_merge.PURCHASES
    purchases = g2b_merge.read_json(path)
    for purchase in purchases["자료"]:
        purchase["단계"] = [stage for stage in purchase["단계"]
                          if (stage["번호"], stage["차수"]) != (number, "001")]
    purchases["자료"] = [purchase for purchase in purchases["자료"] if purchase["단계"]]
    g2b_merge.write_json(path, purchases)

    before = datetime(2026, 11, 16, 10, 11, tzinfo=KST)
    now = before + timedelta(minutes=3)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz) if tz else now.replace(tzinfo=None)

    def current():
        with Session(db) as session:
            return session.execute(select(Judgment.result, Judgment.category)
                                   .join(Stage, Stage.event_id == Judgment.event_id)
                                   .join(Document, Document.id == Stage.document_id)
                                   .where(Document.key == f"입찰공고:{number}:000:", Judgment.mode == "현재").distinct()).one()

    def response(self, url, params):
        if "HrcspSsstndrdInfoService" in url and fail:
            raise g2b.DailyLimit("API 응답코드 22 일일 호출 한도")
        if url.endswith("/getBidPblancListInfoThng02") and params.get("bidNtceNo") == number:
            yield cancelled

    assert ingest_saved(saved, bind=db)["나라장터"]["status"] == "성공"
    with Session(db) as session, session.begin():
        judging.save_judgments(session, "현재", before)
        stale = runs.start_live_run(session, "지방정부 공공문서")
    assert current().result == "우선 대응"
    monkeypatch.setattr("app.core.db.engine", db)
    monkeypatch.setattr(runs, "datetime", Clock)
    monkeypatch.setattr(judging, "datetime", Clock)
    monkeypatch.setattr(collect, "BASELINE", before)
    monkeypatch.setattr(collect.g2b.Client, "rows", response)
    monkeypatch.setattr(collect.g2b_attach, "fetch", lambda **_: None)
    purchase_collection = collect.collect_live
    monkeypatch.setattr(collect, "collect_live", lambda **kwargs: purchase_collection(saved=saved, live=live, **kwargs))
    monkeypatch.setattr(collect.discover, "WEB_DISCOVER_DIR", tmp_path / "web")
    scope = {"mode": "현재", "as_of": now.date().isoformat()}
    fail = True

    with TestClient(app) as client:
        with Session(db) as session, session.begin():
            assert session.get(CollectionRun, stale).status == "실패"
            pending = runs.start_live_run(session, "지방정부 공공문서")
        assert client.post("/api/collection-runs", json=scope).status_code == 409
        with Session(db) as session, session.begin():
            session.get(CollectionRun, pending).status = "실패"
        post = client.post("/api/collection-runs", json=scope)
        assert post.status_code == 202
        first = post.json()["run_ids"][0]
        with Session(db) as session:
            run = session.get(CollectionRun, first)
            assert not run.from_saved and run.status == "일부 실패" and run.new_count >= 1
            assert run.query["since"] == before.isoformat()
            assert runs.last_live_success(session, collect.SOURCE) is None
        assert current().result != "우선 대응"
        size = counts(db)
        now += timedelta(minutes=2)
        fail = False
        second = client.post("/api/collection-runs", json=scope).json()["run_ids"][0]
        with Session(db) as session:
            run = session.get(CollectionRun, second)
            assert run.status == "성공" and run.new_count == run.changed_count == 0
            assert run.query["since"] == before.isoformat()
        assert counts(db) == size

    with Session(db) as session, session.begin():
        judging.save_judgments(session, "재생", judging.judgment_time(datetime(2026, 11, 10).date()))
    replay = TestClient(app).get("/api/signals", params={"mode": "재생", "as_of": "2026-11-10"}).json()
    assert {key: replay["counts"][key] for key in ("우선 대응", "추가 확인", "참고")} == {
        "우선 대응": 1, "추가 확인": 3, "참고": 13,
    }
