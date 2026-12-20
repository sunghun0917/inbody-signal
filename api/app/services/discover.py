from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from http.client import HTTPException
from ipaddress import ip_address
from os import getenv
from pathlib import Path
import re
from socket import getaddrinfo
from tempfile import mkdtemp
from types import SimpleNamespace
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit, urlunsplit

from sqlalchemy.orm import Session

from app.clients import local_gov, perplexity
from app.core.config import KST, ROOT, WEB_DISCOVER_DIR
from app.core.db import engine
from app.models.tables import CollectionRun
from app.repositories import runs, web_documents
from app.services.extraction import is_minutes
from scripts import g2b_merge, web_fetch


SEARCH = "Perplexity 검색"
LOCAL = "지방정부 공공문서"
SOURCES = (SEARCH, LOCAL)
SEARCH_FILE = "perplexity-search.json"
LOCAL_FILE = "local_gov_documents.json"
ORIGINALS_FILE = "web-originals.json"
QUERIES = ROOT / "data/reference/search-queries.json"
PRIVATE_PARAMS = {"servicekey", "apikey", "keyvalue", "token", "access_token", "password", "email",
                  "phone", "tel", "sessionid", "jsessionid", "phpsessid"}
TRACKING_PARAMS = {"fbclid", "gclid", "dclid", "mc_cid", "mc_eid"}
CONTACT_LABEL = re.compile(
    r"(?:담당\s*(?:자(?:명)?|부서|주무관|관)|작성\s*자|연구\s*책임자|책임\s*(?:연구자|자)|문의(?:처)?|등록\s*담당자)\s*[:：]?"
)
CONTACT_NAME = re.compile(
    r"(?:[가-힣]{2,4}\s*(?:주무관|담당자|연구책임자)|"
    r"(?:연구\s*책임자|책임\s*연구자|등록\s*담당자)\s*[:：]\s*[\w·]+)"
)


def private(value, secrets):
    return any(secret in unquote(value) for secret in secrets)


def clean_text(value, secrets):
    for secret in secrets:
        value = value.replace(secret, "[가림]").replace(quote(secret, safe=""), "[가림]")
    value = CONTACT_NAME.sub("[가림]", value.replace("\x00", ""))
    return g2b_merge.redact(" ".join(web_fetch.clean_sentences(value)))


def clean_paragraphs(paragraphs, secrets):
    cleaned = []
    contact_field = False
    for paragraph in paragraphs:
        if contact_field and re.fullmatch(r"[가-힣]{2,4}|[A-Za-z]+(?: [A-Za-z]+){0,2}", paragraph):
            contact_field = False
            continue
        contact_field = bool(CONTACT_LABEL.fullmatch(paragraph))
        if not CONTACT_LABEL.match(paragraph):
            cleaned.append(clean_text(paragraph, secrets))
    return "\n\n".join(filter(None, cleaned))


def original_labels(paragraphs, title, publisher):
    if re.match(r"^(?:보도자료|공지사항|새소식)\s*[|:]", title) and paragraphs:
        return paragraphs[0], publisher
    # 보도자료 PDF는 배포 표기 뒤에 제목을 두고 본문 첫 문장에 발표 기관을 밝힌다.
    if not title:
        release = next((i for i, line in enumerate(paragraphs[:15])
                        if re.match(r"^배포\s*[:：]?\s*\d{4}", line)), None)
        if release is not None:
            heading = paragraphs[release + 1:release + 4]
            if heading and any(line.startswith("-") for line in heading):
                title = " ".join(heading[:next(i for i, line in enumerate(heading) if line.startswith("-"))])
            agency = next((match[1] for line in paragraphs[:25]
                           if (match := re.match(r"^([가-힣]+(?:부|청|위원회))\(", line))), None)
            publisher = agency or publisher
    return title, publisher


