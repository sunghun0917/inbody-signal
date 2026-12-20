import asyncio
from contextlib import asynccontextmanager
import json
from types import SimpleNamespace

from lightrag import LightRAG
import numpy as np

from inbody_ai import cases


def test_case_retry_and_skip(tmp_path, monkeypatch):
    calls = []
    failed = False

    async def complete(prompt, **kwargs):
        nonlocal failed
        name = "양산시보건소" if "양산시보건소가 측정한다" in prompt else "보령시보건소"
        calls.append(name)
        if name == "보령시보건소" and not failed:
            failed = True
            raise RuntimeError("가짜 API 오류")
        return json.dumps({"entities": [{"name": name, "type": "기관", "description": f"{name}가 측정한다."}],
                           "relationships": []}, ensure_ascii=False)

    async def embed(texts):
        return np.ones((len(texts), cases.DIMENSIONS))

    def local_rag(**options):
        return LightRAG(**(options | {"vector_storage": "NanoVectorDBStorage", "graph_storage": "NetworkXStorage"}))

    monkeypatch.setattr(cases, "LightRAG", local_rag)
    texts = {"P-031": "양산시보건소가 측정한다.", "P-038": "보령시보건소가 측정한다."}

    async def run():
        rag = cases._rag(tmp_path, complete, embed)
        try:
            await rag.initialize_storages()
            results = []
            for _ in range(3):
                result = {"완료": [], "건너뜀": [], "실패": {}}
                await cases._process(rag, texts, lambda key: None, result)
                results.append(result)
            changed = {"완료": [], "건너뜀": [], "실패": {}}
            await cases._process(rag, {"P-031": "바뀐 글"}, lambda key: None, changed)
            assert changed == {"완료": [], "건너뜀": [],
                               "실패": {"P-031": "저장된 사례의 글이 현재 글과 다릅니다."}}
            return results
        finally:
            await rag.finalize_storages()

    first, second, third = asyncio.run(run())
    assert first["완료"] == ["P-031"] and list(first["실패"]) == ["P-038"]
    assert second == {"완료": ["P-038"], "건너뜀": ["P-031"], "실패": {}}
    assert third == {"완료": [], "건너뜀": list(texts), "실패": {}}
    assert calls == ["양산시보건소", "보령시보건소", "보령시보건소"]


def test_identical_documents_keep_separate_case_chunks(tmp_path, monkeypatch):
    def local_rag(**options):
        return LightRAG(**(options | {"vector_storage": "NanoVectorDBStorage", "graph_storage": "NetworkXStorage"}))

    async def complete(*args, **kwargs):
        return '{"entities": [], "relationships": []}'

    async def embed(texts):
        return np.ones((len(texts), cases.DIMENSIONS))

    monkeypatch.setattr(cases, "LightRAG", local_rag)
    text = "기관 유형: 공공병원 (병원)"
    unique = "기관 유형: 대학병원 (병원)"
    texts = cases.distinct_documents({"A": text, "B": text, "C": unique})
    assert texts == {"A": text + "\n사례 번호: A", "B": text + "\n사례 번호: B", "C": unique}

    async def run():
        rag = cases._rag(tmp_path, complete, embed)
        await rag.initialize_storages()
        try:
            result = {"완료": [], "실패": {}, "건너뜀": []}
            await cases._process(rag, texts, lambda key: None, result)
            assert result == {"완료": ["A", "B", "C"], "실패": {}, "건너뜀": []}
            chunks = set()
            for key in texts:
                row = await rag.doc_status.get_by_id("case-" + key)
                assert row["chunks_count"] == 1
                chunks.update(row["chunks_list"])
            assert len(chunks) == 3
        finally:
            await rag.finalize_storages()

    asyncio.run(run())


def test_search_uses_ordered_chunks_and_caches_by_prompt(tmp_path, monkeypatch):
    calls, retrievals = [], []

    async def complete(prompt, *, model, response_format):
        assert model == cases.KEYWORD_MODEL
        assert response_format == {"type": "json_object"}
        calls.append(prompt)
        high = [] if len(calls) == 1 else ["건강관리"]
        return json.dumps({"high_level_keywords": high, "low_level_keywords": []})

    async def query_data(query, param):
        assert (param.top_k, param.chunk_top_k, param.enable_rerank) == (5, 30, False)
        retrievals.append((param.mode, param.hl_keywords, param.ll_keywords))
        ordered = ["P-006", "S-001", "P-006"] if param.mode == "global" else ["S-001", "P-006"]
        return {"data": {"chunks": [{"file_path": key} for key in ordered], "entities": [{"description": "미사용"}]}}

    @asynccontextmanager
    async def fake_rag(directory, result, case_number):
        yield SimpleNamespace(aquery_data=query_data), complete

    monkeypatch.setattr(cases, "_open_rag", fake_rag)
    query = "건강관리 사업"
    first = asyncio.run(cases.search(tmp_path, query))
    assert first == asyncio.run(cases.search(tmp_path, query))
    assert (first["고수준"], first["저수준"]) == (["P-006", "S-001"], ["S-001", "P-006"])
    assert retrievals == [("global", [query], [query]), ("local", [query], [query])] * 2
    assert len(calls) == 1
    monkeypatch.setattr(cases, "KEYWORD_PROMPT", cases.KEYWORD_PROMPT + "\n변경")
    asyncio.run(cases.search(tmp_path, query))
    assert len(calls) == 2
    assert retrievals[-2:] == [("global", ["건강관리"], ["건강관리"]), ("local", ["건강관리"], ["건강관리"])]
