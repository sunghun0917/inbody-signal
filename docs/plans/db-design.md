# DB 설계안

- 상태: 승인(7개 테이블 구조, ADR-0026) · 제안(세부 열과 규칙)
- 날짜: 2026-12-19
- 관련: [ADR-0026](../adr/0026-seven-tables-daily-collection.md), [ADR-0020](../adr/0020-purchase-event-links.md), [ADR-0025](../adr/0025-explicit-links-only.md), [ADR-0022](../adr/0022-tech-stack.md), [ADR-0024](../adr/0024-council-minutes.md), [판정 순서](judgment-rules.md)

테이블 7개로 된 구조, AI와 규칙의 역할, JSON으로 넣을 내용은 사용자가 정했다. 세부 열과 규칙은 코디네이터의 제안이다.

## 한눈에 보기

```text
하루 한 번 자동 수집   → collection_run   언제, 어디서, 몇 건을 가져왔나
        ↓
문서 저장              → document         어떤 문서인가
        ↓
AI가 내용 뽑기         → ai_result        기관, 금액, 일정, 근거 문장(JSON)
        ↓
같은 건끼리 묶기       → event            어느 기관의 무슨 구매나 사업인가
                         stage            각 문서가 발주계획인지 공고인지 계약인지
        ↓
과거 사례 비교(AI)     → ai_result        공통점과 차이점
        ↓
규칙으로 판정          → judgment         판정, 근거, 추천 제품, 비슷한 사례
                            ↑
                         product          인바디 제품과 사양
```

- AI는 내용을 뽑고 과거 사례를 비교한다. 묶기, 판정, 제품 선택은 규칙이 한다.
- 같은 건은 공식 번호나 원문에 적힌 내용으로만 묶는다. 기관, 시기, 장소가 같다는 이유로는 묶지 않고 `stage.link_status`를 `후보`로 둔다.
- 담당자 의견과 사업-구매 연결은 나중에 필요할 때 추가한다.

## 데이터를 모으는 순서

2026-12-19에 저장해 둔 자료 기준이다.

| 순서 | 하는 일 | 지금 있는 데이터 |
|---|---|---|
| 1. 공공데이터포털(나라장터) | 발주계획, 사전규격, 입찰공고, 낙찰, 계약을 가져옴 | 원본 자료 977건 |
| 2. 공식 번호로 연결 | 번호가 이어지는 자료만 한 구매로 묶음 | 구매 473건(직접 100, 참고 215, 제외 158). 2단계 이상 이어진 것은 180건 |
| 3. 첨부파일 | 체성분 장비가 있는지 확인하고, `직접` 구매에서는 수량, 측정 방식, 주파수, 예산, 납품기한 등을 근거 문장과 함께 뽑음 | 548개 값 |
| 4. 웹 자료 | 나라장터에 없는 소식을 찾음 | 구매·설치·협약 등의 사례 66건, 지자체 소식 45건 |

- **첨부에서 값을 뽑은 것은 `직접` 구매뿐이다.** 첨부가 있는 `참고` 177건은 체성분 장비가 있는지만 확인했다(있음 8, 없음 149, 확인 불가 20). 새로 `직접`이 된 8건의 값은 AI 추출 기능을 만들 때 함께 뽑는다. [제안]
- **웹 자료로 공고의 빈칸을 채우지 않는다.** 같은 기관의 비슷한 시기 소식이라도 같은 구매라는 보장이 없다. 원문에 공고번호 같은 연결이 적혀 있을 때만 묶는다(ADR-0025).
- "건강센터 개소" 같은 새 소식은 별도의 `수요 가능성` 시그널이 되고, 판정은 최대 `추가 확인`이다.
- 지난 구매·설치 소식은 비슷한 사례를 찾을 때 근거로 쓴다.
- 같은 기관의 공고와 개소 기사가 모두 있으면 시그널 2개로 보인다. 둘을 잇는 기능은 나중에 추가한다(ADR-0026).

## 저장하지 않는 데이터

필요 없는 원문 데이터는 DB에 넣지 않는다([ADR-0031](../adr/0031-store-only-needed-data.md)). 무엇을 빼는지는 제안이다.

- `제외` 구매와 그 자료
- API 응답 가운데 판정과 화면에 쓰지 않는 항목
- 계약 일반·특수조건, 서약서, 각서, 신청서의 글과 같은 공고 안의 중복 파일
- 나라장터 구매와 겹치는 웹 사례 34건

`직접` 구매의 나머지 첨부 글은 LightRAG 색인에 쓰므로 저장한다. `참고` 구매는 첨부 글을 저장하지 않고, 파일 정보와 체성분 장비 확인 결과, 근거 문장만 남긴다([ADR-0034](../adr/0034-reference-attachment-values-only.md)).

## ERD

```mermaid
erDiagram
    collection_run ||--o{ document : "수집한 문서"
    document |o--o{ ai_result : "내용 추출"
    event |o--o{ ai_result : "사례 비교"
    event ||--o{ stage : "단계"
    document ||--o{ stage : "단계의 원문"
    event ||--o{ judgment : "판정"
    product }o..o{ judgment : "추천 제품(JSON)"

    collection_run["collection_run (수집 실행)"] {
        bigint id PK "실행 번호"
        collection_source source "가져온 곳"
        boolean from_saved "저장본 사용"
        jsonb query "검색 조건"
        run_status status "상태"
        int new_count "새 문서 수"
        int changed_count "바뀐 문서 수"
        int duplicate_count "중복 문서 수"
        int failed_count "실패 수"
        text error "오류"
        timestamptz started_at "시작"
        timestamptz finished_at "종료"
    }
    document["document (수집 문서)"] {
        bigint id PK "문서 번호"
        bigint run_id FK "수집 실행"
        document_type source_type "글 종류"
        text key "고유 이름"
        text content_hash "내용 해시"
        text title "제목"
        text url "원문 링크"
        document_status status "확인 상태"
        text body "본문"
        jsonb attachments "첨부 목록"
        jsonb raw "API 값 중 필요한 것"
        timestamptz published_at "발표 시각"
        boolean time_known "시각 확인"
        timestamptz visible_at "판정 사용 시작"
        timestamptz collected_at "수집 시각"
    }
    ai_result["ai_result (AI 요청과 결과)"] {
        bigint id PK "결과 번호"
        ai_task task "작업"
        bigint document_id FK "문서"
        bigint event_id FK "사건"
        text input_hash "입력 해시"
        text model "모델"
        text prompt_version "지시문 버전"
        jsonb request "요청"
        jsonb result "결과"
        ai_status status "상태"
        text error "오류"
        int input_tokens "입력 토큰"
        int output_tokens "출력 토큰"
        numeric cost_usd "비용"
        timestamptz created_at "요청 시각"
    }
    event["event (사건)"] {
        bigint id PK "사건 번호"
        event_kind kind "종류"
        event_scope scope "범위"
        text title "제목"
        text org_name "수요기관"
        text org_type "기관 유형"
        text org_code "기관 코드"
        text region "지역"
        text buyer_org_name "발주기관"
        text facility "설치 장소"
        timestamptz created_at "저장 시각"
    }
    stage["stage (단계)"] {
        bigint id PK "단계 번호"
        bigint event_id FK "사건"
        bigint document_id FK "문서"
        stage_kind kind "단계"
        timestamptz occurred_at "일어난 때"
        boolean time_known "시각 확인"
        link_status link_status "연결 상태"
        text link_basis "연결 근거"
    }
    judgment["judgment (판정)"] {
        bigint id PK "판정 번호"
        bigint event_id FK "사건"
        judgment_mode mode "현재·재생"
        timestamptz as_of "기준일"
        text rule_version "규칙 버전"
        judgment_category category "구분"
        judgment_result result "판정"
        demand_direction direction "수요 방향"
        text summary "시그널 설명"
        text reason "판정 이유"
        jsonb evidence "판정 근거"
        jsonb products "추천 제품"
        jsonb similar_cases "비슷한 과거 사례"
        jsonb next_actions "다음 할 일 목록"
        timestamptz created_at "저장 시각"
    }
    product["product (인바디 제품)"] {
        int id PK "제품 번호"
        text name "제품명"
        text category "제품군"
        text summary "설명"
        jsonb spec "사양"
        text url "제품 링크"
        text image_url "제품 사진 주소"
    }
```

