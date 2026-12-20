# EC2 배포 안내

- 작성일: 2026-12-20
- 결정: [ADR-0028](../adr/0028-fastapi-and-ec2-demo.md)
- 상태: 2026-12-20에 https://inbodysignal.site 로 배포했다(`t3.large`, 30GB). 수집 시연, 인증서 갱신 시험, 재부팅 뒤 자동 실행을 확인했다.

## 구성

```text
브라우저 → 도메인(HTTPS 443) → EC2 nginx → 웹 컨테이너(127.0.0.1:5173) → API → PostgreSQL
```

- `현재` 수집이 끝나면 새 정책·사업 소식의 과거 사례를 LightRAG로 검색하도록 Qdrant와 Neo4j도 서버에 띄운다(2026-12-21 사용자 결정). `재생`은 저장된 검색 결과를 보여준다.
- 실제 수집도 되도록 서버의 `.env`에 인증키를 둔다(2026-12-20 사용자 결정). 발표 시연은 저장본을 쓰는 `재생` 모드로 한다.

## 1. 사람이 할 일

1. EC2 인스턴스를 만든다.
   - Ubuntu Server 24.04 LTS (x86_64), `t3.large`(메모리 8GB), 디스크 30GB
   - 새 키 페어를 만들어 `.pem` 파일을 내려받는다.
   - 보안 그룹: 22번은 **내 IP만**, 80번과 443번은 모든 곳. 다른 포트는 열지 않는다.
2. 탄력적 IP를 하나 만들어 인스턴스에 연결한다.
3. 도메인의 DNS에 A 레코드를 만들고 탄력적 IP를 넣는다. TTL은 짧게(300초) 한다.

## 2. 서버 준비

```sh
sudo apt-get update && sudo apt-get install -y docker.io docker-compose-v2 docker-buildx nginx certbot python3-certbot-nginx
sudo usermod -aG docker ubuntu   # 다시 접속해야 적용된다
```

## 3. 올리기

로컬의 `data/local/deploy/`에 두 파일을 만들어 두었다. 인증키가 없는 것을 확인했다.

| 파일 | 내용 |
|---|---|
| `app.tar.gz` | `dev`의 코드와 저장소에 없는 자료(첨부 글, 소식 원문, AI 추출 결과, 제품 사진) |
| `demo.dump` | 2026-11-08까지 수집하고 과거 사례를 저장한 DB |

```sh
scp -i <키.pem> data/local/deploy/app.tar.gz data/local/deploy/demo.dump ubuntu@<IP>:
```

서버에서 실행한다. DB를 먼저 복원한 뒤 API를 띄운다. 순서를 바꾸면 빈 테이블이 먼저 생겨 복원이 실패한다.

```sh
mkdir -p app && tar xzf app.tar.gz -C app && cd app
printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 16)" > .env && chmod 600 .env
docker compose up -d --wait postgres
docker compose exec -T postgres pg_restore -U inbody -d inbody --no-owner < ../demo.dump
docker compose up -d --build api web
curl -f http://127.0.0.1:8000/health
```

과거 사례 색인은 로컬 것을 옮긴다. 다시 색인하면 평가한 결과와 달라질 수 있다.

1. 로컬의 Qdrant와 Neo4j를 멈추고 두 볼륨을 `index-volumes.tar.gz`로, `data/local/lightrag`를 `lightrag.tar.gz`로 묶어 보낸다.
2. 서버에서 `docker compose --profile case-index create qdrant neo4j`로 볼륨을 만들고 압축을 푼다.
3. `docker compose --profile case-index up -d qdrant neo4j`를 실행한다.

서버를 재부팅해도 다시 뜨도록 다섯 서비스에 `restart: unless-stopped`를 넣은 `docker-compose.override.yml`을 서버의 `app/`에 둔다.

`현재` 모드에서 실제로 수집하려면 `DATA_GO_KR_KEY`, `PERPLEXITY_API_KEY`, `OPENAI_API_KEY`를 서버의 `.env`에 넣고 `docker compose up -d api`를 실행한다. 파일 권한은 600으로 둔다. 로그인이 없어 누구나 수집을 실행할 수 있고, 한 번에 약 0.25달러가 든다([중간 점검 2](../report/2026-12-20-checkpoint-2.md)).

시연을 수집 전 상태로 되돌리려면 서버에서 `./reset-demo.sh`를 실행한다. API를 멈추고 `demo.dump`를 `pg_restore --clean --if-exists`로 다시 복원하고, 실제 수집이 새 기사를 넣는 `data/local/web-discover`를 `app.tar.gz`의 것으로 바꾼 뒤 API를 켠다. 수집 버튼은 누구나 누를 수 있으므로 발표 직전에 한 번 실행한다.

## 4. nginx와 HTTPS

```sh
sed 's/DOMAIN/<도메인> www.<도메인>/' deploy/nginx.conf | sudo tee /etc/nginx/sites-available/inbody-signal
sudo ln -s /etc/nginx/sites-available/inbody-signal /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d <도메인> -d www.<도메인> --redirect
```

## 5. 확인

- [ ] `https://<도메인>`에서 목록이 나오고 `http://`는 `https://`로 바뀐다
- [ ] 재생 2026-11-10에서 수집을 누르면 신규 4건이 들어와 국립암센터가 `우선 대응`에 나타나고, 한 번 더 누르면 신규가 0건이다
- [ ] 정책 소식에 과거 사례가, 제품 비교에 사진이 나온다
- [ ] 밖에서 5432, 8000, 5173번 포트에 접속되지 않는다
- [ ] 서버를 다시 켠 뒤 `docker compose up -d`로 살아난다

## 6. 시연 뒤 지우는 순서

1. 탄력적 IP의 연결을 끊고 **릴리스**한다. 남겨 두면 요금이 계속 나온다.
2. 인스턴스를 **종료(terminate)** 한다.
3. 볼륨과 스냅샷이 남았는지 보고 지운다.
4. DNS의 A 레코드를 지운다.
