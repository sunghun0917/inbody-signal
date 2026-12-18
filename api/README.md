# api

공개 자료를 수집하고 판정해 화면에 넘겨주는 서버. FastAPI와 PostgreSQL을 쓴다.

**상태: 아직 코드가 없다.** 실행 방법은 코드가 생기고 실제로 실행해 본 뒤 적는다.

```text
공공 API·검색 → 원본 저장 → 정제·묶기 → PostgreSQL → 규칙 판정 → web
                                              ↕
                                        ai (추출, 유사 사례)
```

- 작업 규칙: [AGENTS.md](AGENTS.md)
- 표 구조: [DB 설계](../docs/plans/db-design.md)
- 판정 기준: [자료별 판정 순서](../docs/plans/judgment-rules.md)
- 데이터 위치: [데이터 폴더 안내](../data/README.md)
