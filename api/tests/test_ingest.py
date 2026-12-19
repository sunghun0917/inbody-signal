from datetime import date, datetime
from hashlib import sha256
import re
import shutil

import pytest
from sqlalchemy import text

from app.core.config import KST, ROOT
from scripts import g2b_merge


DATA = ROOT / "data"
CANCER = "R26DD20923098"
SPEC = "R26BD00297289"
PYEONGCHANG = ("R26DD20896988", "R26BD00285537", "R26BK01786580", "R26BK01813148")
EXCLUDED_ATTACHMENT = re.compile(
    r"일반\s*조건|특수\s*조건|유의서|서약|각서|동의서|위임장|확약|신청서|집행\s*기준|예규"
)


@pytest.fixture
def db(test_engine):
    yield test_engine
    reset(test_engine)


def reset(db):
    with db.begin() as conn:
        conn.execute(text("TRUNCATE ai_result, stage, judgment, event, document, collection_run"))


def rows(db, sql):
    with db.connect() as conn:
        return conn.execute(text(sql)).mappings().all()


def counts(db):
    return tuple(
        rows(db, f"SELECT count(*) AS n FROM {table}")[0]["n"]
        for table in ("event", "document", "stage", "ai_result")
    )


def ingest(db, saved=DATA, until=None):
    from app.services.ingest import ingest_saved

    return ingest_saved(saved, until, bind=db)["나라장터"]


@pytest.fixture
def attachments():
    if not (DATA / "local/g2b-attach/redacted").is_dir():
        pytest.skip("저장한 첨부 글이 필요합니다")


def saved_subset(tmp_path, numbers):
    shutil.copytree(DATA / "raw", tmp_path / "raw")
    (tmp_path / "processed").mkdir()
    for name in ("g2b-records", "g2b-purchases", "g2b-attachments", "g2b-attachments-ai", "organizations"):
        data = g2b_merge.read_json(DATA / "processed" / f"{name}.json")
        if name == "g2b-purchases":
            data["자료"] = [
                dict(p, 단계=[s for s in p["단계"] if s["번호"] in numbers])
                for p in data["자료"]
                if any(s["번호"] in numbers for s in p["단계"])
            ]
        elif name != "organizations":
            data["자료"] = [r for r in data["자료"] if r["번호"] in numbers]
        g2b_merge.write_json(tmp_path / "processed" / f"{name}.json", data)
    return tmp_path


def stages(db, number=None):
    clause = f"AND key LIKE '%{number}%'" if number else ""
    return rows(db, f"""
        SELECT event_id, document_id, kind, key, link_basis
        FROM stage JOIN document ON document_id = document.id
        WHERE link_status = '확정' {clause}
    """)


def test_full_ingest_preserves_documents_attachments_and_official_links(db, attachments):
    result = ingest(db)
    assert (result["new_count"], result["failed_count"]) == (716, 0)
    assert counts(db)[:2] == (315, 716)
    assert rows(db, "SELECT count(*) AS n FROM event WHERE org_name IS NULL AND buyer_org_name IS NOT NULL")[0]["n"] == 48
    evidence = rows(db, "SELECT result, model, prompt_version FROM ai_result")
    assert sum(len(r["result"]["뽑은 내용"]) for r in evidence) == 548
    assert all(r["model"] == "기존 추출" and r["prompt_version"] == "기록 없음" for r in evidence)
    assert all(
        set(item) == {"항목", "값", "근거", "구분", "위치"}
        for r in evidence for item in r["result"]["뽑은 내용"]
    )

    cancer_id = stages(db, CANCER)[0]["event_id"]
    cancer = [s for s in stages(db) if s["event_id"] == cancer_id]
    assert sorted(s["kind"] for s in cancer) == ["발주계획", "사전규격", "입찰공고", "입찰공고"]
    for s in cancer:
        if s["kind"] in {"발주계획", "사전규격"}:
            assert s["link_basis"] == "공식 번호 R26BK01834287 (공개 2026-11-16T19:28:11+09:00)"
    assert len({stages(db, number)[0]["event_id"] for number in PYEONGCHANG}) == 1
    assert rows(db, "SELECT 1 FROM stage WHERE link_status = '후보' AND link_basis LIKE '후보: %'")

    excluded = {
        ":".join(g2b_merge.stage_key(s))
        for p in g2b_merge.read_json(DATA / "processed/g2b-purchases.json")["자료"]
        if p["구분"] == "제외" for s in p["단계"]
    }
    docs = rows(db, """
        SELECT key, body, attachments, scope FROM document
        JOIN stage ON document_id = document.id JOIN event ON event.id = event_id
        WHERE link_status = '확정' OR link_basis LIKE '후보: 공식 번호 %'
    """)
    assert len(docs) == 716
    for doc in docs:
        assert doc["key"] not in excluded
        if doc["scope"] == "참고":
            assert doc["body"] is None
            assert all(a["체성분_확인"] in {"있음", "없음", "확인 불가"} for a in doc["attachments"])
            continue
        expected = []
        seen = set()
        for item in doc["attachments"]:
            name = item["이름"]
            if item["상태"] != "읽음" or EXCLUDED_ATTACHMENT.search(name) or item["해시"] in seen:
                continue
            if item["해시"]:
                seen.add(item["해시"])
            expected.append(name)
        assert re.findall(r"(?m)^\[첨부: (.*)\]$", doc["body"] or "") == expected
    for row in rows(db, """
        SELECT row_to_json(d)::text AS payload FROM document d
        UNION ALL SELECT row_to_json(e)::text FROM event e
        UNION ALL SELECT row_to_json(a)::text FROM ai_result a
        UNION ALL SELECT row_to_json(s)::text FROM stage s
        UNION ALL SELECT row_to_json(r)::text FROM collection_run r
    """):
        payload = row["payload"]
        assert "\\u0000" not in payload and "\x00" not in payload
        assert not g2b_merge.PHONE.search(payload)
        assert not g2b_merge.MAIL.search(payload)


