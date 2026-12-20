from collections import Counter
from datetime import date, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import KST, ROOT
from app.main import app
from app.models.tables import Document, Judgment, Stage
from app.repositories.documents import save_document
from app.repositories.events import save_stage
from app.repositories.runs import running_saved_run
from app.services import judging, signals
from app.services.ingest import ingest_saved, start_run
from test_ingest import attachments, db


REPLAY = {"mode": "재생", "as_of": "2026-11-10"}
NATIONAL_TITLE = "[연구비품] 체성분분석기"


def test_deadline_urgency():
    now = datetime(2026, 11, 10, 23, 59, 59, tzinfo=KST)
    week = now + timedelta(days=7)
    assert signals.is_urgent("사전규격", week, now)
    assert signals.is_urgent("입찰공고", week, now)
    assert not signals.is_urgent("입찰공고", week + timedelta(seconds=1), now)
    assert not signals.is_urgent("발주계획", week, now)
    items = [
        {"event_id": event_id, "result": result, "stage": stage, "published_at": published,
         "deadline": {"at": due, "urgent": signals.is_urgent(stage, due, now)}}
        for event_id, result, stage, published, due in [
            (1, "우선 대응", "입찰공고", now, week + timedelta(seconds=1)),
            (2, "우선 대응", "사전규격", now, week + timedelta(seconds=1)),
            (3, "우선 대응", "발주계획", now, week),
            (4, "우선 대응", "사전규격", now, week),
            (5, "우선 대응", "입찰공고", now, week - timedelta(seconds=1)),
            (7, "추가 확인", "사전규격", now, week),
            (6, "추가 확인", "입찰공고", now, week),
            (8, "추가 확인", "사전규격", now + timedelta(seconds=1), week),
            (9, "참고", "입찰공고", now, week),
        ]
    ]
    assert [item["event_id"] for item in sorted(items, key=signals._sort_key)] == [5, 4, 3, 2, 1, 8, 6, 7, 9]