| 관계 | 뜻 |
|---|---|
| `collection_run` 1 : N `document` | 한 번 실행하면 문서 여러 개를 가져온다 |
| `document` 1 : N `ai_result` | 지시문이나 모델을 바꾸면 같은 문서를 다시 보낼 수 있다 |
| `event` 1 : N `ai_result` | 사건을 과거 사례와 비교한 결과다 |
| `event` 1 : N `stage` N : 1 `document` | 사건 하나에 문서가 여러 개 붙고, 문서 하나가 여러 사건을 다룰 수도 있다 |
| `event` 1 : N `judgment` | 기준일이나 규칙이 바뀌면 다시 판정한다 |
| `product` 와 `judgment` (점선) | `judgment.products` JSON에 제품 번호를 넣는다. 외래 키가 아니라서 DB가 번호를 확인해 주지 않는다 |

## 테이블

`PK`는 기본 키, `FK`는 다른 테이블을 가리키는 키다.

### 1. `collection_run`: 수집 실행

하루 한 번 수집이 돌 때 출처별로 한 행을 남긴다.

| 열 | 자료형 | 키 | 필수 | 설명 |
|---|---|---|---|---|
| `id` | bigint | PK | 예 | 실행 번호 |
| `source` | collection_source |  | 예 | 가져온 곳: `나라장터`, `지방정부 공공문서`, `지방의회 회의록`, `정책브리핑`, `복지부 RSS`, `Perplexity 검색`, `인바디 홈페이지`, `기존 자료` |
| `from_saved` | boolean |  | 예 | 저장한 원본을 읽었으면 참, API를 실제로 호출했으면 거짓 |
| `query` | jsonb |  |  | 검색어와 조회 기간 |
| `status` | run_status |  | 예 | 실행 상태: `실행 중`, `성공`, `일부 실패`, `실패` |
| `new_count` | int |  | 예 | 새로 저장한 문서 수 |
| `changed_count` | int |  | 예 | 내용이 바뀌어 추가한 문서 수 |
| `duplicate_count` | int |  | 예 | 이미 있어 저장하지 않은 문서 수 |
| `failed_count` | int |  | 예 | 가져오거나 저장하지 못한 수 |
| `error` | text |  |  | 오류 내용 |
| `started_at` | timestamptz |  | 예 | 시작 시각 |
| `finished_at` | timestamptz |  |  | 끝난 시각 |

### 2. `document`: 수집 문서

