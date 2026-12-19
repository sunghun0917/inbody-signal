# InBody Signal KR 웹

시그널 목록, 시그널 상세, 근거 상세, 수집 이력을 제공한다. 모드와 기준일은 주소에 유지된다.

```sh
npm ci
npm run dev
npm run build
npm test
```

`web/`에서 실행한다. 개발 서버는 `http://127.0.0.1:5173`에서 열리고 `/api/` 요청을 로컬 API 포트 8000에 전달한다. 포트를 바꾸려면 `WEB_PORT`와 `API_PORT`를 사용한다.

Compose는 저장소 루트에서 실행한다. nginx가 `/api/` 요청을 `api:8000`으로 전달한다.

제품 사진은 인바디 홈페이지의 썸네일을 2026-12-19에 내려받은 것이고 저장소에는 없다([ADR-0036](../docs/adr/0036-product-photos-outside-git.md)). `data/local/products/`의 `<제품 id>.png`를 `web/public/products/`로 복사한 뒤 빌드한다. 사진이 없으면 제품 이름과 링크만 나온다.

```sh
docker compose up -d --build
```

- [작업 규칙](AGENTS.md)
- [화면 요구사항 6장](../docs/requirements/requirements.md)
