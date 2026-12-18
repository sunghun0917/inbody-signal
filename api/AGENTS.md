# api 규칙

루트 `AGENTS.md`를 먼저 따른다. 여기에는 이 폴더에만 해당하는 규칙을 적는다.

- **스택:** Python 3.11 이상, FastAPI, PostgreSQL, uv
- **맡는 일:** 수집, 정제, 중복 제거, 같은 사업 묶기, 규칙 판정, DB, 화면용 HTTP API
- **맡지 않는 일:** LLM과 임베딩 호출, LightRAG 사용. 모두 `ai/`의 함수를 부른다.

## 폴더 구조

계층별로 나눈다(ADR-0022). 폴더는 넣을 파일이 생길 때 만든다.

```text
api/app/
  main.py         앱 생성, 라우터 등록
  core/           설정, DB 연결
  routers/        HTTP 요청과 응답만. 업무 규칙과 SQL을 쓰지 않음
  services/       수집 순서, 묶기, 판정 등 업무 규칙. ai 패키지도 여기서 부름
  repositories/   PostgreSQL 읽기와 쓰기
  clients/        나라장터, 검색 등 외부 API 호출
  models/         DB 표
  schemas/        요청과 응답 형식
```

- 호출은 `routers → services → repositories·clients` 방향으로만 한다.
- 판정 규칙은 DB나 외부 API를 부르지 않는 함수로 둔다. 실제 자료를 넣어 바로 테스트할 수 있어야 한다.
- 수집 명령과 HTTP API는 같은 `services` 함수를 부른다.

## 지킬 것

- 날짜, 금액, 구매 여부는 PostgreSQL이 기준이다. `ai/`가 찾은 사례는 DB에서 다시 확인하고, DB에 없으면 버린다.
- 유사 사례에서 기준일 이후 자료와 같은 사업을 빼는 일은 여기서 한다. LightRAG에는 문서를 제한해 검색하는 기능이 없다.
- 판정은 규칙 코드로만 한다. 기준은 `docs/plans/judgment-rules.md`다. 같은 입력이면 같은 판정이 나와야 한다.
- 같은 자료를 다시 수집해도 행이 늘지 않아야 한다.
- 실시간 수집과 저장한 원본 재생은 같은 처리 코드를 쓴다.
- 나라장터 자료 묶기는 `scripts/g2b_merge.py`에 이미 있다. 새로 만들지 말고 가져다 쓴다.
- 표 구조는 `docs/plans/db-design.md`의 7개 테이블을 따른다(ADR-0026). 테이블을 더 만들지 않는다.
- 수집은 하루 한 번 자동으로 실행하고, 같은 수집을 명령으로도 실행할 수 있게 한다.
- JSON에 넣는 문서, 사건, 제품 번호가 실제로 있는지 저장하기 전에 확인한다.