def normalize_url(url, secrets=()):
    if not isinstance(url, str) or private(url, secrets):
        return None
    try:
        parsed = urlsplit(url.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username is not None:
            return None
        if parsed.port not in {None, 443 if parsed.scheme == "https" else 80}:
            return None
        host = parsed.hostname.rstrip(".").encode("idna").decode("ascii")
    except (UnicodeError, ValueError):
        return None
    if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", host):
        return None
    path = quote(parsed.path or "/", safe="/%:@!$&'()*+,;=-._~")
    if web_fetch.CONTACT.search(unquote(path)) or ";" in path and "jsessionid" in path.lower():
        return None
    params = [(key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True)
              if not key.lower().startswith("utm_") and key.lower() not in TRACKING_PARAMS | PRIVATE_PARAMS
              and not web_fetch.CONTACT.search(key + " " + value)]
    return urlunsplit((parsed.scheme, host, path, urlencode(sorted(params)), ""))


def domain(url):
    return (urlsplit(url).hostname or "").removeprefix("www.")


def listing(url):
    parts = urlsplit(url)
    path = parts.path.rstrip("/")
    tail = path.rsplit("/", 1)[-1]
    detail = any(value.lower() in {"view", "detail"} or re.search(r"\d", value)
                 for key, value in parse_qsl(parts.query)
                 if key.lower() not in {"page", "pageno", "currentpage", "pageindex", "menuno", "menuid", "mid"})
    return not detail and (not tail or bool(re.fullmatch(
        r"(?:index|list|news(?:room)?|press-releases?|board|bbs|notice)(?:\.[a-z]+)?", tail, re.I,
    )))


class PublicFetcher(web_fetch.Fetcher):
    def __init__(self, secrets):
        super().__init__()
        self.secrets = secrets

    def request(self, url):
        try:
            if not normalize_url(url, self.secrets):
                raise web_fetch.FetchError("실패", "지원하지 않는 주소")
            addresses = getaddrinfo(urlsplit(url).hostname, None)
            if not addresses or any(not ip_address(address[4][0]).is_global for address in addresses):
                raise web_fetch.FetchError("실패", "공개 주소가 아님")
        except (OSError, ValueError):
            raise web_fetch.FetchError("실패", "공개 주소를 확인할 수 없음") from None
        return super().request(url)


def read_original(fetcher, url, secrets):
    record = {"url": url, "title": None, "body": None, "date": None, "publisher": None, "error": None}
    try:
        raw, headers, final_url = fetcher.follow(url)
        final_url = normalize_url(final_url, secrets)
        if not final_url:
            raise web_fetch.FetchError("실패", "지원하지 않는 최종 주소")
        record["url"] = final_url
        paragraphs, title, publisher, published = web_fetch.extract(
            raw, headers, final_url, (), publication_only=True,
        )
        if listing(final_url):
            # 목록의 첫 글에 붙은 날짜를 목록 페이지의 발표일로 볼 수 없다.
            published = None
        else:
            title, publisher = original_labels(paragraphs, title, publisher)
        body = clean_paragraphs(paragraphs, secrets)
        if not body:
            raise web_fetch.FetchError("실패", "저장할 수 있는 본문이 없음")
        try:
            published = date.fromisoformat(published).isoformat() if published else None
        except ValueError:
            published = None
        record.update(body=body, date=published, title=clean_text(title, secrets) or None,
                      publisher=clean_text(publisher or "", secrets) or None,
                      status="원문 확인" if published else "원문 확인 대기")
    except web_fetch.FetchError as error:
        blocked = error.status == "robots 금지"
        record.update(status="수집 금지" if blocked else "읽기 실패", error=None if blocked else error.reason)
    except (HTTPException, OSError, ValueError, AssertionError) as error:
        record.update(status="읽기 실패", error=f"원문 응답을 읽을 수 없음 ({type(error).__name__})")
    host = domain(record["url"])
    record["source_type"] = ("정책 자료" if host in {"mohw.go.kr", "e-health.go.kr", "korea.kr"}
                             else web_fetch.source_type(record["url"]))
    record["checked_at"] = datetime.now(KST).isoformat()
    return record


def find_urls(queries, limit, key, secrets, entries):
    for query in queries[:limit]:
        entry = {"query": query["query"], "searched_at": datetime.now(KST).isoformat(), "urls": None}
        entries.append(entry)
        try:
            urls = [normalize_url(url, secrets) for url in perplexity.search(entry["query"], key)]
            entry["urls"] = list(dict.fromkeys(filter(None, urls)))
        except RuntimeError:
            continue


def find_local(queries, searches, originals, key, secrets):
    selected = {}
    lookups = {}
    for entry in searches:
        query = queries[entry["query"]]
        urls = entry["urls"] or []
        domains = {domain(url) for url in urls if domain(url).endswith(".go.kr")
                   and (listing(url) or listing(originals[url]["url"]))
                   and originals[url]["source_type"] == "지자체·공공기관"}
        scoped = query.get("local_domain")
        code = query.get("local_code")
        if scoped and not any(domain(url) == scoped and not listing(originals[url]["url"])
                              and originals[url]["status"] == "원문 확인" for url in urls):
            domains.add(scoped)
        if not domains:
            continue
        target = (query["local_title"], code)
        lookup = lookups.setdefault(target, {"title": target[0], "code": code, "rows": None, "error": None})
        if lookup["rows"] is None and not lookup["error"]:
            try:
                if not key:
                    raise RuntimeError("지방정부 공공문서 API 키가 없습니다.")
                lookup["rows"] = local_gov.documents(*target, key)
            except RuntimeError as error:
                lookup["error"] = str(error)
        for row in lookup["rows"] or []:
            url = normalize_url(row.get("orgnlUrl"), secrets)
            if not url or domain(url) not in domains or row.get("delYn") == "Y":
                continue
            selected[url] = {
                "url": url, "query": entry["query"],
                "title": clean_text(row.get("docTtl") or "", secrets),
                "publisher": clean_text(row.get("lclgvNm") or "", secrets),
                "posted_at": row["pstgDt"] if re.fullmatch(r"\d{14}", row.get("pstgDt") or "") else None,
                "body": row.get("mtxtCn") or "",
            }
    return {"documents": list(selected.values()),
            "lookups": [{key: value for key, value in lookup.items() if key != "rows"}
                        for lookup in lookups.values()]}


def replay_originals(store, search_log, until):
    snapshots = sorted(path.parent for path in store.glob(f"*/{ORIGINALS_FILE}"))
    if (store / ORIGINALS_FILE).is_file():
        snapshots.insert(0, store)
    if not snapshots:
        raise FileNotFoundError("웹 검색 결과와 원문 저장본이 없습니다.")
    cutoff = until.isoformat() if until else None
    searches, local_rows, lookups, aliases, originals = {}, {}, {}, {}, {}
    for snapshot in snapshots:
        search = web_fetch.read_json(snapshot / SEARCH_FILE)
        for entry in search["searches"]:
            query = entry["query"]
            previous = searches.get(query, {}).get("urls")
            if previous is not None and entry["urls"] is None:
                continue
            searches[query] = entry if previous is None else entry | {
                "urls": list(dict.fromkeys([*previous, *entry["urls"]]))
            }
        local = web_fetch.read_json(snapshot / LOCAL_FILE)
        local_rows.update((row["url"], row) for row in local["documents"])
        for lookup in local["lookups"]:
            target = (lookup["title"], lookup["code"])
            if not lookup["error"] or target not in lookups:
                lookups[target] = lookup
        for url, record in web_fetch.read_json(snapshot / ORIGINALS_FILE).items():
            confirmed = record["status"] == "원문 확인"
            eligible = confirmed and (not cutoff or record["date"] and record["date"] <= cutoff)
            rank = (bool(eligible), confirmed, datetime.fromisoformat(record["checked_at"]))
            final = record["url"]
            if url not in aliases or rank >= aliases[url][0]:
                aliases[url] = (rank, final)
            if final not in originals or rank >= originals[final][0]:
                originals[final] = (rank, record)
    search_log.update(searches=list(searches.values()), search_count=0, estimated_cost_usd=0,
                      stop_reason="저장본 재생")
    return {"documents": list(local_rows.values()), "lookups": list(lookups.values())}, {
        url: originals[final][1] for url, (_, final) in aliases.items()
    }


def collect_originals(store, max_searches, key, local_key, started_at, search_log, *, until=None):
    if not key:
        return replay_originals(store, search_log, until)

    secrets = tuple({item for secret in (key, local_key) if secret for item in (secret, unquote(secret))})
    queries = web_fetch.read_json(QUERIES)
    searches = search_log["searches"]
    try:
        find_urls(queries, max_searches, key, secrets, searches)
    finally:
        search_log.update(search_count=len(searches), estimated_cost_usd=len(searches) * 5 / 1000)
    search_log["stop_reason"] = "검색 한도 도달" if max_searches <= len(queries) else "검색어 소진"
    store.mkdir(parents=True, exist_ok=True)
    snapshot = Path(mkdtemp(prefix=f'{started_at:%Y%m%dT%H%M%S%f}-', dir=store))
    web_fetch.write_json(snapshot / SEARCH_FILE, search_log)
    urls = list(dict.fromkeys(url for entry in searches for url in entry["urls"] or []))
    fetcher = PublicFetcher(secrets)
    with ThreadPoolExecutor(max_workers=12) as pool:
        futures = {url: pool.submit(read_original, fetcher, url, secrets) for url in urls}
        originals = {url: future.result() for url, future in futures.items()}
        local_log = find_local({query["query"]: query for query in queries}, searches, originals, local_key, secrets)
        futures = {row["url"]: pool.submit(read_original, fetcher, row["url"], secrets)
                   for row in local_log["documents"] if row["url"] not in originals}
        originals.update({url: future.result() for url, future in futures.items()})
        for row in local_log["documents"]:
            record = originals[row["url"]]
            # 수집 제한을 만난 주소의 본문은 다른 경로에서 받은 값도 보관하지 않는다.
            row["body"] = (clean_paragraphs(row["body"].splitlines(), secrets)
                           if record["body"] else None)
            if record["body"] and row["publisher"]:
                record["publisher"] = row["publisher"]
    web_fetch.write_json(snapshot / LOCAL_FILE, local_log)
    web_fetch.write_json(snapshot / ORIGINALS_FILE, originals)
    return local_log, originals


def save_runs(bind, run_ids, search_log, local_log, originals, *, until=None, defer=False):
    searches = search_log["searches"]
    search_urls = dict.fromkeys(url for entry in searches for url in entry["urls"] or [])
    local_rows = {row["url"]: row for row in local_log["documents"]}
    result = {}
    keys = {source: set() for source in SOURCES}
    cutoff = until.isoformat() if until else None
    # 의회 회의록은 시그널 정보로 수집하지 않는다(ADR-0041).
    skipped = {url for url, record in originals.items() if is_minutes(SimpleNamespace(**record))}
    seen = set()
    with Session(bind) as session, session.begin():
        # 실행 간 주소 잠금 순서를 고정해 서로 다른 검색 결과 순서에도 교착을 피한다.
        for url in sorted({record["url"] for record in originals.values()
                           if not cutoff or record["date"] and record["date"] <= cutoff}):
            web_documents.lock_document(session, url)
        for source, query, urls, errors in (
            (SEARCH, search_log, search_urls, ["Perplexity 검색 실패" for entry in searches if entry["urls"] is None]),
            (LOCAL, {"lookups": local_log["lookups"]}, local_rows,
             [lookup["error"] for lookup in local_log["lookups"] if lookup["error"]]),
        ):
            run = session.get(CollectionRun, run_ids[source])
            run.query = query
            counts = dict(new_count=0, changed_count=0, duplicate_count=0, failed_count=len(errors))
            for url in urls:
                if url in skipped:
                    continue
                record = originals[url]
                if cutoff and (not record["date"] or record["date"] > cutoff):
                    continue
                identity = (record["url"], record["status"])
                if identity in seen:
                    continue
                seen.add(identity)
                keys[source].add(record["url"])
                count = web_documents.save_document(session, run, record)
                if record["error"]:
                    errors.append(record["error"])
                    counts["failed_count"] += 1
                else:
                    counts[count] += 1
            result[source] = runs.finish_run(run, counts, errors, defer=defer)
    return (result, keys) if defer else result


def discover(store: Path | None = None, *, max_searches: int, bind=engine, until=None, run_ids=None):
    if max_searches < 0:
        raise ValueError("검색 한도는 0 이상이어야 합니다.")
    store = WEB_DISCOVER_DIR if store is None else store
    key = None if until else getenv("PERPLEXITY_API_KEY")
    local_key = None if until else getenv("DATA_GO_KR_KEY")
    started_at = datetime.now(KST)
    search_log = {"started_at": started_at.isoformat(), "searches": [], "search_count": 0, "estimated_cost_usd": 0}
    defer = run_ids is not None
    if not defer:
        with Session(bind) as session, session.begin():
            run_ids = runs.start_collection(session, SOURCES, set(SOURCES) if not key else set(), until)
        if run_ids is None:
            return {source: {"status": "실행 중", "error": "이미 수집 중입니다."} for source in SOURCES}

    try:
        local_log, originals = collect_originals(store, max_searches, key, local_key, started_at, search_log, until=until)
        return save_runs(bind, run_ids, search_log, local_log, originals, until=until, defer=defer)
    except BaseException as error:
        counts = dict(new_count=0, changed_count=0, duplicate_count=0, failed_count=1)
        detail = ("웹 검색 결과와 원문 저장본이 없습니다." if isinstance(error, FileNotFoundError)
                  else f"웹 수집 중단 ({type(error).__name__})")
        with Session(bind) as session, session.begin():
            search_log["stop_reason"] = detail if isinstance(error, FileNotFoundError) else "수집 중단"
            results = {}
            for source, run_id in run_ids.items():
                run = session.get(CollectionRun, run_id)
                if source == SEARCH:
                    run.query = search_log
                results[source] = runs.finish_run(run, counts, [detail], defer=defer and isinstance(error, Exception))
        if defer and isinstance(error, Exception):
            return results, {source: set() for source in SOURCES}
        raise
