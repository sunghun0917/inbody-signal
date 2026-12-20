# ai

원문에서 근거와 함께 정보를 추출하는 Python 패키지. OpenAI API에서 구조화된 결과를 받아 원문과 대조한다.

## 내용 추출 실행

저장소 루트에서 로컬 테스트를 실행한다. 테스트는 외부 API에 접속하지 않는다.

~~~powershell
cd ai
uv run pytest -q
~~~

호출 프로세스에 `OPENAI_API_KEY`가 필요할 때는 `uv run --env-file <경로> ...`로 전달한다.
Python에서는 `from inbody_ai import extract`로 가져와 `extract(title, body, budget_usd=remaining)`을 호출한다.
`result.result`에 `뽑은 내용`과 `버린 항목`이 들어 있다. `위치`는 전달된 제목 또는 본문에서 1부터 세는 양 끝 문자 번호다.

성공 결과는 저장소의 `data/local/ai-extract/`에 보관한다. 같은 제목·본문·모델·지시문 버전은 키 없이도 다시 읽을 수 있다.
`budget_usd`의 기본값은 호출당 1달러다. 여러 문서를 처리할 때는 실측 비용을 차감해 남은 한도를 넘긴다.
`reused`가 참이면 `cost_usd`는 이전 호출 비용이며 이번 비용은 0이다. 실패한 호출에서 사용량을 받지 못하면 비용은 비어 있다.

## 유사 사례 검색 설계

| 저장 내용 | 저장소 |
|---|---|
| 벡터 | Qdrant |
| 개체와 관계 | Neo4j |
| 원문 조각, LLM 응답 캐시, 문서 상태 | 로컬 JSON 파일(`data/local/lightrag/`) |

세 저장소는 모두 검색용 사본이다. 사실의 기준은 PostgreSQL이고, 색인은 거기서 다시 만들 수 있다.

- 작업 규칙: [AGENTS.md](AGENTS.md)
- 설계: [근거 판정 설계](../docs/plans/evidence-judgment.md)
- 결정: [ADR-0018](../docs/adr/0018-lightrag-evidence.md), [ADR-0021](../docs/adr/0021-likelihood-first-judgment.md), [ADR-0022](../docs/adr/0022-tech-stack.md)