def test_link_date_warnings_are_separate_from_run_error(db, attachments):
    result = ingest(db)
    assert result["status"] == "성공"
    assert result["error"] is None
    assert len(result["warnings"]) == 8
    assert all("공개 시각 확인 필요" in warning for warning in result["warnings"])
    assert rows(db, "SELECT error FROM collection_run")[0]["error"] is None


def test_opening_time_is_a_fact_without_becoming_the_deadline(db, tmp_path):
    saved = saved_subset(tmp_path, {"20240439133", "R26BK01310579"})
    _keep_attachment_metadata_only(saved)
    ingest(db, saved)
    for stage_number, reason, expected in (
        ("20240439133", "2024-05-02 13:00:00", "2024-05-02T13:00:00+09:00"),
        ("R26BK01310579", "2026-02-10 13:00:00", "2026-02-10T13:00:00+09:00"),
    ):
        raw = rows(db, f"SELECT raw FROM document WHERE key = '입찰공고:{stage_number}:000:'")[0]["raw"]
        assert raw["마감"] == {"at": None, "time_known": False}
        assert {"항목": "개찰", "값": expected, "근거": f"opengDt: {reason}", "위치": "나라장터 응답"} in raw["사실"]


def _keep_attachment_metadata_only(saved):
    path = saved / "processed/g2b-purchases.json"
    purchases = g2b_merge.read_json(path)
    for purchase in purchases["자료"]:
        purchase["구분"] = "참고"
    g2b_merge.write_json(path, purchases)


@pytest.mark.parametrize(("number", "original", "value", "quote"), [
    pytest.param(
        "R26BK01280243", {"prdctClsfcLmtYn": "N", "cmmnSpldmdCorpRgnLmtYn": "N"},
        None, None, id="no-restrictions",
    ),
    pytest.param(
        "R26BK01389077", {"prdctClsfcLmtYn": "Y", "cmmnSpldmdCorpRgnLmtYn": "N"},
        "물품분류 제한", "prdctClsfcLmtYn: Y", id="product-only",
    ),
    pytest.param(
        "R26BK01831529", {"prdctClsfcLmtYn": "Y", "cmmnSpldmdCorpRgnLmtYn": "Y"},
        "물품분류 제한, 공동수급업체 지역 제한",
        "prdctClsfcLmtYn: Y, cmmnSpldmdCorpRgnLmtYn: Y", id="both-restrictions",
    ),
    pytest.param(
        "R26BK01339894", {
            "prdctClsfcLmtYn": "N", "cmmnSpldmdCorpRgnLmtYn": "N",
            "rgnLmtBidLocplcJdgmBssCd": "N", "rgnLmtBidLocplcJdgmBssNm": "본사또는참여지사소재지",
        },
        None, None, id="location-criteria-only",
    ),
])
def test_only_enabled_participation_restrictions_become_one_fact(db, tmp_path, number, original, value, quote):
    saved = saved_subset(tmp_path, {number})
    _keep_attachment_metadata_only(saved)
    assert ingest(db, saved)["failed_count"] == 0
    raw = rows(db, f"SELECT raw FROM document WHERE key = '입찰공고:{number}:000:'")[0]["raw"]
    assert raw["참가제한"] == original
    facts = [item for item in raw["사실"] if item["항목"] == "참가제한"]
    expected = [] if value is None else [{"항목": "참가제한", "값": value, "근거": quote, "위치": "나라장터 응답"}]
    assert facts == expected


