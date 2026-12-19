# api

InBody Signal KR의 FastAPI 서버다. PostgreSQL 초기화, 연결 상태 확인, 저장한 나라장터 자료 적재, 판정 저장과 조회를 제공한다.

## Docker Compose로 실행

```sh
docker compose up -d --build
curl http://127.0.0.1:8000/health
```

`.env` 없이 실행할 수 있다. 포트나 개발 DB 설정을 바꾸려면 저장소 루트의 `.env.example`을 참고한다. API와 DB는 기본적으로 각각 `127.0.0.1:8000`, `127.0.0.1:5432`에서 접속한다. API는 시작할 때 테이블을 초기화하고 제품 자료를 갱신한다. PostgreSQL 데이터는 이름 있는 볼륨에 저장하고 API는 `data/`를 읽기 전용으로 연결한다.

## 로컬 실행과 테스트

PostgreSQL을 띄운 뒤 `api/`에서 Python 3.11 이상과 uv로 실행한다.

```sh
uv run python -m app.cli init-db
uv run uvicorn app.main:app
uv run pytest -q
```

로컬 실행은 `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` 환경 변수를 읽는다. 루트의 `.env` 값을 사용하려면 `uv run`에 `--env-file ../.env`를 추가한다. 테스트는 같은 PostgreSQL 서버에 별도 `inbody_test` 데이터베이스를 만들고 종료 시 삭제한다. 테스트용 이름은 `POSTGRES_TEST_DB`로 바꿀 수 있으며, 개발 DB와 달라야 하고 `_test`로 끝나야 한다. 테스트 계정에는 데이터베이스 생성 권한이 필요하다.

## 저장한 나라장터 자료 적재

DB 초기화 후 `api/`에서 실행한다.

```sh
uv run python -m app.cli ingest --saved ../data --until 2026-11-08
uv run python -m app.cli ingest --saved ../data --until 2026-11-10
uv run python -m app.cli ingest --saved ../data
```

`--saved`에 지정한 폴더에는 `raw/`, `processed/`와 저장한 첨부 글이 있어야 한다. 첨부 글은 `local/g2b-attach/redacted/` 아래에서 읽는다. `직접` 구매는 읽음 상태인 첨부의 글을 저장하고, `참고` 구매는 첨부 목록과 확인 결과를 저장한다.

`--until`을 주면 해당 날짜의 23:59:59(한국 시각)까지 공개된 자료를 적재한다. 날짜를 알 수 있는 자료만 포함한다. 같은 문서를 다시 적재하면 중복으로 집계하고, 내용이 바뀌면 이전 버전을 보존한다. 명령은 출처별 실행 번호와 신규·변경·중복·실패 건수를 JSON으로 출력한다. 공개 시각을 확인할 수 없는 연결은 출력의 `warnings`에서 확인할 수 있다. 필요한 첨부 글이 없거나 저장 중 오류가 나면 정상 문서는 적재하고 해당 문서의 실패를 실행 기록에 남긴 뒤 종료 코드 1을 반환한다.

## 판정과 수집 버튼 시연

```sh
uv run python -m app.cli judge --mode 재생 --as-of 2026-11-10
uv run python -m app.cli judge --mode 현재
```

재생은 지정한 날의 23:59:59(한국 시각), 현재는 명령을 실행한 시각을 기준으로 판정한다. 같은 모드·기준일·규칙 버전의 판정을 다시 실행하면 해당 날짜의 결과를 교체한다.

빈 시연용 DB에 11월 8일까지의 저장본을 넣은 뒤 11월 10일 재생을 판정한다.

```sh
uv run python -m app.cli ingest --saved ../data --until 2026-11-08
uv run python -m app.cli judge --mode 재생 --as-of 2026-11-10
```

화면에서 재생 모드와 2026-11-10을 선택하고 **수집**을 누른다. 11월 10일까지의 저장본을 적재한 뒤 목록을 갱신한다. 국립암센터의 체성분분석기 사전규격이 우선 대응에 나타난다. 같은 기준일로 한 번 더 수집하면 신규 건수가 0이다.

- 작업 규칙: [AGENTS.md](AGENTS.md)
- 표 구조: [DB 설계](../docs/plans/db-design.md)
- 판정 기준: [자료별 판정 순서](../docs/plans/judgment-rules.md)
- 데이터 위치: [데이터 폴더 안내](../data/README.md)