def test_replay_collection_and_queries(db, attachments, monkeypatch, tmp_path):
    from app.services import collect as collection_service, discover

    def size(model):
        with Session(db) as session:
            return session.scalar(select(func.count()).select_from(model))

    def judge(day, mode="재생", at=None):
        with Session(db) as session, session.begin():
            return judging.save_judgments(session, mode, at or judging.judgment_time(day))

    monkeypatch.setattr("app.core.db.engine", db)
    monkeypatch.setattr(discover, "WEB_DISCOVER_DIR", tmp_path)
    saved = ROOT / "data"
    assert ingest_saved(saved, date(2026, 11, 8), bind=db)["나라장터"]["status"] == "성공"
    judge(date(2026, 11, 10))
    before = size(Document)
    stale = start_run(date(2026, 11, 10), bind=db)

    with TestClient(app) as client:
        def listing(scope=REPLAY):
            response = client.get("/api/signals", params=scope)
            assert response.status_code == 200, response.text
            return response.json()

        def run_status(run_id):
            return next(run for run in client.get("/api/collection-runs").json()["items"] if run["id"] == run_id)

        def collect():
            response = client.post("/api/collection-runs", json=REPLAY)
            assert response.status_code == 202, response.text
            return run_status(response.json()["run_ids"][0])

        assert run_status(stale)["status"] == "실패"
        assert not any(item["title"] == NATIONAL_TITLE for item in listing()["items"])
        assert client.post("/api/collection-runs", json=REPLAY | {"mode": "다른 값"}).status_code == 422
        for invalid in ("2026-11-31", "20261110", "2999-01-01"):
            assert client.get("/api/signals", params=REPLAY | {"as_of": invalid}).status_code == 422
            assert client.post("/api/collection-runs", json=REPLAY | {"as_of": invalid}).status_code == 422
        absent = client.get("/api/signals", params=REPLAY | {"as_of": "2026-11-09"})
        assert (absent.status_code, absent.json()["detail"]) == (404, "이 기준일의 판정이 없습니다")
        assert client.get("/api/signals/0", params=REPLAY).status_code == 404

        running = start_run(date(2026, 11, 8), bind=db)
        assert client.post("/api/collection-runs", json=REPLAY).status_code == 409
        ingest_saved(saved, run_id=running, bind=db)

        def fail(*args):
            raise RuntimeError("판정 오류")

        with monkeypatch.context() as patch:
            patch.setattr(collection_service, "save_judgments", fail)
            failed = collect()
        assert (failed["status"], failed["failed_count"], size(Document)) == ("실패", 1, before)

        added = collect()
        assert (added["status"], added["new_count"]) == ("성공", 4)
        national = next(item for item in listing()["items"] if item["title"] == NATIONAL_TITLE)
        assert national["org_name"] == "국립암센터"
        assert national["result"] == "우선 대응"
        assert national["budget_bundle"] is False
        count = size(Judgment)
        repeated = collect()
        assert (repeated["status"], repeated["new_count"], size(Judgment)) == ("성공", 0, count)

        assert ingest_saved(saved, bind=db)["나라장터"]["status"] == "성공"
        for day, expected in (
            (date(2026, 11, 10), {"우선 대응": 1, "추가 확인": 3, "참고": 13, "구매 이력": 122, "진행 확인 안 됨": 163}),
            (date(2026, 12, 19), {"추가 확인": 2, "참고": 7, "구매 이력": 137, "진행 확인 안 됨": 169}),
        ):
            judge(day)
            with Session(db) as session:
                rows = session.scalars(select(Judgment).where(Judgment.as_of == judging.judgment_time(day)))
                assert Counter(row.result or row.category for row in rows) == expected
        replay = listing()
        assert replay["counts"] == {"전체": 17, "우선 대응": 1, "추가 확인": 3, "참고": 13}
        references = [item for item in replay["items"] if item["result"] == "참고"]
        assert len(references) == 13 and all(item["source_url"] for item in references)
        response = client.get(f"/api/signals/{national['event_id']}", params=REPLAY)
        assert response.status_code == 200
        for number in ("R26BK01834287", "R26BK01859128"):
            assert number not in response.text
            assert number not in str(replay)
        detail = response.json()
        assert "similar_cases" not in detail
        assert detail["budget_bundle"] is False
        assert detail["top_evidence"]["text"] == "품목 · 체지방측정기"
        jincheon = next(item for item in replay["items"] if item["org_name"] == "충청북도 진천군"
                       and item["title"].startswith("[긴급]진천군 AI디지털배움터"))
        assert jincheon["top_evidence"]["text"] == "품목 · 체지방측정기 외 13종"
        cheorwon = next(item for item in replay["items"] if item["org_name"] == "강원특별자치도 철원군"
                        and item["title"] == "2026년 농어촌의료서비스개선사업 보건의료장비 구매")
        for item, budget in ((jincheon, 149500000), (cheorwon, 42700000)):
            assert item["budget"] == budget
            assert item["budget_bundle"] is True
            bundle_detail = client.get(f"/api/signals/{item['event_id']}", params=REPLAY).json()
            assert bundle_detail["budget_bundle"] is True
        evidence = {item["item"]: item for item in detail["evidence"]}
        assert evidence["예산"]["quote"] == "asignBdgtAmt: 23960000"
        assert evidence["예산"]["location"] == "나라장터 응답 · 배정예산"
        assert {"label": "예산", "value": 23960000, "highlighted": True} in evidence["예산"]["fields"]
        assert evidence["의견 마감"]["location"] == "나라장터 응답 · 의견 마감"
        assert evidence["주파수"]["location"] == "첨부 규격서(파일 이름 없음)"
        assert [product["name"] for product in detail["products"]] == ["InBody970S", "BWA2.0S"]
        assert "주파수 5·50·250·500·1000·3000 kHz 지원" in detail["products"][0]["matched"]
        assert "내장지방 단면적 확인" in detail["products"][0]["matched"]
        assert detail["products"][0]["unknown"] == []
        wonkwang = next(item for item in replay["items"] if item["org_name"] == "원광대학교"
                       and item["title"] == "체성분분석기 1대 외 4종 구입")
        assert wonkwang["top_evidence"]["text"] == "품목 · 체성분분석기 1대 외 4종"
        wonkwang_detail = client.get(f"/api/signals/{wonkwang['event_id']}", params=REPLAY).json()
        bundle = next(item for item in wonkwang_detail["evidence"] if item["item"] == "품목")
        assert bundle["content"] == "체성분분석기 1대 외 4종"
        assert bundle["quote"] == (
            "prdctDtlList: [1^4218152201^보행분석계]\nprdctClsfcNoNm: 체성분분석기 1대 외 4종 구입"
        )
        model = wonkwang_detail["products"][0]
        assert model["name"] == "InBody380"
        assert "규격서에 적힌 기준 모델" in model["matched"]
        assert any(field["highlighted"] for item in detail["evidence"] for field in item["fields"])
        no_specs = next(item for item in replay["items"] if item["title"] == "농어촌 의료서비스 개선사업체성분 분석기 구입")
        assert no_specs["result"] == "추가 확인"
        assert client.get(f"/api/signals/{no_specs['event_id']}", params=REPLAY).json()["products"] == []

        current_time = judging.judgment_time(date(2026, 12, 19))
        judge(None, "현재", current_time - timedelta(seconds=2))
        count = size(Judgment)
        judge(None, "현재", current_time)
        assert size(Judgment) == count
        current = listing({"mode": "현재", "as_of": "2026-12-19"})
        assert current["counts"]["전체"] == 9
        assert listing() == replay
        assert {"mode": "현재", "as_of": "2026-12-19"} in client.get("/api/judgment-dates").json()["items"]

    revision_at = judging.judgment_time(date(2026, 11, 11))
    revision_run = start_run(bind=db)
    with Session(db) as session, session.begin():
        stage, original = session.execute(
            select(Stage, Document).join(Document, Stage.document_id == Document.id)
            .where(Stage.event_id == national["event_id"], Document.key.startswith("사전규격:R26BD00297289:"))
        ).one()
        fields = {name: getattr(original, name) for name in ("url", "body", "attachments", "raw", "published_at", "time_known")}
        run = running_saved_run(session, "나라장터", revision_run)
        changed, outcome = save_document(session, original.key, "정정본 테스트", fields | {"title": "정정된 사전규격"}, run, revision_at)
        assert outcome == "changed_count"
        save_stage(session, stage.event_id, stage.kind, changed, stage.link_status, stage.link_basis)
        for instant, expected_id in ((revision_at - timedelta(seconds=1), original.id), (revision_at, changed.id)):
            docs = judging.load_cases(session, instant, [national["event_id"]])[national["event_id"]].case.docs
            assert [doc.document_id for doc in docs if doc.kind == "사전규격"] == [expected_id]