def test_zero_budget_is_not_a_fact(db, tmp_path):
    saved = saved_subset(tmp_path, {"R26BD00284075"})
    _keep_attachment_metadata_only(saved)
    assert ingest(db, saved)["failed_count"] == 0
    raw = rows(db, "SELECT raw FROM document WHERE key = '사전규격:R26BD00284075::'")[0]["raw"]
    assert "예산" not in {item["항목"] for item in raw["사실"]}


def test_item_fact_preserves_raw_quote_and_direct_title_evidence(db, tmp_path, attachments):
    saved = saved_subset(tmp_path, {"R26BK01310579", "1434864"})
    shutil.copytree(DATA / "local/g2b-attach/redacted", saved / "local/g2b-attach/redacted")
    assert ingest(db, saved)["failed_count"] == 0
    bid = rows(db, "SELECT raw FROM document WHERE key = '입찰공고:R26BK01310579:000:'")[0]["raw"]
    assert {
        "항목": "품목", "값": ["체지방측정기"], "근거": "purchsObjPrdctList: [1^4218270501^체지방측정기]",
        "위치": "나라장터 응답",
    } in bid["사실"]
    spec = rows(db, "SELECT raw FROM document WHERE key = '사전규격:1434864::'")[0]["raw"]
    assert any(r["필드"] == "prdctClsfcNoNm" and "체성분분석기" in r["값"] for r in spec["품목_근거"])


def test_started_run_is_visible_from_another_connection_during_ingest(db, tmp_path, monkeypatch):
    from app.services import ingest as service

    saved = saved_subset(tmp_path, {CANCER})
    run_id = service.start_run(date(2026, 11, 8), bind=db)
    load_saved = service._load_saved

    def read_while_running(path):
        assert rows(db, "SELECT id, status, finished_at FROM collection_run") == [
            {"id": run_id, "status": "실행 중", "finished_at": None},
        ]
        return load_saved(path)

    monkeypatch.setattr(service, "_load_saved", read_while_running)
    result = service.ingest_saved(saved, run_id=run_id, bind=db)["나라장터"]
    assert (result["run_id"], result["status"], result["new_count"]) == (run_id, "성공", 0)
    assert rows(db, "SELECT status FROM collection_run")[0]["status"] == "성공"


def test_unreadable_saved_input_finalizes_prestarted_run(db, tmp_path):
    from app.services import ingest as service

    run_id = service.start_run(bind=db)
    result = service.ingest_saved(tmp_path, run_id=run_id, bind=db)["나라장터"]
    assert (result["run_id"], result["status"], result["failed_count"]) == (run_id, "실패", 1)
    assert rows(db, "SELECT status, finished_at FROM collection_run")[0]["finished_at"] is not None


def test_finalization_error_rolls_back_documents_and_finishes_run(db, tmp_path, monkeypatch):
    from app.services import ingest as service

    saved = saved_subset(tmp_path, {CANCER})
    run_id = service.start_run(bind=db)
    finish_run = service.runs.finish_run

    def fail_first_finalization(run, *args):
        if args[0]["new_count"]:
            raise RuntimeError("실행 기록 저장 실패")
        return finish_run(run, *args)

    monkeypatch.setattr(service.runs, "finish_run", fail_first_finalization)
    result = service.ingest_saved(saved, run_id=run_id, bind=db)["나라장터"]
    assert (result["status"], result["new_count"], result["failed_count"]) == ("실패", 0, 1)
    assert counts(db) == (0, 0, 0, 0)
    assert rows(db, "SELECT status FROM collection_run")[0]["status"] == "실패"


