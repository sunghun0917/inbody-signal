# EC2 배포 안내

- 작성일: 2026-12-20
- 결정: [ADR-0028](../adr/0028-fastapi-and-ec2-demo.md)
- 상태: 준비. 서버에서 실행해 보기 전이다.

## 구성

```text
브라우저 → 도메인(HTTPS 443) → EC2 nginx → 웹 컨테이너(127.0.0.1:5173) → API → PostgreSQL
```

- Qdrant와 Neo4j는 띄우지 않는다. 과거 사례는 로컬에서 미리 검색해 DB에 저장한 결과를 보여준다.
- 서버에는 인증키를 두지 않는다. 로그인이 없어 누구나 수집 버튼을 누를 수 있기 때문이다. 시연은 `재생` 모드로 한다. `현재` 모드의 새 수집은 로컬에서만 된다.

## 1. 사람이 할 일

1. EC2 인스턴스를 만든다.
   - Ubuntu Server 24.04 LTS (x86_64), `t3.medium`(메모리 4GB), 디스크 20GB
   - 새 키 페어를 만들어 `.pem` 파일을 내려받는다.
   - 보안 그룹: 22번은 **내 IP만**, 80번과 443번은 모든 곳. 다른 포트는 열지 않는다.
2. 탄력적 IP를 하나 만들어 인스턴스에 연결한다.
3. 도메인의 DNS에 A 레코드를 만들고 탄력적 IP를 넣는다. TTL은 짧게(300초) 한다.

## 2. 서버 준비

```sh
sudo apt-get update && sudo apt-get install -y docker.io docker-compose-v2 nginx certbot python3-certbot-nginx
sudo usermod -aG docker ubuntu   # 다시 접속해야 적용된다
```

## 3. 올리기

로컬에서 코드, 시연 DB, 저장소에 없는 자료를 보낸다. `.env`는 보내지 않는다.

```sh
git archive --format=tar.gz -o app.tar.gz dev
scp -i <키.pem> app.tar.gz demo.dump ubuntu@<IP>:
scp -i <키.pem> -r data/local/products ubuntu@<IP>:
```

서버에서 실행한다.

```sh
mkdir -p app && tar xzf app.tar.gz -C app && cp -r products app/web/public/products
cd app && printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 16)" > .env && chmod 600 .env
docker compose up -d --wait postgres
docker compose exec -T postgres pg_restore -U inbody -d inbody --no-owner < ../demo.dump
docker compose up -d --build api web
curl -f http://127.0.0.1:8000/health
```

## 4. nginx와 HTTPS

```sh
sed 's/DOMAIN/<도메인>/' deploy/nginx.conf | sudo tee /etc/nginx/sites-available/inbody-signal
sudo ln -s /etc/nginx/sites-available/inbody-signal /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d <도메인> --redirect
```

## 5. 확인

- [ ] `https://<도메인>`에서 목록이 나오고 `http://`는 `https://`로 바뀐다
- [ ] 재생 2026-11-10에서 수집을 누르면 새 자료가 반영되고, 한 번 더 누르면 신규가 0건이다
- [ ] 정책 소식에 과거 사례가, 제품 비교에 사진이 나온다
- [ ] 밖에서 5432, 8000, 5173번 포트에 접속되지 않는다
- [ ] 서버를 다시 켠 뒤 `docker compose up -d`로 살아난다

## 6. 시연 뒤 지우는 순서

1. 탄력적 IP의 연결을 끊고 **릴리스**한다. 남겨 두면 요금이 계속 나온다.
2. 인스턴스를 **종료(terminate)** 한다.
3. 볼륨과 스냅샷이 남았는지 보고 지운다.
4. DNS의 A 레코드를 지운다.
