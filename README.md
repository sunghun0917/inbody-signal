# InBody Signal KR

공공조달, 정책, 뉴스에서 체성분 측정 수요가 생긴 국내 기관을 찾아, 인바디 국내 영업 담당자가 무엇에 먼저 대응할지 판단하게 돕는 사이트다. 면접 사전과제로 만든 시제품이다.

- **우선 대응:** 지금 참여할 수 있는 나라장터 구매
- **추가 확인:** 수요로 이어질 수 있는 정책·사업 소식과 선행 단계
- **참고:** 체성분 장비 구매 근거가 확인되지 않은 자료

판정은 정해진 규칙으로만 한다. AI는 원문에서 사실을 뽑고 비슷한 과거 사례를 찾는 데 쓴다.

## 실행

Docker Desktop이 필요하다. 인증키 없이 저장한 자료로 실행할 수 있다.

```sh
docker compose up -d --build
docker compose exec api .venv/bin/python -m app.cli ingest --saved /workspace/data --until 2026-11-08
docker compose exec api .venv/bin/python -m app.cli judge --mode 재생 --as-of 2026-11-10
```

http://127.0.0.1:5173 에서 `재생`, `2026-11-10`을 고르고 **수집**을 누른다. 11월 8일까지 넣은 자료에 10일까지의 자료가 더해지고 목록이 바뀐다.

실제 API로 수집하려면 `.env.example`을 `.env`로 복사해 키를 채운다. 키는 저장소에 올리지 않는다.

## 저장소에 없는 자료

아래 자료는 공개 저장소에 넣지 않고 `data/local/`에 둔다. 없으면 첨부에서 읽은 규격, 정책·사업 소식, 제품 사진이 빠진다.

| 자료 | 위치 |
|---|---|
| 나라장터 첨부에서 뽑은 글 | `data/local/g2b-attach/` |
| 저장한 소식 원문과 AI 추출 결과 | `data/local/web-discover/`, `data/local/ai-extract/` |
| 제품 사진 | `data/local/products/` |
| 과거 사례 색인 | `data/local/lightrag/`와 Docker 볼륨 |

## 구조

| 폴더 | 맡는 일 |
|---|---|
| `web/` | React 화면 |
| `api/` | 수집, PostgreSQL, 규칙 판정, HTTP API ([명령 설명](api/README.md)) |
| `ai/` | 사실 추출, LightRAG 과거 사례 검색 |
| `data/` | 저장한 원본과 정리한 자료 |
| `docs/` | [요구사항](docs/requirements/requirements.md), [결정 기록](docs/adr/README.md), [검증 보고서](docs/report/README.md), [AI 결과를 고친 기록](docs/ai-review-log.md) |

## 한계

- 실제 서비스가 아닌 시제품이다. 로그인과 권한이 없다.
- 시연의 기준일은 2026-11-10이며 현재 열린 공고가 아니다.
- 과거 사례는 시연 소식에 맞춰 고른 18건이다.
