# 개발 계획

- 상태: 검토 대기
- 날짜: 2026-12-19
- 실행 방법: Orca 오케스트레이션. 코디네이터(Claude)가 지시서를 쓰고 Codex 워커가 구현한다
- 기준 문서: [요구사항 v0.15](../requirements/requirements.md), [DB 설계](db-design.md), [판정 순서](judgment-rules.md), [근거 판정 설계](evidence-judgment.md), [확정 화면 시안](https://claude.ai/artifact/Mr43CQpxb7xdgjXcr6SSTV)

**목표:** 공개 자료를 수집해 시그널로 묶고, 규칙으로 판정한 이유와 근거를 화면에서 확인하는 PoC를 만든다.

**순서의 원칙:** 시연에 꼭 필요한 흐름을 저장된 자료로 먼저 끝까지 연결한다. 외부 키와 비용이 필요한 AI 기능은 그 뒤에 붙인다. 뒤 단계가 늦어져도 앞 단계까지는 시연할 수 있다.

## 한눈에 보기

```text
1단계 바탕          T1 DB와 실행 환경
                       │
2단계 동시 진행     T2 저장본 넣기 ─ T3 판정 규칙 ─ T4 화면
                       │                │             │
3단계 연결          T5 판정 저장과 조회 API ──────────┘
                       ▼
                 ★ 중간 점검 1: 국립암센터가 실제 값으로 화면에 나옴 (AI 키 없이 가능)
                       │
4단계 동시 진행     T6 나라장터 수집 ─ T7 웹 자료 수집 ─ T8 AI 내용 추출
                       ▼
                 T9 웹 시그널과 나라장터 추출 연결
                 ★ 중간 점검 2: 춘천시 '추가 확인'과 수집 시연이 됨 (과제 필수 조건 충족)
                       │
5단계               T10-1 과거 사례 색인 → T10-2 검색 → T11 검색 성능 평가 → T10-3 비교와 화면
                       ▼
6단계               T12 EC2 배포와 시연 점검
```

| 작업 | 맡는 일 | 폴더 | 먼저 끝나야 할 것 | 필요한 키 |
|---|---|---|---|---|
| T1 | DB 7개 테이블, Docker Compose, API 뼈대 | `api/`, 루트 | 없음 | 없음 |
| T2 | 저장한 나라장터 원본을 DB에 넣고 구매 건으로 묶기 | `api/` | T1 | 없음 |
| T3 | 판정 규칙과 설명·근거 문장 | `api/` | T1 | 없음 |
| T4 | 목록, 시그널 상세, 근거 상세, 수집 이력 화면 | `web/` | T1 | 없음 |
| T5 | 판정 저장, 추천 제품, 조회 API, 화면 연결 | `api/`, `web/` | T2~T4 | 없음 |
| T6 | 나라장터 실제 수집, 하루 한 번 실행 | `api/` | T5 | `DATA_GO_KR_KEY` (있음) |
| T7 | 웹 검색으로 찾고 원문 확인 | `api/` | T5 | `PERPLEXITY_API_KEY` (있음) |
| T8 | 문서에서 사실과 근거 문장 뽑기 | `ai/` | T1 | `OPENAI_API_KEY` (있음) |
| T9 | 춘천시·정책 시그널 판정까지 연결, 새 나라장터 공고의 AI 추출 연결 | `api/` | T6, T7, T8 | 위와 같음 |
| T10-1 | 웹 사례를 DB에 넣고 과거 사례를 LightRAG에 색인 | `ai/`, `api/` | 중간 점검 2 | `OPENAI_API_KEY` |
| T10-2 | 비슷한 사례의 번호를 찾음 | `ai/`, `api/` | T10-1 | `OPENAI_API_KEY` |
| T11 | LightRAG와 조건 검색 비교 평가, 쓸 검색 결정 | `ai/` | T10-2 | `OPENAI_API_KEY` |
| T10-3 | 찾은 사례의 공통점과 차이점, 화면 표시 | `ai/`, `api/` | T11 | `OPENAI_API_KEY` |
| T12 | EC2 배포, 실행 안내서, 시연 점검 | 루트 | T9 | AWS |

## 모든 작업에 적용할 조건

- Python 3.11 이상, uv, FastAPI, PostgreSQL 17. 화면은 React, TypeScript, Vite, npm.
- 테이블은 7개만 쓴다. 같은 자료를 다시 넣어도 행이 늘지 않아야 한다.
- 판정은 `우선 대응`, `추가 확인`, `참고`만 쓰고 규칙 코드로만 정한다. 과거 사례는 판정을 바꾸지 않는다.
- 공식 번호나 원문에 적힌 연결로만 묶는다. 나머지는 `후보`다.
- 테스트는 `data/`의 실제 원본으로 한다. 화면에는 테스트 자료를 넣지 않는다.
- 자동 테스트는 외부 API를 부르지 않는다.
- 인증키는 `.env`에서만 읽고 로그, 원본, 보고에 남기지 않는다. 담당자 이름·전화·이메일은 저장 전에 가린다.
- 워커는 커밋, push, PR을 하지 않는다.

## 꼭 시험할 예외

| 상황 | 기대하는 결과 | 작업 |
|---|---|---|
| 기준일 뒤에 생긴 번호로 두 자료가 이어짐 | 재생에서는 `후보`로 표시 | T3 |
| 재공고 뒤에 앞 공고의 마감이 지남 | 마지막 공고로 판정 | T3 |
| 마감이 날짜만 있음 | 그날 끝까지 열린 것으로 보고 "시각 미확인" 표시 | T3 |
| 수집 중 일부 출처가 실패 | 성공한 자료는 남고 실행은 `일부 실패`로 기록 | T6 |
| AI가 준 근거 문장이 원문에 없음 | 그 값을 버리고 "확인 필요"로 표시 | T8 |

## 작업 사이의 약속

같은 단계의 워커가 서로 기다리지 않도록 이름과 형식을 미리 정한다. 바꿔야 하면 워커가 고치지 않고 코디네이터에게 묻는다.

### 명령

```text
uv run python -m app.cli ingest --saved <폴더> [--until YYYY-MM-DD]  저장한 원본을 DB에 넣음. until은 그날까지 나온 자료만 (T2)
uv run python -m app.cli judge --mode 재생 --as-of 2026-11-10  기준일로 판정 (T5)
uv run python -m app.cli judge --mode 현재                    지금 시각으로 판정 (T5)
uv run python -m app.cli collect --source 나라장터            실제 수집 (T6)
```

날짜만 주면 한국 시각 그날 23:59:59로 본다.

### 판정 함수 (T3이 만들고 T5가 부름)

`api/app/services/judge.py`. DB와 외부 API를 부르지 않는다.

```python
@dataclass(frozen=True)
class StageDoc:
    document_id: int
    kind: str                      # stage_kind 값
    number: str | None
    title: str
    visible_at: datetime
    occurred_at: datetime | None
    deadline: datetime | None
    deadline_time_known: bool
    cancelled: bool
    link_visible_at: datetime | None   # 사건에 이어 준 번호가 공개된 때
    link_basis: str
    facts: dict[str, Fact]         # 항목 → 값, 근거 문장, 위치

@dataclass(frozen=True)
class Case:
    event_id: int
    kind: str                      # event_kind 값
    scope: str | None              # 직접, 참고, None(체성분 포함 여부 모름)
    org_name: str | None
    docs: tuple[StageDoc, ...]

def judge(case: Case, as_of: datetime) -> Judgment | None: ...
```

- 발주계획의 `deadline`은 발주 예정 월의 말일이고, 사전규격은 의견 마감, 입찰공고는 입찰 마감이다.
- `Fact`는 `value`, `quote`, `location`을 갖는다.
- `Judgment`의 필드는 `judgment` 테이블 열과 같고, 화면에 쓸 단계의 `link_status`를 함께 돌려준다.
- 기준일까지 공개된 문서가 없으면 `None`이다.

### HTTP API (T5가 만들고 T4가 부름)

| 주소 | 돌려주는 것 |
|---|---|
| `GET /api/signals?mode=재생&as_of=2026-11-10` | `mode`, `as_of`, `counts`, `items` |
| `GET /api/signals/{event_id}?mode=&as_of=` | 시그널 하나의 전체 내용 |
| `GET /api/judgment-dates` | `items[] {mode, as_of}`. 판정이 저장된 모드와 기준일 |
| `GET /api/collection-runs?limit=20` | `items[] {id, source, from_saved, status, new_count, changed_count, duplicate_count, failed_count, error, started_at, finished_at}` |
| `POST /api/collection-runs` | 수집 버튼(ADR-0033). 본문은 `{mode, as_of}`. 재생이면 기준일까지의 저장본을 넣고 그 기준일로 다시 판정한다. 202와 `{run_ids[]}`를 주고, 이미 실행 중이면 409를 준다. 현재 모드의 실제 수집은 T6에서 연결하고 그 전에는 501을 준다 |

**목록의 한 줄:** `event_id`, `result`, `category`, `direction`, `title`, `org_name`, `region`, `stage`, `published_at`, `deadline {label, at, time_known, urgent}`, `budget`, `summary`, `missing[]`, `top_evidence {text, source}`, `evidence_count`, `source_name`, `source_url`

`evidence_count`는 원문에서 확인한 `＋`와 `－`만 센다. `？`는 넣지 않는다.

**상세:** 목록의 값에 아래를 더한다.

- `reason`, `next_actions[]`, `organizations {buyer, demand, facility}`
- `stages[] {kind, number, occurred_at, time_known, link_status, link_basis, url}`
- `evidence[] {no, sign, item, content, quote, location, impact, source, fields[]}`
  - `source`: `title`, `org`, `published_at`, `number`, `url`
  - `fields[]`: `label`, `value`, `highlighted`. 근거 상세의 표에 쓴다
- `products[] {id, name, category, image_url, url, matched, unknown}`
- `similar_cases[] {event_id, org, date, amount, outcome, kind, common, difference, url}`
- `purchase_history[] {title, date, amount, url}`

값이 없으면 `null`이나 빈 목록을 준다. 판정이 저장되지 않은 기준일이면 404와 `이 기준일의 판정이 없습니다`를 준다.

## 작업별 내용과 완료 조건

### T1. DB와 실행 환경

- **만들 파일:** `docker-compose.yml`, `api/pyproject.toml`, `api/Dockerfile`, `api/app/{main,cli}.py`, `api/app/core/{config,db}.py`, `api/app/models/tables.py`, `api/migrations/001_init.sql`, `api/tests/{conftest,test_schema}.py`
- 표는 `db-design.md`의 SQL을 그대로 쓴다. 인바디 제품은 `data/reference/inbody_products_kr.json`에서 넣는다.
- 지금은 `postgres`, `api`만 띄운다. `web`은 T4, `qdrant`와 `neo4j`는 T10에서 더한다.
- `scripts/g2b_merge.py`를 `api`에서 불러올 수 있게 실행 경로를 맞춘다.

완료 조건
- [ ] `docker compose up -d --build` 뒤 `GET /health`가 200과 `{"status":"ok","db":"ok"}`를 준다
- [ ] 초기화를 두 번 실행해도 오류가 없고 제품 수가 같다
- [ ] `test_schema`: 7개 테이블이 있고, 구매 이력에 판정을 넣거나 `summary`를 비우면 저장되지 않는다

### T2. 저장한 나라장터 원본 넣기

- **만들 파일:** `api/app/services/ingest.py`, `api/app/repositories/{documents,events,runs}.py`, `api/tests/test_ingest.py`
- 묶기는 `scripts/g2b_merge.py`를 쓴다. 첨부 규격의 값은 `g2b-attachments.json`, `g2b-attachments-ai.json`에서 가져온다.
- 필요 없는 데이터는 넣지 않는다(ADR-0031, ADR-0034). 첨부 글과 근거 문장의 NUL 문자는 PostgreSQL에 넣을 수 없어 지운다.
- 이미 뽑아 둔 548개 값은 `ai_result`에 넣고 `model`은 `기존 추출`로 적는다.
- 첨부마다 읽기 상태와 체성분 장비 근거를 `document.attachments`에 남긴다.
- `stage`에는 연결한 번호와 함께, 그 번호가 처음 공개된 때를 알 수 있게 `link_basis`를 남긴다.

완료 조건
- [ ] 같은 명령을 두 번 실행하면 두 번째 실행의 `new_count`가 0이고 세 테이블의 행 수가 그대로다
- [ ] 국립암센터 구매가 사건 1개, 단계 4개(발주계획, 사전규격, 입찰공고 2개)로 저장된다
- [ ] 평창 구매의 발주계획, 사전규격, 입찰공고 2개가 한 사건에 있다
- [ ] 저장된 문서에 전화번호와 이메일 형식이 없다
- [ ] `제외` 구매와 조건·서약서의 글이 DB에 없고, `직접` 구매의 나머지 첨부 글은 `body`에 있다. `참고` 구매는 `body`가 비어 있고 첨부 확인 결과와 근거가 남아 있다
- [ ] 나라장터 구매 사건은 315건, 문서는 716건이다
- [ ] 내용이 바뀐 자료를 넣으면 새 버전이 추가되고 이전 버전은 남는다

### T2a. 참고 공고의 첨부 읽기

- **고칠 파일:** `scripts/g2b_attach.py`, `scripts/g2b_merge.py`, 관련 테스트와 `data/processed/`의 나라장터 결과
- T1과 파일이 겹치지 않아 T1 병합을 기다리지 않고 시작한다. T2는 이 결과를 쓴다.

완료 조건
- [ ] 첨부가 있는 `참고` 177건마다 있음, 없음, 확인 불가 중 하나와 근거가 남는다
- [ ] 유성구 2건, 공주의료원, 국민체력100은 `직접`이 되고 평창과 한라대는 `참고`로 남는다
- [ ] 다시 실행해도 결과가 같다

### T3. 판정 규칙

- **만들 파일:** `api/app/services/{judge,judgment_text}.py`, `api/tests/{test_judge,test_judgment_samples}.py`
- 순서는 `judgment-rules.md`의 순서표를 따른다. 설명, 이유, 근거의 영향, 다음 조치는 정해진 문장 틀에 확인한 값을 채워 만든다.

완료 조건
- [ ] 국립암센터, 2026-11-10: `우선 대응`. 발주계획은 `후보`, 입찰공고는 보이지 않음
- [ ] 국립암센터, 2026-11-27: `우선 대응`. 재공고 마감 12-02 10:00
- [ ] 국립암센터, 2026-12-19: 구매 이력, 판정 비움
- [ ] 강원테크노파크 혈압계와 철원군 장비, 2026-11-10: `참고`
- [ ] 평창, 2026-11-10: `참고`. 규격서에 체성분 장비가 없다
- [ ] 선행 단계 기한 뒤 5개월째 날은 `추가 확인`, 그다음 날은 `진행 확인 안 됨`. `참고`도 5개월째 날까지만 `참고`로 둔다(ADR-0035)
- [ ] 원본의 취소공고 4건은 `진행 확인 안 됨`이고 판정이 비어 있다
- [ ] 예산·수량이 없는 원문은 값을 만들지 않고 `missing`에 넣는다
- [ ] 사례표 208건과 비교해 같은 건수와 다른 건의 목록을 보고한다. 다르다고 사례표를 고치지 않는다
- [ ] 같은 입력을 두 번 넣으면 결과가 같다

### T4. 화면

- **만들 파일:** `web/` 전체, `docker-compose.yml`에 `web` 추가
- 목록 위에 수집 버튼을 둔다. 누르면 막아 두고 2초마다 실행 상태를 확인한 뒤, 끝나면 건수를 보여 주고 목록을 다시 불러온다.
- 해석 영역의 ＋/－/？ 칸은 근거가 있는 것만 표시한다.
- 목록 순서는 서버가 준 순서를 그대로 쓰고, `deadline.urgent`가 참이면 "마감 임박"을 표시한다.
- 주소: `/`, `/signals/:id`, `/signals/:id/evidence/:no`, `/runs`
- 시안과 같게 만들되 시안에 빠졌던 것을 함께 넣는다: 모든 시그널의 구매 단계, ＋/－/？ 근거, 발주·수요기관과 사용 시설 구분, 참가 조건 확인 필요, 같은 기관의 구매 이력, 현재와 재생 전환, 수요 감소, 수집 결과
- 글꼴은 저장소 파일로, 제품 사진은 `web/public/products/`에서 불러온다. 사진은 git에 올리지 않는다(ADR-0036).

완료 조건
- [ ] `npm run build`와 `npm test`가 통과한다
- [ ] 테스트가 목록 필터, 상세 순서(설명 → 해석 → 근거), `후보` 표시, 서버 오류, 빈 목록을 확인한다
- [ ] 서버가 꺼져 있으면 예시 자료 대신 오류 안내가 나온다
- [ ] 1440px와 390px에서 가로로 넘치지 않는다

### T5. 판정 저장과 조회 API

- **만들 파일:** `api/app/services/{judging,signals,products}.py`, `api/app/repositories/judgments.py`, `api/app/routers/{signals,runs}.py`, `api/app/schemas/signals.py`, `api/tests/test_api.py`

완료 조건
- [ ] 2026-11-10 재생 목록에 국립암센터가 `우선 대응`으로 나오고, 응답 전체에 `R26BK01834287`과 `R26BK01859128`이 없다
- [ ] `우선 대응`은 마감 7일 이내(빠른 순)가 맨 위이고, 나머지는 발주계획 → 사전규격 → 입찰공고 순이다. 기준 시각에서 정확히 7일 남은 건은 임박이고, 1초라도 더 남으면 아니다. 발주 예정 월만 있는 건은 임박이 아니다
- [ ] 같은 판정을 다시 실행해도 행이 늘지 않는다
- [ ] 체성분 장비 구매에 관련 제품이 나오고, 원문 규격과 제품 사양을 비교해 확인한 항목과 확인하지 못한 항목을 나눠 보여 준다(FR-106). 원문에 규격이 없으면 특정 모델이 맞는다고 쓰지 않는다
- [ ] 2026-11-08까지만 넣은 DB에서 수집 버튼을 누르면 국립암센터가 목록에 나타나고, 다시 누르면 신규가 0건이다
- [ ] 현재 판정과 재생 판정의 목록과 건수가 섞이지 않는다
- [ ] 브라우저에서 목록 → 상세 → 근거 → 원문 링크까지 이동한다

**★ 중간 점검 1.** 코디네이터가 화면의 사실을 원문과 대조하고 사용자가 직접 본다.

### T6. 나라장터 실제 수집

- **만들 파일:** `api/app/clients/g2b.py`, `api/app/services/collect.py`, `api/app/services/schedule.py`, `api/tests/test_collect.py`
- 조회 조건은 `data/local/g2b-collect/historical.py`와 원본의 `조회조건`을 따른다. 받은 응답은 개인정보를 가린 뒤 저장본과 같은 형식으로 남기고, T2의 함수로 넣는다.
- 매일 오전 6시에 실행하고 마지막 성공 시점부터 가져온다.
- 4단계에서 수집 명령, 수집 버튼, `runs.py`, `api/pyproject.toml`, `docker-compose.yml`은 T6만 고친다.
- API 컨테이너는 `data/`를 읽기만 하므로, 수집한 원본을 쓸 폴더를 따로 연결한다.

완료 조건
- [ ] 실제로 한 번 수집한 뒤 바로 다시 실행하면 두 번째의 신규가 0건이다
- [ ] 출처 하나가 실패해도 나머지는 저장되고 `일부 실패`로 남는다
- [ ] 수집 뒤 화면의 수집 결과와 시그널이 바뀐다
- [ ] 저장한 파일과 로그에 인증키가 없다
- [ ] 정정·취소 공고가 들어오면 그 사건의 현재 판정이 다시 계산된다

### T7. 웹 자료 수집

- **만들 파일:** `api/app/clients/{perplexity,local_gov}.py`, `api/app/services/discover.py`, `data/reference/search-queries.json`, `api/tests/test_discover.py`
- 원문 확인은 `scripts/web_fetch.py`의 robots 확인, 본문 추출, 개인정보 가리기를 쓴다.
- 함수까지만 만든다. 수집 명령과 버튼에는 T9에서 연결한다.
- 개발 중 검색은 모두 합쳐 200회까지만 한다.

완료 조건
- [ ] 춘천시 보도자료와 복지부 자료를 검색어로 찾아 `원문 확인`으로 저장한다. 찾지 못하면 URL을 손으로 넣지 말고 보고한다
- [ ] robots가 막은 사이트는 본문 없이 `수집 금지`로 남는다
- [ ] 발표일을 확인하지 못한 자료는 `원문 확인 대기`이고 사건이 만들어지지 않는다
- [ ] 검색 횟수와 예상 비용이 실행 기록에 남고, 정한 한도에 이르면 검색을 멈춘다

### T8. AI 내용 추출

- **만들 파일:** `ai/pyproject.toml`, `ai/inbody_ai/{extract,client}.py`, `ai/tests/test_extract.py`
- **약속:** `extract(title: str, body: str) -> ExtractResult`. 결과는 `db-design.md`의 `뽑은 내용` 형식에 `위치`를 더한다. 모델은 `gpt-6.1-terra`다.

완료 조건
- [ ] 원문에 없는 근거 문장이 든 응답을 넣으면 그 항목이 버려진다
- [ ] 같은 입력을 다시 넣으면 API를 부르지 않는다
- [ ] 국립암센터 사전규격 첨부에서 수량 `1 SET`을 뽑는다. 기존 추출은 이 값을 놓쳤다
- [ ] 정한 비용 한도에 이르면 호출을 멈추고 이유를 남긴다
- [ ] 실제 문서 5건의 결과, 토큰 수, 비용을 보고한다. **5건 뒤 멈추고 비용 한도를 승인받는다**

### T9. 웹 시그널과 나라장터 추출 연결

- **만들 파일:** `api/app/services/projects.py`, `api/tests/test_projects.py`. T3, T5, T6의 파일을 필요한 만큼 고친다.
- 웹 원문은 AI로 뽑아 `사업`이나 `정책` 사건으로 만든다. 의회 회의록은 한 문서에 안건이 여러 개라 이번에는 보내지 않는다.
- 같은 소식은 ADR-0040의 네 조건이 모두 맞을 때만 묶고, 값은 대표 자료에서만 가져온다.
- 전국 정책은 ADR-0039, 소식의 12개월 기한은 ADR-0038을 따른다.
- `수집 실행`과 `collect` 명령은 나라장터와 웹을 함께 수집한다. `재생`은 키가 있어도 저장본만 쓴다.
- 내용 추출 비용은 모두 합쳐 3달러를 넘으면 멈춘다.
- T6이 새로 수집한 나라장터 문서도 T8의 `extract`로 내용을 뽑는다(ADR-0026). 본문을 저장하는 `직접` 구매만 대상이다(ADR-0034). 이미 뽑아 둔 `기존 추출` 값은 그대로 쓰고 다시 뽑지 않는다.

완료 조건
- [ ] 춘천시, 2026-11-10: `추가 확인`. `체성분` 문장이 ＋ 근거이고 장비 구매는 확인 필요
- [ ] 노쇠예방관리사업 확대: `추가 확인`이며 구매 건수에 들어가지 않는다
- [ ] 춘천시 사업과 정책 발표가 서로 다른 시그널이다
- [ ] 춘천시 선정 소식 중 조건이 맞는 것만 한 시그널로 묶이고, 연도가 없는 KBS 기사는 후보로 남는다
- [ ] 발표 뒤 12개월이 지난 소식, 표창 기사, 병원 홍보 페이지가 `추가 확인`에 나오지 않는다
- [ ] `재생`에서 수집 버튼을 눌러도 외부 검색과 AI를 부르지 않는다
- [ ] 키를 빼고 실행해도 저장한 AI 결과로 같은 화면이 나온다
- [ ] BMI나 악력만 있는 자료, DXA만 있는 자료가 `우선 대응`이 되지 않는다
- [ ] 수요 가능성 표본을 사용자가 검토하고, 맞은 비율과 틀린 유형을 `docs/report/`에 남긴다
- [ ] 새로 수집한 `직접` 공고에서 뽑은 값과 근거 문장이 `ai_result`에 저장되고, 그 시그널의 판정과 화면 근거에 쓰인다
- [ ] 나라장터 API 값과 AI가 뽑은 값이 다르면 API 값을 쓴다
- [ ] `기존 추출`이 있는 문서와 `참고`·`제외` 구매는 AI를 부르지 않는다
- [ ] AI 호출이 실패하면 자료는 남고 "AI 분석 실패"로 표시된다

**★ 중간 점검 2.** 춘천시의 사실 추출에 AI를 쓰므로 여기까지 오려면 `OPENAI_API_KEY`가 필요하다. 인터넷을 끊고 저장본으로 우선 대응과 추가 확인 시연을 처음부터 끝까지 해 본다.

### T10. 과거 사례 색인, 검색, 비교

검색 성능을 확인하기 전에 비교 기능과 화면을 만들면 검색을 바꿀 때 다시 고쳐야 한다. 그래서 색인, 검색, 평가(T11), 비교 순서로 나눈다(2026-12-20 사용자 결정).

- **만들 파일:** `ai/inbody_ai/{cases,compare}.py`, `api/app/services/similar.py`, 테스트, `docker-compose.yml`에 `qdrant`와 `neo4j` 추가
- 과거 사례로 나라장터 구매와 `agreement-cases.json`, `usage-evidence.json`을 쓴다.
- 로컬 JSON 저장소를 두 프로세스가 열지 않도록 색인도 `api` 프로세스에서 실행한다.
- T10과 T11에는 우선 AI 비용 제한을 두지 않는다. 쓴 비용은 기록한다(2026-12-20 사용자 결정).

#### T10-1. 색인

- 웹 사례를 `기존 자료`로 DB에 넣는다.
- 모든 자료를 색인하지 않는다. 시연할 정책·사업 소식에 맞춘 사례 18건(`data/processed/similar-cases.json`)을 색인한다(ADR-0043). 자세한 순서는 `past-case-change.md`에 있다.
- **5건을 먼저 색인하고 멈춰 개체, 관계, 비용을 사용자에게 보여 준다.** 자료를 바꾸면 다시 색인해야 하고 그때마다 비용이 든다. 사용자는 이 목록에서 T11의 정답도 고른다.

완료 조건
- [ ] 색인한 사건이 사용자가 확인한 목록과 같고, 다시 실행해도 건수가 같다
- [ ] 사례 글에 판정, 구매 결과, 금액, 날짜, 개인정보가 없다

#### T10-2. 검색

- **약속:** `search(query: str, limit: int) -> list[int]`는 사건 번호만 준다.

완료 조건
- [ ] 기준일 뒤의 사례, 같은 사건, DB에 없는 번호는 결과에서 빠진다

#### T10-3. 비교와 화면 (T11 뒤)

- T11에서 정한 검색을 쓴다.
- **약속:** `compare(target, cases) -> list[Comparison]`은 공통점과 차이점을 준다.

완료 조건
- [ ] 건네지 않은 사건 번호가 든 문장은 버려진다
- [ ] 12개월이 지나지 않은 사례는 `관찰 중`, 계약을 못 찾은 사례는 `확인 안 됨`이고 － 근거가 되지 않는다
- [ ] 사례를 붙이기 전과 후의 판정이 같다
- [ ] 직접 사례와 참고 사례의 건수가 따로 나온다

### T11. 검색 성능 평가

- T10-2 뒤, T10-3 앞에 한다.
- 정답 사례는 사용자가 고른다. AI가 고르지 않는다.

완료 조건
- [ ] 같은 질문으로 LightRAG와 조건 검색의 상위 5건을 비교해 정답 수, 응답 시간, 비용을 `docs/report/`에 남긴다
- [ ] 두 검색 중 무엇을 쓸지 수치를 보고하고 사용자가 정한다

### T12. 배포와 시연 점검

완료 조건
- [ ] `README.md`만 보고 새 폴더에서 실행할 수 있다
- [ ] EC2에서 웹 포트만 열려 있다
- [ ] 로컬에서 만든 DB와 LightRAG 색인을 옮겨, 서버에서 다시 색인하지 않고 실행된다
- [ ] 도메인으로 접속된다
- [ ] 제품 사진을 서버에 따로 복사해 화면에 나온다(ADR-0036)
- [ ] 약 2일 운영한 뒤 서버, 디스크, 고정 IP를 지우는 순서가 안내서에 있다(ADR-0028)
- [ ] 7분 시연 순서를 실제로 해 보고 걸린 시간을 적는다

## 오케스트레이션 방법

1. **지시서:** 작업마다 코디네이터가 이 계획의 해당 부분, 공통 조건, 약속, 읽을 문서를 묶어 지시서를 쓴다.
2. **작업 공간:** 작업마다 `dev`에서 브랜치와 worktree를 하나씩 만든다. 동시에 최대 3명이다.

   | 작업 | 브랜치 |
   |---|---|
   | T1 | `feat/data/db-foundation` |
   | T2 | `feat/data/saved-ingest` |
   | T3 | `feat/signal/judgment-rules` |
   | T4 | `feat/web/signal-screens` |

   뒤 작업의 이름은 시작할 때 같은 규칙으로 정한다.
3. **주의:** 새 worktree에는 `.env`와 `data/local/`이 없다. 필요한 작업은 `C:/inbody-signal`의 파일을 읽기만 하도록 지시서에 적는다. 동시에 띄우는 Docker는 프로젝트 이름과 포트를 다르게 준다.
4. **겹치는 파일:** `api/app/cli.py`, `api/app/main.py`, `docker-compose.yml`은 T1이 자리를 만들고, 뒤 작업은 자기 줄만 더한다.
5. **검토:** 코디네이터가 변경 내용과 검증 결과를 대조하고, 시그널 자료는 표본을 골라 원문과 비교한다. 고칠 것이 있으면 같은 워커에게 돌려보낸다.
6. **사용자 검토:** 코디네이터 검토가 끝나면 커밋하지 않고 멈춘다. 바뀐 파일, 작업 공간 위치, 검증 결과, 남은 문제를 사용자에게 보고한다.
7. **커밋과 병합:** 사용자가 코드를 검토하고 지시하면 커밋, push, PR, `dev` 병합 중 지시한 것만 한다. 다음 단계는 앞 단계가 `dev`에 병합된 뒤 시작한다.
8. **기록:** 사용자가 결과를 고친 사례는 `docs/ai-review-log.md`에 남긴다. 발표에 필요하다.

## 정해야 할 것

| 번호 | 내용 | 추천 | 막히는 작업 |
|---|---|---|---|
| 1 | 워커 effort | **결정(2026-12-19): `medium`** | T1 |
| 2 | 체성분이 들어갈 수 있는 묶음 장비인데 포함 여부를 모를 때의 판정. 평창 건이 해당한다 | **결정(2026-12-19): `참고` 177건의 첨부도 읽음(T2a).** 규격서에 있으면 `직접`, 없으면 `참고`, 읽지 못하면 `추가 확인`(ADR-0029). 평창 규격서에는 체성분 장비가 없어 `참고` | T2, T3 |
| 3 | 후속 공고가 없는 선행 단계를 `추가 확인`에 두는 기간 | **결정(2026-12-19): 5개월**(ADR-0029) | T3 |
| 4 | 마감 임박 표시 | **결정(2026-12-19): 7일 이내면 표시하고 `우선 대응` 맨 위로 올림**(ADR-0030) | T4, T5 |
| 5 | 커밋, push, PR, 병합 | **결정(2026-12-19): 사용자가 코드를 검토하고 지시할 때만 함** | 모든 단계 |
| 6 | `OPENAI_API_KEY`와 비용 한도 | 키는 2026-12-19 `.env`에 추가함. **결정(2026-12-20): 내용 추출은 합계 3달러에서 멈춤.** T10과 T11은 우선 제한 없음 | T8, T9 |
| 7 | 제출일 | **결정(2026-12-20): 2026-12-21 08:00까지** | 전체 일정 |

## 이번에 만들지 않는 것

로그인, 권한, 배포 자동화, 담당자 메모, 사업과 구매의 연결, 지방의회 회의록 수집, 대시보드. PPT는 중간 점검 2 뒤에 따로 계획한다.

지방의회 회의록은 `CLIK_API_KEY`를 신청해 심사 중이다(2026-12-19). 시연용 자료를 더 모으지 않기로 해 승인돼도 이번에는 수집하지 않는다([ADR-0041](../adr/0041-stop-collecting-more-data.md)).