def test_replay_cutoffs_and_repeat_match_full_ingest(db, attachments):
    assert ingest(db, until=date(2026, 11, 8))["new_count"] > 0
    assert not stages(db, CANCER)
    second = ingest(db, until=date(2026, 11, 10))
    assert (second["new_count"], second["changed_count"], second["failed_count"]) == (4, 0, 0)
    before = counts(db)
    cancer = stages(db, CANCER)
    assert len(cancer) == 1 and stages(db, SPEC)[0]["event_id"] == cancer[0]["event_id"]
    repeat = ingest(db, until=date(2026, 11, 10))
    assert repeat["new_count"] == repeat["changed_count"] == 0
    assert counts(db) == before
    assert ingest(db)["failed_count"] == 0
    assert stages(db, CANCER) == cancer
    full_counts = counts(db)
    repeat_full = ingest(db)
    assert (repeat_full["new_count"], repeat_full["changed_count"], repeat_full["duplicate_count"]) == (0, 0, 716)
    assert counts(db) == full_counts
    reset(db)
    ingest(db)
    assert counts(db) == full_counts


@pytest.mark.parametrize("corrected_at", [None, "2026-11-11 08:00:00"])
def test_changed_document_keeps_previous_version_and_visibility(db, tmp_path, corrected_at):
    saved = saved_subset(tmp_path, {CANCER})
    assert ingest(db, saved)["new_count"] == 1
    path = saved / "processed/g2b-records.json"
    record = g2b_merge.read_json(path)
    record["자료"][0]["제목"] += " (정정)"
    g2b_merge.write_json(path, record)
    if corrected_at:
        raw_path = saved / "raw/2026-12-17/g2b_order_plan.json"
        raw = g2b_merge.read_json(raw_path)
        next(r for r in raw["자료"] if r["orderPlanUntyNo"] == CANCER)["chgDt"] = corrected_at
        g2b_merge.write_json(raw_path, raw)

    assert ingest(db, saved)["changed_count"] == 1
    old, new = rows(db, "SELECT * FROM document ORDER BY id")
    assert old["key"] == new["key"] and old["content_hash"] != new["content_hash"]
    assert old["visible_at"] == datetime(2026, 11, 9, 17, 58, 55, tzinfo=KST)
    assert new["visible_at"] == (
        datetime.fromisoformat(corrected_at).replace(tzinfo=KST) if corrected_at else new["collected_at"]
    )
    linked = stages(db, CANCER)
    assert {r["document_id"] for r in linked} == {old["id"], new["id"]}
    assert len({r["event_id"] for r in linked}) == 1
    assert old["raw"]["마감"] == {"at": "2026-11-30T23:59:59+09:00", "time_known": False}


def test_missing_attachment_fails_one_document_and_finishes_run(db, tmp_path):
    saved = saved_subset(tmp_path, {CANCER, SPEC})
    result = ingest(db, saved)
    assert (result["new_count"], result["failed_count"]) == (1, 1)
    assert rows(db, "SELECT key FROM document")[0]["key"] == f"발주계획:{CANCER}::"
    run = rows(db, "SELECT status, error, finished_at FROM collection_run")[0]
    assert run["status"] == "일부 실패"
    assert "첨부 글" in run["error"]
    assert run["finished_at"] is not None


def test_reference_purchase_gains_body_when_promoted_to_direct(db, tmp_path, attachments):
    number = PYEONGCHANG[2]
    saved = saved_subset(tmp_path, {number})
    assert ingest(db, saved)["new_count"] == 1
    old = rows(db, "SELECT id, body, attachments FROM document")[0]
    assert old["body"] is None
    assert old["attachments"]

    purchase_path = saved / "processed/g2b-purchases.json"
    purchases = g2b_merge.read_json(purchase_path)
    assert purchases["자료"][0]["구분"] == "참고"
    purchases["자료"][0]["구분"] = "직접"
    g2b_merge.write_json(purchase_path, purchases)
    local = saved / "local/g2b-attach/redacted"
    local.mkdir(parents=True)
    for item in g2b_merge.read_json(saved / "processed/g2b-attachments.json")["자료"]:
        if item["상태"] == "읽음":
            filename = sha256(item["링크"].encode()).hexdigest() + ".txt"
            shutil.copy(DATA / "local/g2b-attach/redacted" / filename, local)

    assert ingest(db, saved)["changed_count"] == 1
    docs = rows(db, "SELECT id, body, attachments FROM document ORDER BY id")
    assert docs[0] == old
    assert docs[1]["body"]
    assert docs[1]["attachments"] == old["attachments"]
    assert counts(db)[:3] == (1, 2, 2)

