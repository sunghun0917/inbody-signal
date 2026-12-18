# ADR-0022: FastAPI, PostgreSQL, React로 만들고 web, api, ai 폴더로 나눔

- 상태: 승인(기술 스택, 폴더 구분, PoC 우선순위, Docker Compose 하나로 실행, api의 계층 구조, DB enum) · 제안(api의 세부 폴더, ai를 패키지로 사용, 폴더별 역할, 컨테이너 나누기)
- 날짜: 2026-12-18
- 관련: ADR-0018, ADR-0021, [DB 설계](../plans/db-design.md)

## 배경
구현을 시작하기 전에 기술 스택과 폴더 구조, 무엇을 먼저 챙길지 정해야 했다.

## 결정

**승인**
- 서버는 FastAPI, RDB는 PostgreSQL, 화면은 React, TypeScript, Vite로 만든다.
- LightRAG는 Qdrant(벡터), Neo4j(그래프), 로컬 파일(나머지)에 저장한다.
- `web`, `api`, `ai` 폴더로 나누고 폴더마다 `AGENTS.md`, `CLAUDE.md`, `README.md`를 둔다.
- 전체를 Docker Compose 하나로 띄운다.
- `api`의 폴더는 계층별(layer-based)로 나눈다.
- 값이 정해진 DB 열은 PostgreSQL enum으로 만든다. 코디네이터는 값이 아직 바뀔 수 있어 `text`와 `CHECK`를 추천했지만 사용자가 enum으로 정했다(이유 확인 필요).
- 실제로 쓰는 서비스가 아니라 PoC다. 보안과 사용성보다 기능 개발과 성능 평가를 먼저 한다.

**제안**
- `api`의 계층은 `routers`, `services`, `repositories`, `clients`, `models`, `schemas`, `core`로 한다. 자세한 역할은 `api/AGENTS.md`에 둔다.
- `ai`는 따로 띄우는 서버가 아니라 `api`가 불러 쓰는 Python 패키지로 만든다.
- PostgreSQL은 `api`만 읽고 쓴다. `ai`는 글을 받아 추출 결과나 사례 번호를 돌려준다.
- 컨테이너는 `web`, `api`, `postgres`, `qdrant`, `neo4j` 다섯 개다. `ai`는 `api` 컨테이너 안에서 실행한다.
- 보안을 미뤄도 인증키와 개인정보 보호는 유지한다. 대화 기록과 실행 자료를 제출하기 때문이다.

## 이유
- PoC 우선순위: 사용자가 말한 이유는 실제로 쓰는 서비스가 아니라는 것이다.
- FastAPI, PostgreSQL, React, 계층별 구조를 고른 이유: 이유 확인 필요
- `ai`를 패키지로 두면 서버와 통신 코드가 하나씩 줄어든다(코디네이터 의견).

## 검토한 대안
- SQLite: DB 설계안의 제안이었다. 파일 하나라 시연이 쉽지만 사용자가 PostgreSQL로 정했다.
- `ai`를 별도 서버로 분리: 따로 배포하거나 확장할 일이 생기면 쓴다.
- 기능별 폴더(시그널, 수집, 판정): 기능이 많아지면 관련 파일을 찾기 쉽지만, 사용자가 계층별 구조로 정했다.

## 결과
- 명령 하나로 전체를 띄울 수 있다. 대신 컨테이너 다섯 개를 돌릴 메모리가 필요하다.
- SQLite 기준이던 DB 설계안을 PostgreSQL에 맞게 다시 썼다.
- LightRAG의 로컬 파일 저장소는 여러 프로세스가 따로 열면 안 된다. 색인과 검색을 같은 프로세스에서 한다.

## 재검토 조건
평가자가 직접 실행해야 하는데 구성이 부담될 때, 또는 `ai`만 따로 실행해야 할 때.
