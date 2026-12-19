# api

InBody Signal KR의 FastAPI 서버다. 현재 PostgreSQL 초기화와 연결 상태 확인을 제공한다.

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

- 작업 규칙: [AGENTS.md](AGENTS.md)
- 표 구조: [DB 설계](../docs/plans/db-design.md)
- 판정 기준: [자료별 판정 순서](../docs/plans/judgment-rules.md)
- 데이터 위치: [데이터 폴더 안내](../data/README.md)
