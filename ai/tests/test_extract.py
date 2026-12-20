import json
from decimal import Decimal
from pathlib import Path

import httpx
from openai import AuthenticationError
import pytest

from inbody_ai import client, extract


ROOT = Path(__file__).resolve().parents[2]
TITLE = "2026년 농어촌의료서비스개선사업 체성분분석기 구입"
NOTICE = "입찰마감 2026-04-15 10:00:00\n체성분분석기 1대 ※ 세부내역 규격서 참조"


def fact(item, value, quote):
    return {"항목": item, "값": value, "근거": quote, "구분": "사실"}


def mock_facts(monkeypatch, rows):
    def request(*args):
        return client.Reply(json.dumps({"뽑은 내용": rows}), 100, 20)

    monkeypatch.setattr(client, "request", request)


def test_partial_validation_and_keyless_cache(monkeypatch, tmp_path):
    quote = "체성분분석기 1대 ※ 세부내역 규격서 참조"
    assert TITLE in (ROOT / "data/processed/g2b-records.json").read_text(encoding="utf-8")
    mock_facts(monkeypatch, [
        fact("수량", "1대", "체성분\n분석기1대 ※\n세부내역 규격서 참조"),
        fact("품목", "체성분분석기", TITLE),
        fact("수량", "2대", quote),
        fact("수량", "1 SET", quote),
        fact("예산", "900원", "예산 900원"),
        fact("측정방식", "BIA", quote),
        fact("일정", "2026-04-10", "입찰마감 2026-04-15 10:00:00"),
        fact("일정", "15개월", "입찰마감 2026-04-15 10:00:00"),
        fact("품목", "체성분분석기", "입찰마감 체성분분석기"),
    ])
    first = extract(TITLE, NOTICE, cache_dir=tmp_path)
    assert first.status == "성공"
    assert first.api_called and first.cost_usd == Decimal("0.000200")
    kept = first.result["뽑은 내용"]
    assert [row["값"] for row in kept] == ["1대", "체성분분석기"]
    assert kept[0]["근거"] == quote
    assert kept[0]["위치"] == f"본문 문자 {NOTICE.index(quote) + 1}–{len(NOTICE)}"
    assert len(first.result["버린 항목"]) == 7
    assert NOTICE not in str(first.request)

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(client, "request", lambda *args: pytest.fail("캐시가 있으면 호출하지 않아야 합니다."))
    second = extract(TITLE, NOTICE, cache_dir=tmp_path, budget_usd=0)
    assert second.reused and not second.api_called
    assert second.result == first.result and second.cost_usd == first.cost_usd
    limited = extract(TITLE, NOTICE + "\n", cache_dir=tmp_path, budget_usd=0)
    assert limited.status == "실패" and "한도" in limited.error


@pytest.mark.parametrize("text", ["{", '{"뽑은 내용":[{"근거":"원문"}]}', "null"])
def test_invalid_response_is_retriable(monkeypatch, tmp_path, text):
    monkeypatch.setattr(client, "request", lambda *args: client.Reply(text, 100, 20))
    result = extract(TITLE, NOTICE, cache_dir=tmp_path)
    assert result.status == "실패" and "형식" in result.error
    assert result.cost_usd == Decimal("0.000200")
    assert not list(tmp_path.iterdir())
    mock_facts(monkeypatch, [])
    retry = extract(TITLE, NOTICE, cache_dir=tmp_path)
    assert retry.status == "성공" and not retry.reused


def test_api_error_does_not_return_the_key(monkeypatch, tmp_path):
    key = "test-secret"
    monkeypatch.setenv("OPENAI_API_KEY", key)

    def unauthorized(**kwargs):
        response = httpx.Response(401, request=httpx.Request("POST", "https://api.openai.com/v1/responses"))
        raise AuthenticationError(f"Unauthorized: {key}", response=response, body=None)

    monkeypatch.setattr(client, "OpenAI", unauthorized)
    result = extract(TITLE, NOTICE, cache_dir=tmp_path)
    assert result.status == "실패" and "401" in result.error
    assert key not in str(result)


def test_redaction_keeps_evidence_location(monkeypatch, tmp_path):
    prefix = "문의: 김가명 (010-1111-2222), hidden@example.test\n"
    quote = "체성분분석기 1대 ※ 세부내역 규격서 참조"

    def request(document, *_):
        for private in ("김가명", "010-1111-2222", "hidden@example.test"):
            assert private not in document
        return client.Reply(json.dumps({"뽑은 내용": [fact("수량", "1대", quote)]}), 100, 20)

    monkeypatch.setattr(client, "request", request)
    result = extract(TITLE, prefix + NOTICE, cache_dir=tmp_path)
    row, = result.result["뽑은 내용"]
    assert row["위치"] == f"본문 문자 {len(prefix) + NOTICE.index(quote) + 1}–{len(prefix + NOTICE)}"
    assert "hidden@example.test" not in next(tmp_path.iterdir()).read_text(encoding="utf-8")


def test_national_cancer_center_attachment(monkeypatch, tmp_path):
    filename = "7029c5c84a594670cd1bfee199574c93d7fabc21d592b8a26aec225261fddf7a.txt"
    relative = Path("data/local/g2b-attach/redacted") / filename
    sample = next((path for path in (ROOT / relative, Path("C:/inbody-signal") / relative) if path.is_file()), None)
    if sample is None:
        pytest.skip("국립암센터 원본 첨부가 로컬에 없습니다.")
    body = sample.read_text(encoding="utf-8")
    mock_facts(monkeypatch, [fact("수량", "1 SET", "영문 Body Compostion Analyzer 1 SET")])
    result = extract("[연구비품] 체성분분석기", body, cache_dir=tmp_path)
    row, = result.result["뽑은 내용"]
    assert row["항목"] == "수량" and row["값"] == "1 SET"
