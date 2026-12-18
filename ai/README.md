# ai

원문에서 사실을 뽑고 비슷한 과거 사례를 찾는 Python 패키지. LightRAG와 OpenAI API를 쓴다.

**상태: 아직 코드가 없다.** 실행 방법은 코드가 생기고 실제로 실행해 본 뒤 적는다.

| 저장 내용 | 저장소 |
|---|---|
| 벡터 | Qdrant |
| 개체와 관계 | Neo4j |
| 원문 조각, LLM 응답 캐시, 문서 상태 | 로컬 JSON 파일(`data/local/lightrag/`) |

세 저장소는 모두 검색용 사본이다. 사실의 기준은 PostgreSQL이고, 색인은 거기서 다시 만들 수 있다.

- 작업 규칙: [AGENTS.md](AGENTS.md)
- 설계: [근거 판정 설계](../docs/plans/evidence-judgment.md)
- 결정: [ADR-0018](../docs/adr/0018-lightrag-evidence.md), [ADR-0021](../docs/adr/0021-likelihood-first-judgment.md), [ADR-0022](../docs/adr/0022-tech-stack.md)