공고, 계약, 기사, 회의록을 하나에 한 행씩 저장한다. 첨부파일의 글은 그 공고의 `body`에 함께 넣는다. 빼는 글은 [저장하지 않는 데이터](#저장하지-않는-데이터)에 있다.

| 열 | 자료형 | 키 | 필수 | 설명 |
|---|---|---|---|---|
| `id` | bigint | PK | 예 | 문서 번호 |
| `run_id` | bigint | FK | 예 | 이 문서를 가져온 실행 → `collection_run.id` |
| `source_type` | document_type |  | 예 | 글의 종류. 가져온 곳은 `collection_run.source`에 있음: `조달 자료`, `의회 회의록`, `지자체·공공기관`, `정책 자료`, `언론`, `인바디 홈페이지`, `그 밖` |
| `key` | text |  | 예 | 같은 문서인지 알아보는 값 |
| `content_hash` | text |  | 예 | 내용이 바뀌었는지 알아보는 값 |
| `title` | text |  |  | 제목 |
| `url` | text |  |  | 원문 링크 |
| `status` | document_status |  | 예 | 원문을 확인했는지: `원문 확인`, `원문 확인 대기`, `수집 금지`, `읽기 실패` |
| `body` | text |  |  | 본문과 첨부파일의 글. 쓰지 않는 글은 넣지 않음 |
| `attachments` | jsonb |  |  | 첨부파일마다 이름, 링크, 파일 해시, 읽기 상태, 체성분 장비 근거 문장 |
| `raw` | jsonb |  |  | API가 준 값 중 판정과 화면에 쓰는 것만. 전체 응답은 `data/raw/` 파일에 있음 |
| `published_at` | timestamptz |  |  | 발표 시각 |
| `time_known` | boolean |  | 예 | 시각까지 알면 참, 날짜만 알면 거짓 |
| `visible_at` | timestamptz |  |  | 이때부터 판정에 쓸 수 있음 |
| `collected_at` | timestamptz |  | 예 | 우리가 가져온 시각 |

### 3. `ai_result`: AI 요청과 결과

AI에 보낸 요청과 받은 결과를 저장한다. 문서에서 뽑은 내용과 근거 문장은 `result`에 JSON으로 들어간다. `내용 추출`은 문서에, `사례 비교`는 사건에 연결한다.

| 열 | 자료형 | 키 | 필수 | 설명 |
|---|---|---|---|---|
| `id` | bigint | PK | 예 | 결과 번호 |
| `task` | ai_task |  | 예 | 맡긴 일: `내용 추출`, `사례 비교` |
| `document_id` | bigint | FK |  | 내용을 뽑은 문서 → `document.id` |
| `event_id` | bigint | FK |  | 과거 사례와 비교한 사건 → `event.id` |
| `input_hash` | text |  | 예 | 보낸 내용이 같은지 알아보는 값 |
| `model` | text |  | 예 | 사용한 모델 |
| `prompt_version` | text |  | 예 | 지시문을 고치면 바꿈 |
| `request` | jsonb |  | 예 | 보낸 지시와 항목. 문서 내용은 `document`에 있어 다시 저장하지 않음 |
| `result` | jsonb |  |  | AI가 준 결과 |
| `status` | ai_status |  | 예 | 호출 결과: `성공`, `실패` |
| `error` | text |  |  | 실패한 이유 |
| `input_tokens` | int |  |  | 입력 토큰 수 |
| `output_tokens` | int |  |  | 출력 토큰 수 |
| `cost_usd` | numeric(12,6) |  |  | 비용(달러) |
| `created_at` | timestamptz |  | 예 | 요청 시각 |

### 4. `event`: 사건

같은 구매나 같은 사업을 다룬 문서를 묶는 단위다. 화면의 시그널 한 건이 사건 하나다.

| 열 | 자료형 | 키 | 필수 | 설명 |
|---|---|---|---|---|
| `id` | bigint | PK | 예 | 사건 번호 |
| `kind` | event_kind |  | 예 | 사건의 종류: `구매`, `사업`, `정책`, `협약`, `활용`. 기증은 `활용`에 넣음 |
| `scope` | event_scope |  |  | 체성분분석기면 `직접`, 혈압계 같은 다른 건강 측정 장비만 있으면 `참고`: `직접`, `참고` |
| `title` | text |  | 예 | 화면에 보일 제목 |
| `org_name` | text |  |  | 장비를 쓰거나 살 기관 |
| `org_type` | text |  |  | 보건소, 병원, 학교 등 |
| `org_code` | text |  |  | 나라장터 기관 코드 |
| `region` | text |  |  | 시·도 |
| `buyer_org_name` | text |  |  | 구매를 진행하는 기관 |
| `facility` | text |  |  | 실제로 쓰는 시설이나 부서 |
| `created_at` | timestamptz |  | 예 | 저장 시각 |

### 5. `stage`: 단계

문서가 어느 사건의 어느 단계를 알려 주는지 저장한다. 문서와 사건을 잇는 테이블이다.

| 열 | 자료형 | 키 | 필수 | 설명 |
|---|---|---|---|---|
| `id` | bigint | PK | 예 | 단계 번호 |
| `event_id` | bigint | FK | 예 | 연결한 사건 → `event.id` |
| `document_id` | bigint | FK | 예 | 단계를 확인한 문서 → `document.id` |
| `kind` | stage_kind |  | 예 | 단계. 구매 단계가 아닌 기사나 정책은 `소식`: `소식`, `협약`, `예산`, `발주계획`, `사전규격`, `입찰공고`, `낙찰`, `계약`, `설치` |
| `occurred_at` | timestamptz |  |  | 공고일, 개찰일, 계약일 등 |
| `time_known` | boolean |  | 예 | 시각까지 알면 참, 날짜만 알면 거짓 |
| `link_status` | link_status |  | 예 | 같은 건이 확실한지: `확정`, `후보` |
| `link_basis` | text |  | 예 | 이 사건에 묶거나 후보로 둔 이유 |

### 6. `judgment`: 판정

사건마다 규칙이 내린 판정을 저장한다. 근거, 추천 제품, 비슷한 과거 사례는 JSON으로 함께 넣는다.

| 열 | 자료형 | 키 | 필수 | 설명 |
|---|---|---|---|---|
| `id` | bigint | PK | 예 | 판정 번호 |
| `event_id` | bigint | FK | 예 | 판정한 사건 → `event.id` |
| `mode` | judgment_mode |  | 예 | 지금 판정인지, 과거 날짜로 돌아간 판정인지: `현재`, `재생` |
| `as_of` | timestamptz |  | 예 | 판정 기준 시각 |
| `rule_version` | text |  | 예 | 사용한 규칙 |
| `category` | judgment_category |  | 예 | 자료 구분: `구매 진행`, `구매 이력`, `수요 가능성`, `진행 확인 안 됨`, `걸러냄` |
| `result` | judgment_result |  |  | `구매 진행`과 `수요 가능성`에만 있음: `우선 대응`, `추가 확인`, `참고` |
| `direction` | demand_direction |  | 예 | 수요 방향: `증가`, `감소`, `모름` |
| `summary` | text |  | 예 | 어떤 시그널인지 원문에서 확인한 사실로만 쓴 설명. 기준일마다 달라질 수 있어 `event`가 아니라 여기에 둠 |
| `reason` | text |  | 예 | 판정 이유 |
| `evidence` | jsonb |  | 예 | 근거 목록. 하나마다 `부호`(＋, －, ？), `항목`, `내용`, `문서`, `근거 문장`, `위치`, `영향`(판정에 준 영향)을 넣음. `？`는 원문에 없는 내용이라 `문서`, `근거 문장`, `위치`를 비움 |
| `products` | jsonb |  | 예 | 제품 번호와 추천 이유 |
| `similar_cases` | jsonb |  | 예 | 정책·사업 소식의 과거 사례(ADR-0043). 검색 전은 `[]`, 검색 뒤는 `{"cases": [...]}`. 사례 번호, 사건 번호, 확인된 단계를 넣고 기관·금액·링크는 조회할 때 DB에서 읽음 |
| `next_actions` | jsonb |  | 예 | 담당자가 할 일을 순서대로 담은 목록 |
| `created_at` | timestamptz |  | 예 | 저장 시각 |

### 7. `product`: 인바디 제품

추천에 쓸 인바디 제품과 사양을 저장한다.

| 열 | 자료형 | 키 | 필수 | 설명 |
|---|---|---|---|---|
| `id` | int | PK | 예 | 인바디 홈페이지의 제품 번호 |
| `name` | text |  | 예 | 제품명 |
| `category` | text |  | 예 | 제품군 |
| `summary` | text |  |  | 제품 설명 |
| `spec` | jsonb |  |  | 주파수 등 규격 비교에 쓰는 값 |
| `url` | text |  |  | 제품 페이지 |
| `image_url` | text |  |  | 제품 사진 주소. 제품 자료의 `images.thumbnail_large` 값 |

## 값을 넣는 규칙

### 같은 문서인지 판단

| 글 | `key` |
|---|---|
| 나라장터 | 단계 + 번호 + 차수. 낙찰은 순번도 붙임. 공고와 계약의 URL이 같아서 URL로는 구분할 수 없음 |
| 지방의회 회의록 | 회의록 ID(`DOCID`) |
| 뉴스, 지자체 소식, 정책 | 정리한 URL |

- `key`가 없으면 새로 저장한다. `key`가 있고 `content_hash`가 다르면 바뀐 내용을 새 행으로 추가한다. 둘 다 같으면 저장하지 않는다.
- 해시에는 제목, 본문, 날짜, 금액처럼 뜻이 있는 값만 넣는다.

### 같은 건으로 묶기

| 경우 | 처리 |
|---|---|
| 나라장터 번호가 이어짐. 같은 기관의 공고 문서번호와 제목이 모두 같은 경우도 포함 | 같은 사건에 `확정`으로 붙임 |
| 번호는 없지만 원문이 같은 건이라고 직접 밝힘. 예: 공고번호를 적었거나, 이전 발표나 협약을 특정해 그 후속이라고 씀 | 같은 사건에 `확정`으로 붙이고 그 문장을 `link_basis`에 적음 |
| 사업·정책 소식에서 기관, 연도까지 들어간 공식 사업명, 소식 내용이 같고 인원·기간·금액이 어긋나지 않음(ADR-0040) | 같은 사건에 `확정`으로 붙임. 판정 값은 대표 자료 하나에서만 가져옴 |
| 기관, 시기, 장소, 품목, 금액 등이 같을 뿐 원문에 연결이 적혀 있지 않음 | 문서는 자기 사건을 따로 만들어 `확정`으로 붙임. 같은 건일 수 있는 사건에는 `후보`로 한 행 더 붙임 |

- 기관, 시기, 장소 같은 조건은 **몇 개가 맞아도 `확정`으로 올리지 않는다.** 같은 기관이 비슷한 때에 다른 장비를 따로 살 수 있기 때문이다. AI가 같은 건이라고 추측해도 마찬가지다.
- `확정`이면 `link_basis`에 이어진 번호나 원문 문장이 있어야 한다.
- 판정, 근거, 건수, 현재 단계, 걸린 기간 계산에는 `확정`만 쓴다. `후보`는 화면에 "같은 건일 수 있는 자료"로만 보여 준다.
- 원문을 확인하지 못한 문서(`원문 확인 대기`)로는 사건을 만들지 않는다.
- `event`의 기관 정보는 나중에 나온 문서로 채워질 수 있다. 과거 날짜로 판정할 때는 이 값 대신 그때 볼 수 있던 문서의 내용을 쓴다.

### AI와 판정

- AI가 준 근거 문장이 원문에 없으면 그 항목은 판정에 쓰지 않는다.
- 나라장터의 기관, 금액, 일정은 `raw`에도 정확한 값이 있다. AI 결과와 다르면 `raw`를 쓰고 판정 이유에 적는다.
- 입력, 모델, 지시문 버전이 같은 성공 결과가 있으면 다시 호출하지 않는다.
- 추천 제품은 규칙이 문서의 규격과 `product.spec`을 비교해 고른다. 확인한 규격과 확인하지 못한 규격을 나눠 적는다.
- 과거 사례는 LightRAG로 찾고 날짜, 금액, 구매 결과는 DB에서 확인한다. 기준일보다 뒤의 사례와 같은 사건은 뺀다. 비슷한 사례가 있어도 판정은 바뀌지 않는다.
- JSON에 넣는 문서, 사건, 제품 번호가 실제로 있는지는 저장하는 코드가 확인한다.
- `summary`와 근거의 `영향`은 AI가 새로 쓰지 않는다. 규칙이 뽑은 값을 정해진 문장 틀에 채워 만든다. [제안]
- `＋`와 `－` 근거에는 `문서`와 `근거 문장`이 모두 있어야 한다. 저장하는 코드가 확인한다.
- 현재 판정은 결과나 이유가 바뀌었을 때만 새 행을 추가한다.

### 날짜와 개인정보

- 날짜만 알면 그날 23:59:59로 저장하고 `time_known`을 거짓으로 둔다.
- `visible_at`은 처음 저장한 문서면 발표 시각, 나중에 바뀐 내용이면 그것을 수집한 시각이다. 과거 날짜로 판정할 때는 `visible_at`이 기준일 이전인 문서만 쓴다.
- 담당자의 이름, 이메일, 전화번호는 `body`, `raw`, `request`, `result`에 넣기 전에 가린다.

## 실제 예: 계룡시 보건소 체성분분석기 구매

발주계획부터 계약까지 확인된 과거 구매다. **실제**는 나라장터와 인바디 제품 자료에서 가져온 값이고, **예시**는 구조를 보여 주려고 만든 값이다. 수집기, AI, 규칙을 이 구조로 실행한 결과가 아니다.

### `collection_run`

| 열 | 값 | 값 구분 |
|---|---|---|
| `id` | 1 | 예시 |
| `source` | 나라장터 | 실제 |
| `from_saved` | 거짓 | 예시 |
| `query` | {"발주계획": "게시일 2026-01-01~12-17, 사업명 \"체성분\" 또는 세부품명번호 4218270501", "입찰공고": "게시일 2026-01-01~12-17, 공고명 \"체성분\"·\"인바디\"·\"체지방\" 또는 세부품명번호 4218270501", "계약과정": "입찰공고번호로 조회"} | 실제 조건을 줄여 씀 |
| `status` | 성공 | 예시 |
| `new_count` | 4 | 예시(계룡시 문서만 셈) |
| `changed_count` | 0 | 예시 |
| `duplicate_count` | 0 | 예시 |
| `failed_count` | 0 | 예시 |
| `error` | 비움 | 예시 |
| `started_at` | 2026-12-17 09:00:00 | 날짜만 실제 |
| `finished_at` | 2026-12-17 09:03:00 | 날짜만 실제 |

### `document`

| 열 | 1행 | 2행 | 3행 | 4행 | 값 구분 |
|---|---|---|---|---|---|
| `id` | 1 | 2 | 3 | 4 | 예시 |
| `run_id` | 1 | 1 | 1 | 1 | 예시 |
| `source_type` | 조달 자료 | 조달 자료 | 조달 자료 | 조달 자료 | 실제 |
| `key` | 발주계획:R26DD20722870 | 입찰공고:R26BK01454794:000 | 낙찰:R26BK01454794:000:1 | 계약:R26TA0176369600 | 실제 |
| `content_hash` | 예시-해시-1 | 예시-해시-2 | 예시-해시-3 | 예시-해시-4 | 예시 |
| `title` | 2026년 농어촌의료서비스 개선사업 체성분분석기 구입 | 2026년 농어촌의료서비스개선사업 체성분분석기 구입 | 2026년 농어촌의료서비스개선사업 체성분분석기 구입 | 2026년 농어촌의료서비스개선사업 체성분분석기 구입 | 실제 |
| `url` | [링크](https://www.g2b.go.kr/link/PRPA015_01/single/?oderPlanNo=R26DD20722870) | [링크](https://www.g2b.go.kr/link/PNPE027_01/single/?bidPbancNo=R26BK01454794&bidPbancOrd=000) | [링크](https://www.g2b.go.kr/link/PNPE027_01/single/?bidPbancNo=R26BK01454794&bidPbancOrd=000) | [링크](https://www.g2b.go.kr/link/PNPE027_01/single/?bidPbancNo=R26BK01454794&bidPbancOrd=000) | 실제 |
| `status` | 원문 확인 | 원문 확인 | 원문 확인 | 원문 확인 | 예시 |
| `body` | 비움 | 공고문, 과업지시서, 규격서, 시방서의 글(일부를 아래에 표시) | 비움 | 비움 | 실제 |
| `attachments` | 비움 | 파일 5개의 이름, 링크, 해시 | 비움 | 비움 | 실제 |
| `raw` | 발주계획 API 응답 | 입찰공고 API 응답 | 계약과정 API 응답 중 낙찰 부분 | 계약과정 API 응답 중 계약 부분 | 실제 |
| `published_at` | 2026-04-09 16:17:54 | 2026-04-09 16:28:24 | 2026-04-15 11:00:00 | 2026-04-17 23:59:59 | 실제 |
| `time_known` | 참 | 참 | 참 | 거짓 | 실제 |
| `visible_at` | 2026-04-09 16:17:54 | 2026-04-09 16:28:24 | 2026-04-15 11:00:00 | 2026-04-17 23:59:59 | 실제 |
| `collected_at` | 2026-12-17 09:02:00 | 2026-12-17 09:02:00 | 2026-12-17 09:02:00 | 2026-12-17 09:02:00 | 날짜만 실제 |

- 낙찰과 계약의 링크는 입찰공고와 같다. 따로 볼 수 있는 링크가 자료에 없다.
- 낙찰은 개찰 시각, 계약은 계약일을 발표 시각으로 썼다. 실제로 공개된 때는 자료에 없어 더 늦을 수 있다.
- 2행의 `body`에는 다음 문장이 들어 있다.

> 납품기간 : 계약 체결일로부터 30일 이내
>
> 기초금액(부가세 포함) : ￦ 26,000,000원

### `ai_result`

1~4행은 문서마다 내용을 뽑은 결과이고, 5행은 사건을 과거 사례와 비교한 결과다.

| 열 | 1행 | 2행 | 3행 | 4행 | 5행 | 값 구분 |
|---|---|---|---|---|---|---|
| `id` | 1 | 2 | 3 | 4 | 5 | 예시 |
| `task` | 내용 추출 | 내용 추출 | 내용 추출 | 내용 추출 | 사례 비교 | 예시 |
| `document_id` | 1 | 2 | 3 | 4 | 비움 | 예시 |
| `event_id` | 비움 | 비움 | 비움 | 비움 | 1 | 예시 |
| `input_hash` | 예시-입력-1 | 예시-입력-2 | 예시-입력-3 | 예시-입력-4 | 예시-입력-5 | 예시 |
| `model` | gpt-6.1-terra | gpt-6.1-terra | gpt-6.1-terra | gpt-6.1-terra | gpt-6.2-sol | 예시 |
| `prompt_version` | 추출-예시1 | 추출-예시1 | 추출-예시1 | 추출-예시1 | 비교-예시1 | 예시 |
| `request` | 추출 요청 | 추출 요청 | 추출 요청 | 추출 요청 | 비교 요청 | 예시(아래 JSON) |
| `result` | 결과 1 | 결과 2 | 결과 3 | 결과 4 | 결과 5 | 1~4는 값과 근거가 실제, 5는 예시 |
| `status` | 성공 | 성공 | 성공 | 성공 | 성공 | 예시 |
| `error` | 비움 | 비움 | 비움 | 비움 | 비움 | 예시 |
| `input_tokens` | 900 | 15000 | 600 | 600 | 2000 | 예시 |
| `output_tokens` | 350 | 1200 | 250 | 200 | 200 | 예시 |
| `cost_usd` | 0.001 | 0.01 | 0.001 | 0.001 | 0.01 | 예시 |
| `created_at` | 2026-12-17 09:04:00 | 2026-12-17 09:05:00 | 2026-12-17 09:06:00 | 2026-12-17 09:07:00 | 2026-12-17 09:09:00 | 예시 |

추출 요청(1~4행이 같음)

```json
{
  "지시": "문서에 적힌 내용만 뽑고, 값마다 근거 문장을 붙인다. 없는 내용은 만들지 않는다.",
  "항목": [
    "수요기관",
    "품목",
    "수량",
    "금액",
    "일정",
    "규격",
    "참가제한",
    "구매이유"
  ],
  "보낸 열": [
    "title",
    "body",
    "raw"
  ]
}
```

결과 1. 발주계획

```json
{"뽑은 내용": [
  {"항목": "수요기관", "값": "충청남도 계룡시 보건소", "근거": "orderInsttNm: 충청남도 계룡시 보건소", "구분": "사실"},
  {"항목": "품목", "값": "체성분분석기", "근거": "prdctClsfcNoNm: 체성분분석기", "구분": "사실"},
  {"항목": "수량", "값": "1대", "근거": "qtyCntnts: 1", "구분": "사실"},
  {"항목": "발주금액", "값": 26000000, "근거": "sumOrderAmt: 26000000", "구분": "사실"},
  {"항목": "발주 예정", "값": "2026년 4월", "근거": "orderMnth: 04", "구분": "사실"},
  {"항목": "용도", "값": "건강증진사업", "근거": "usgCntnts: 건강증진사업", "구분": "사실"}
]}
```

결과 2. 입찰공고

```json
{"뽑은 내용": [
  {"항목": "수요기관", "값": "충청남도 계룡시 보건소", "근거": "dminsttNm: 충청남도 계룡시 보건소", "구분": "사실"},
  {"항목": "품목", "값": "체성분분석기", "근거": "bidNtceNm: 2026년 농어촌의료서비스개선사업 체성분분석기 구입", "구분": "사실"},
  {"항목": "배정예산", "값": 26000000, "근거": "asignBdgtAmt: 26000000", "구분": "사실"},
  {"항목": "입찰 마감", "값": "2026-04-15 10:00", "근거": "bidClseDt: 2026-04-15 10:00:00", "구분": "사실"},
  {"항목": "수량", "값": "1대", "근거": "체성분분석기 1대 ※ 세부내역 규격서 참조", "구분": "사실"},
  {"항목": "구매이유", "값": "농어촌의료서비스개선사업", "근거": "2026년 농어촌의료서비스개선사업 체성분분석기 구입", "구분": "해석"},
  {"항목": "참가제한", "값": "지역제한: 충남", "근거": "소재지)가 충청남도 내에 있는 업체로서 아래 자격을 모두 갖춘 업체", "구분": "사실"},
  {"항목": "납품기한", "값": "계약일로부터 30일 이내", "근거": "납품기간 : 계약 체결일로부터 30일 이내", "구분": "사실"},
  {"항목": "기초금액", "값": 26000000, "근거": "기초금액(부가세 포함) : ￦ 26,000,000원", "구분": "사실"},
  {"항목": "주파수", "값": "5,50,250,500,1000,3000kHz", "근거": "생체임피던스(Z) : 6가지 주파수 대역(5kHz, 50kHz, 250kHz, 500kHz, 1MHz, 3MHz)에서 각각 5가 부위별 (오른팔, 왼팔, 몸통, 오른다리, 왼다리)로 30가지 임피던스 측정(DSM-BIA방식),", "구분": "사실"},
  {"항목": "요구기능", "값": "체수분", "근거": "측정 결과지 : 기본(성인)결과지, 소아용결과지(소아측정시), 체수분결과지, 체형결과지, 연령별비교결과지,", "구분": "사실"},
  {"항목": "요구기능", "값": "소아용 결과지", "근거": "측정 결과지 : 기본(성인)결과지, 소아용결과지(소아측정시), 체수분결과지, 체형결과지, 연령별비교결과지,", "구분": "사실"},
  {"항목": "요구기능", "값": "위상각", "근거": "- 위상각 : 3가지 주파수 대역(5kHz, 50kHz, 250kHz)에서 각각 5가지 부위별(오른팔, 왼팔, 몸통, 오른다리,", "구분": "사실"},
  {"항목": "측정방식", "값": "BIA(DSM-BIA)", "근거": "- 생체임피던스(Z) : 6가지 주파수 대역(5kHz, 50kHz, 250kHz, 500kHz, 1MHz, 3MHz)에서 각각 5가 부위별 (오른팔, 왼팔, 몸통, 오른다리, 왼다리)로 30가지 임피던스 측정(DSM-BIA방식),", "구분": "사실"},
  {"항목": "설치장소·사용부서", "값": "계룡시보건소 체성분분석실", "근거": "○ 계룡시보건소 체성분분석실 (설치장소 : 충청남도 계룡시 계룡시 장안로 54)", "구분": "사실"}
]}
```

결과 3. 낙찰

```json
{"뽑은 내용": [
  {"항목": "수요기관", "값": "충청남도 계룡시 보건소", "근거": "bidDminsttNm: 충청남도 계룡시 보건소", "구분": "사실"},
  {"항목": "업체", "값": "(주)효선", "근거": "(주)효선", "구분": "사실"},
  {"항목": "낙찰금액", "값": 24462500, "근거": "24462500^94.16", "구분": "사실"},
  {"항목": "개찰", "값": "2026-04-15 11:00", "근거": "2026-04-15 11:00:00", "구분": "사실"}
]}
```

결과 4. 계약

```json
{"뽑은 내용": [
  {"항목": "수요기관", "값": "충청남도 계룡시 보건소", "근거": "bidDminsttNm: 충청남도 계룡시 보건소", "구분": "사실"},
  {"항목": "계약금액", "값": 24462500, "근거": "24462500^2026-04-17", "구분": "사실"},
  {"항목": "계약일", "값": "2026-04-17", "근거": "24462500^2026-04-17", "구분": "사실"}
]}
```

비교 요청(5행)

```json
{
  "지시": "건네받은 과거 사례만 써서 공통점과 차이점을 적고, 문장마다 사건 번호를 붙인다.",
  "기준일": "2026-04-10 12:00",
  "사건": 1,
  "과거 사건": [
    2
  ]
}
```

결과 5. 과거 사례 비교

```json
{
  "비교": [
    {
      "사건": 2,
      "공통점": "두 건 모두 보건소의 체성분분석기 구매이고, 규격서의 임피던스 주파수 6가지가 같다.",
      "차이점": "음성군은 건강생활지원센터에서, 계룡시는 보건소 체성분분석실에서 쓸 장비다."
    }
  ]
}
```

### `event`

1행이 계룡시 구매다. 2행은 비슷한 과거 사례로 쓴 음성군 보건소 구매이며, 이 건의 문서와 단계는 생략했다.

| 열 | 1행 | 2행 | 값 구분 |
|---|---|---|---|
| `id` | 1 | 2 | 예시 |
| `kind` | 구매 | 구매 | 자료를 보고 나눔 |
| `scope` | 직접 | 직접 | 자료를 보고 나눔 |
| `title` | 2026년 농어촌의료서비스개선사업 체성분분석기 구입 | 음성군건강생활지원센터 체성분분석기 구입 | 실제 |
| `org_name` | 충청남도 계룡시 보건소 | 충청북도 음성군 보건소 | 실제 |
| `org_type` | 보건소 | 보건소 | 자료를 보고 나눔 |
| `org_code` | 5580013 | 4470017 | 실제 |
| `region` | 충청남도 | 충청북도 | 실제 |
| `buyer_org_name` | 충청남도 계룡시 보건소 | 충청북도 음성군 보건소 | 실제 |
| `facility` | 계룡시보건소 체성분분석실 | 음성군건강생활지원센터 | 실제 |
| `created_at` | 2026-12-17 09:08:00 | 2026-12-17 09:08:00 | 예시 |

### `stage`

문서 4개가 모두 사건 1에 붙어 화면에는 구매 한 건으로 나온다.

| 열 | 1행 | 2행 | 3행 | 4행 | 값 구분 |
|---|---|---|---|---|---|
| `id` | 1 | 2 | 3 | 4 | 예시 |
| `event_id` | 1 | 1 | 1 | 1 | 예시 |
| `document_id` | 1 | 2 | 3 | 4 | 예시 |
| `kind` | 발주계획 | 입찰공고 | 낙찰 | 계약 | 실제 |
| `occurred_at` | 2026-04-09 16:17:54 | 2026-04-09 16:28:24 | 2026-04-15 11:00:00 | 2026-04-17 23:59:59 | 실제 |
| `time_known` | 참 | 참 | 참 | 거짓 | 실제 |
| `link_status` | 확정 | 확정 | 확정 | 확정 | 실제 |
| `link_basis` | 이 사건의 첫 문서 | 공고에 적힌 발주계획번호 R26DD20722870이 같음 | 입찰공고번호 R26BK01454794가 같음 | 입찰공고번호 R26BK01454794가 같음 | 실제 |

계룡시 자료에는 `후보`가 없다. 같은 건인지 확실하지 않은 문서가 있으면 `link_status`가 `후보`인 행이 생긴다.

### `judgment`

1행은 입찰이 열려 있던 2026-04-10로 돌아간 판정이고, 2행은 계약까지 확인한 지금의 판정이다.

| 열 | 1행 | 2행 | 값 구분 |
|---|---|---|---|
| `id` | 1 | 2 | 예시 |
| `event_id` | 1 | 1 | 예시 |
| `mode` | 재생 | 현재 | 예시 |
| `as_of` | 2026-04-10 12:00:00 | 2026-12-17 09:10:00 | 예시 |
| `rule_version` | 예시1 | 예시1 | 예시 |
| `category` | 구매 진행 | 구매 이력 | 예시 |
| `result` | 우선 대응 | 비움 | 예시 |
| `direction` | 증가 | 모름 | 예시 |
| `summary` | 충청남도 계룡시 보건소가 체성분분석기 1대를 사는 입찰을 공고했다. 배정예산은 2,600만 원이고 입찰은 2026-04-15 10:00에 마감한다. | 충청남도 계룡시 보건소가 체성분분석기를 샀다. 2026-04-17에 24,462,500원으로 계약했다. | 예시 |
| `reason` | 체성분분석기 구매, 수요기관, 입찰 마감이 확인되고 기준일에 입찰이 열려 있음 | 2026-04-17 계약이 확인돼 이미 끝난 구매임 | 예시 |
| `evidence` | 아래 JSON | 아래 JSON | 예시 |
| `products` | 아래 JSON | [] | 예시 |
| `similar_cases` | 아래 JSON | [] | 예시 |
| `next_actions` | ["나머지 규격 확인", "충남 지역 제한 등 참가 자격 확인"] | ["납품된 제조사와 모델 확인", "사용 현황 확인"] | 예시 |
| `created_at` | 2026-12-17 09:10:00 | 2026-12-17 09:10:00 | 예시 |

1행의 `evidence`. `근거 문장`은 실제 원문이고 나머지는 예시다.

```json
[
  {
    "부호": "＋",
    "항목": "품목",
    "내용": "체성분분석기 1대 구매 공고",
    "문서": 2,
    "근거 문장": "체성분분석기 1대 ※ 세부내역 규격서 참조",
    "위치": "본문",
    "영향": "품목에 체성분분석기가 적혀 있어 우선 대응의 품목 조건을 채움"
  },
  {
    "부호": "＋",
    "항목": "배정예산",
    "내용": "배정예산 2,600만 원",
    "문서": 2,
    "근거 문장": "asignBdgtAmt: 26000000",
    "위치": "API 응답의 asignBdgtAmt 항목",
    "영향": "예산이 정해져 있어 구매가 진행될 가능성을 높임"
  },
  {
    "부호": "？",
    "항목": "지금 쓰는 장비",
    "내용": "지금 쓰는 장비는 원문에 없음",
    "영향": "신규인지 교체인지 확인해야 함"
  }
]
```

1행의 `products`

```json
[
  {
    "제품": 6,
    "제품명": "InBody970S",
    "확인한 규격": "임피던스 주파수 6가지와 위상각 주파수 3가지가 규격서와 같음",
    "확인 필요": "나머지 규격"
  }
]
```

1행의 `similar_cases`. 기관, 계약일, 계약금액은 실제 값이다.

```json
[
  {
    "사건": 2,
    "기관": "충청북도 음성군 보건소",
    "계약일": "2026-02-13",
    "계약금액": 24100000,
    "결과": "구매 확인",
    "공통점": "두 건 모두 보건소의 체성분분석기 구매이고, 규격서의 임피던스 주파수 6가지가 같다.",
    "차이점": "음성군은 건강생활지원센터에서, 계룡시는 보건소 체성분분석실에서 쓸 장비다.",
    "AI 결과": 5
  }
]
```

2행의 `evidence`

```json
[
  {
    "부호": "？",
    "항목": "납품 제품",
    "내용": "납품된 제조사와 모델은 원문에 없음",
    "영향": "어느 회사 제품인지 단정할 수 없음"
  }
]
```

InBody970S는 규격을 비교해 고른 추천 예시다. 계룡시가 이 제품을 샀다는 뜻이 아니다. 실제로 납품된 제조사와 모델은 자료에 없다.

### `product`

전체 제품 중 비교에 쓴 3개만 보여 준다.

| 열 | 1행 | 2행 | 3행 | 값 구분 |
|---|---|---|---|---|
| `id` | 6 | 5 | 4 | 실제 |
| `name` | InBody970S | InBody770S | InBody580 | 실제 |
| `category` | 체성분분석기 | 체성분분석기 | 체성분분석기 | 실제 |
| `summary` | 최대 3 MHz를 사용하는 전문가용 체성분분석기. 연령별 평가와 부위별 위상각 분석을 지원한다. | 부위별 근육과 체수분을 분석하고 세포외수분비를 제공하는 전문가용 체성분분석기. | 전신 세포외수분비와 근육 균형을 살펴볼 수 있는 헬스케어용 체성분분석기. | 실제 |
| `spec` | {"주파수": ["5kHz", "50kHz", "250kHz", "500kHz", "1MHz", "3MHz"], "위상각 주파수": ["5kHz", "50kHz", "250kHz"], "결과지": ["체성분결과지", "소아∙청소년용결과지", "체형결과지", "체수분결과지", "연구결과지", "연령별평가결과지", "비교결과지"]} | {"주파수": ["5kHz", "50kHz", "250kHz", "500kHz", "1MHz"], "위상각 주파수": ["50kHz"], "결과지": ["체성분결과지", "소아용인바디결과지", "체형결과지", "체수분결과지"]} | {"주파수": ["5kHz", "50kHz", "500kHz"], "위상각 주파수": ["50kHz"], "결과지": ["체성분결과지", "소아용인바디결과지", "체형결과지"]} | 실제 |
| `url` | [링크](https://inbody.com/kr/ko/products/category/body-composition/6) | [링크](https://inbody.com/kr/ko/products/category/body-composition/5) | [링크](https://inbody.com/kr/ko/products/category/body-composition/4) | 실제 |
| `image_url` | [사진](https://inbodyinfra.blob.core.windows.net/inbodyhome/prod/product/1e220ef2-882e-4e09-9d16-dcd33daa8d23_970.png) | [사진](https://inbodyinfra.blob.core.windows.net/inbodyhome/prod/product/d034d604-9aab-4f43-a8f4-2dcc00627de1_770.png) | [사진](https://inbodyinfra.blob.core.windows.net/inbodyhome/prod/product/4d0b5946-4076-4f4c-bfd4-fadd8230f0c8_580.png) | 실제 |

## 표 정의

```sql
CREATE TYPE collection_source AS ENUM ('나라장터', '지방정부 공공문서', '지방의회 회의록', '정책브리핑', '복지부 RSS', 'Perplexity 검색', '인바디 홈페이지', '기존 자료');
CREATE TYPE run_status AS ENUM ('실행 중', '성공', '일부 실패', '실패');
CREATE TYPE document_type AS ENUM ('조달 자료', '의회 회의록', '지자체·공공기관', '정책 자료', '언론', '인바디 홈페이지', '그 밖');
CREATE TYPE document_status AS ENUM ('원문 확인', '원문 확인 대기', '수집 금지', '읽기 실패');
CREATE TYPE ai_task AS ENUM ('내용 추출', '사례 비교');
CREATE TYPE ai_status AS ENUM ('성공', '실패');
CREATE TYPE event_kind AS ENUM ('구매', '사업', '정책', '협약', '활용');
CREATE TYPE event_scope AS ENUM ('직접', '참고');
CREATE TYPE stage_kind AS ENUM ('소식', '협약', '예산', '발주계획', '사전규격', '입찰공고', '낙찰', '계약', '설치');
CREATE TYPE link_status AS ENUM ('확정', '후보');
CREATE TYPE judgment_mode AS ENUM ('현재', '재생');
CREATE TYPE judgment_category AS ENUM ('구매 진행', '구매 이력', '수요 가능성', '진행 확인 안 됨', '걸러냄');
CREATE TYPE judgment_result AS ENUM ('우선 대응', '추가 확인', '참고');
CREATE TYPE demand_direction AS ENUM ('증가', '감소', '모름');

CREATE TABLE collection_run (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  source collection_source NOT NULL,
  from_saved boolean NOT NULL DEFAULT false,
  query jsonb,
  status run_status NOT NULL,
  new_count int NOT NULL DEFAULT 0,
  changed_count int NOT NULL DEFAULT 0,
  duplicate_count int NOT NULL DEFAULT 0,
  failed_count int NOT NULL DEFAULT 0,
  error text,
  started_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz
);

CREATE TABLE document (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  run_id bigint NOT NULL REFERENCES collection_run(id),
  source_type document_type NOT NULL,
  key text NOT NULL,
  content_hash text NOT NULL,
  title text,
  url text,
  status document_status NOT NULL,
  body text,
  attachments jsonb,
  raw jsonb,
  published_at timestamptz,
  time_known boolean NOT NULL DEFAULT false,
  visible_at timestamptz,
  collected_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (key, content_hash)
);

CREATE TABLE event (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  kind event_kind NOT NULL,
  scope event_scope,
  title text NOT NULL,
  org_name text,
  org_type text,
  org_code text,
  region text,
  buyer_org_name text,
  facility text,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE ai_result (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  task ai_task NOT NULL,
  document_id bigint REFERENCES document(id),
  event_id bigint REFERENCES event(id),
  input_hash text NOT NULL,
  model text NOT NULL,
  prompt_version text NOT NULL,
  request jsonb NOT NULL,
  result jsonb,
  status ai_status NOT NULL,
  error text,
  input_tokens int,
  output_tokens int,
  cost_usd numeric(12,6),
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (status <> '성공' OR result IS NOT NULL),
  CHECK (CASE task WHEN '내용 추출' THEN document_id IS NOT NULL AND event_id IS NULL ELSE event_id IS NOT NULL AND document_id IS NULL END)
);

CREATE UNIQUE INDEX ai_result_reuse ON ai_result (task, input_hash, model, prompt_version) WHERE status = '성공';

CREATE TABLE stage (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  event_id bigint NOT NULL REFERENCES event(id),
  document_id bigint NOT NULL REFERENCES document(id),
  kind stage_kind NOT NULL,
  occurred_at timestamptz,
  time_known boolean NOT NULL DEFAULT false,
  link_status link_status NOT NULL,
  link_basis text NOT NULL,
  UNIQUE (event_id, document_id, kind)
);

CREATE TABLE judgment (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  event_id bigint NOT NULL REFERENCES event(id),
  mode judgment_mode NOT NULL,
  as_of timestamptz NOT NULL,
  rule_version text NOT NULL,
  category judgment_category NOT NULL,
  result judgment_result,
  direction demand_direction NOT NULL,
  summary text NOT NULL,
  reason text NOT NULL,
  evidence jsonb NOT NULL DEFAULT '[]',
  products jsonb NOT NULL DEFAULT '[]',
  similar_cases jsonb NOT NULL DEFAULT '[]',
  next_actions jsonb NOT NULL DEFAULT '[]',
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (event_id, mode, as_of, rule_version),
  CHECK ((result IS NOT NULL) = (category IN ('구매 진행', '수요 가능성')))
);

CREATE TABLE product (
  id int PRIMARY KEY,
  name text NOT NULL,
  category text NOT NULL,
  summary text,
  spec jsonb,
  url text,
  image_url text
);
```

## 화면 목록을 만드는 SQL

사건마다 한 줄씩, 가장 최근 단계와 현재 판정을 보여 준다. 계룡시 보건소는 문서가 4개지만 `계약` 한 줄로 나온다.

```sql
SELECT e.title, e.org_name, s.kind AS stage, j.category, j.result
FROM event e
LEFT JOIN LATERAL (
  SELECT s.kind FROM stage s JOIN document d ON d.id = s.document_id
  WHERE s.event_id = e.id AND s.link_status = '확정' AND d.visible_at <= now()
  ORDER BY s.occurred_at DESC NULLS LAST, s.kind DESC LIMIT 1
) s ON true
LEFT JOIN LATERAL (
  SELECT * FROM judgment WHERE event_id = e.id AND mode = '현재'
  ORDER BY as_of DESC LIMIT 1
) j ON true;
```

## 확인한 결과

PostgreSQL 17 임시 DB에 위 SQL로 테이블을 만들고 예시 값을 넣어 확인했다.

- 7개 테이블에 모두 저장됐다. 목록 SQL에서 계룡시 문서 4개가 `계약`, `구매 이력` 한 줄로 나왔다.
- 기준일 2026-04-10에는 발주계획과 입찰공고만 보였다.
- 같은 문서, 같은 AI 요청, 한 사건에 같은 문서와 단계를 두 번 붙이기, 구매 이력에 붙인 판정, 목록에 없는 단계는 저장되지 않았다.
- `후보`로 붙인 문서는 목록의 단계를 바꾸지 않았다.
- 결과 1~4의 근거는 모두 실제 API 응답이나 첨부파일의 글에 있다. 비교할 때 띄어쓰기 차이는 무시했다.

전체 자료를 이 구조로 옮기는 것과 실제 AI 호출, 사례 검색, 규칙 실행은 아직 확인하지 않았다.

## 나중에 추가할 것

| 내용 | 지금 |
|---|---|
| 담당자 의견 | 저장하지 않음(FR-207, P2) |
| 사업-구매, 정책-사업 연결 | 따로 보여 주고 잇지 않음(ADR-0023, ADR-0026) |
