"""웹 사례 원본을 로컬에 보관하고 공개용 근거 목록을 만든다."""

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import hashlib
from html.parser import HTMLParser
from io import BytesIO
import json
from pathlib import Path
import re
from threading import Lock
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data/processed"
LOCAL = ROOT / "data/local/web"
OUTPUT = PROCESSED / "web-sources.json"
AGENT = "signal-research/0.1"
CONTACT = re.compile(
    r"[\w.+%-]+@[\w.-]+\.[a-zA-Z]{2,}|"
    r"(?<![A-Za-z0-9_])(?:\+82[ .-]*\(?0?|\(?0)"
    r"(?:2|[3-6][1-5]|1[016789]|[678]0|50[2-8])[ .)-]*\d{3,4}[ .-]*\d{4}(?![\d-])|"
    r"(?<!\d)1[568]\d{2}[- ]\d{4}(?!\d)"
)
BYLINE = re.compile(
    r"(?:담당자\s*[:：]?\s*[가-힣]{2,4}|"
    r"문의\s*[:：]?\s*(?:[가-힣]+(?:과|팀|부|실)\s+)?[가-힣]{2,4}|"
    r"(?:^|[\s=\[(])(?:[가-힣]{2,4}\s*기자|기자\s*[:：]\s*[가-힣]{2,4})(?:\W|$)|"
    r"(?:담당|작성자|취재|글|사진)\s*[:：]\s*[가-힣]{2,4})"
)
BYLINE_PREFIX = re.compile(
    r"^(?:[\[(][^\])]*?[가-힣]{2,4}\s*기자[\])]\s*=?\s*|"
    r"(?:\[[^\]]+\]|\([^()]+\))?\s*[가-힣]{2,4}\s*기자\s*=\s*)"
)
DATE = re.compile(r"(?<!\d)(\d{4})\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})(?!\d)")
DATE_LABEL = re.compile(r"(?:최초\s*입력|입력|승인|(?:기사\s*)?등록(?:일자?)?|작성일|발행일|게시일|일\s*시)\s*[:：]?\s*")
PRESS_DATE_LABEL = re.compile(r"보도\s*시점\s*[:：]?\s*")
SENTENCE = re.compile(r"(?<=[.!?。！？])\s+")


def normalized(value):
    return " ".join(value.split())


def redact(value):
    return CONTACT.sub("[가림]", value)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                         encoding="utf-8", newline="\n")
    temporary.replace(path)


def sources():
    refs = defaultdict(list)

    def add(label, source):
        url = source.get("원문")
        if not url:
            return
        host = urlsplit(url).hostname or ""
        if host == "g2b.go.kr" or host.endswith(".g2b.go.kr"):
            return
        evidence = source.get("근거") or []
        refs[url].append((label, source.get("날짜"), evidence if isinstance(evidence, list) else [evidence]))

    cases = read_json(PROCESSED / "agreement-cases.json")
    for case in cases["자료"]:
        for field in ("확인한_소식", "먼저_나온_소식", "이후_소식"):
            add(f"{case['번호']} {field}", case[field] or {})
    for event in read_json(PROCESSED / "purchase-events.json")["자료"]:
        for index, stage in enumerate(event["단계"], 1):
            add(f"{event['번호']} 단계[{index}] {stage['단계']}", stage)
    for usage in read_json(PROCESSED / "usage-evidence.json")["자료"]:
        add(f"{usage['번호']} 원문", usage)
    return cases["기준일"], refs


def paths(url):
    stem = hashlib.sha1(url.encode()).hexdigest()[:16]
    return tuple(LOCAL / f"{stem}.{extension}" for extension in ("html", "txt", "json"))


def source_type(url):
    host = urlsplit(url).hostname or ""
    if host == "inbody.com" or host.endswith(".inbody.com"):
        return "인바디 홈페이지"
    if re.search(r"(?:council|assembly|clik|minutes|counc)", host) or re.search(r"/(?:minutes|record)/", url):
        return "의회 회의록"
    if host.endswith((".go.kr", ".ac.kr")) or host in {"www.seo.incheon.kr", "cms.wfmc.kr", "buansilver.or.kr"}:
        return "지자체·공공기관"
    if host == "www.aptville.com":
        return "그 밖"
    if (host in {"www.hcnews.or.kr", "abilive.kr", "www.seouland.com", "www.bupyeongpost.com"}
            or re.search(r"news|article|/view/|/view\.|/read|/articleView", url, re.I)):
        return "언론"
    return "그 밖"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class FetchError(Exception):
    def __init__(self, status, reason):
        self.status = status
        self.reason = reason


def robots_rules(body):
    groups = []
    agents, rules = [], []
    in_rules = False
    for line in body.decode("utf-8-sig", errors="replace").splitlines():
        key, _, value = line.split("#", 1)[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "user-agent":
            if in_rules:
                groups.append((agents, rules))
                agents, rules = [], []
                in_rules = False
            agents.append(value.lower())
        elif key in {"allow", "disallow"} and agents:
            in_rules = True
            if value:
                rules.append((value, key == "allow"))
    groups.append((agents, rules))
    specific = [rule for agents, rules in groups if "signal-research" in agents or AGENT in agents for rule in rules]
    if any("signal-research" in agents or AGENT in agents for agents, _ in groups):
        return specific
    return [rule for agents, rules in groups if "*" in agents for rule in rules]


def permits(rules, url):
    parts = urlsplit(url)
    target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    matches = []
    for pattern, allow in rules:
        expression = ".*".join(map(re.escape, pattern.rstrip("$").split("*")))
        if re.match(expression + ("$" if pattern.endswith("$") else ""), target):
            matches.append((len(pattern.replace("*", "").rstrip("$")), allow))
    return max(matches, default=(0, True))[1]


class Fetcher:
    def __init__(self):
        self.guard = Lock()
        self.host_locks = defaultdict(Lock)
        self.last_request = defaultdict(float)
        self.robots = {}

    def request(self, url):
        host = urlsplit(url).hostname
        with self.guard:
            lock = self.host_locks[host]
        with lock:
            for attempt in range(2):
                time.sleep(max(0, 2 - (time.monotonic() - self.last_request[host])))
                try:
                    request = Request(url, headers={"User-Agent": AGENT})
                    with build_opener(NoRedirect()).open(request, timeout=30) as response:
                        return response.read(), response.headers, None
                except HTTPError as error:
                    with error:
                        if error.code in {301, 302, 303, 307, 308} and error.headers.get("Location"):
                            return b"", error.headers, urljoin(url, error.headers["Location"])
                        if error.code in {404, 410}:
                            raise FetchError("없는 페이지", f"HTTP {error.code}") from None
                        if error.code in {401, 403, 407, 429, 451}:
                            raise FetchError("차단", f"HTTP {error.code}") from None
                        if attempt or error.code < 500:
                            raise FetchError("실패", f"HTTP {error.code}") from None
                except (URLError, OSError, ValueError) as error:
                    if attempt:
                        reason = getattr(error, "reason", error)
                        raise FetchError("실패", f"접속 오류({type(reason).__name__})") from None
                finally:
                    self.last_request[host] = time.monotonic()

    def check_robots(self, url):
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        with self.guard:
            entry = self.robots.setdefault(origin, [Lock(), None])
        with entry[0]:
            if entry[1] is None:
                try:
                    body, _, _ = self.follow(origin + "/robots.txt", check=False)
                    entry[1] = robots_rules(body)
                except FetchError as error:
                    entry[1] = [] if error.status == "없는 페이지" else error
            rules = entry[1]
        if isinstance(rules, FetchError):
            raise FetchError(rules.status, f"robots.txt 확인 불가 ({rules.reason})")
        if not permits(rules, url):
            raise FetchError("robots 금지", "robots.txt에서 경로를 금지함")

    def follow(self, url, check=True):
        for _ in range(6):
            parts = urlsplit(url)
            if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username:
                raise FetchError("실패", "지원하지 않는 주소")
            if check:
                if re.search(r"(?:^|/)(?:login|signin|captcha)(?:[/.]|$)", parts.path, re.I):
                    raise FetchError("차단", "로그인 또는 캡차 주소로 이동함")
                self.check_robots(url)
            body, headers, redirect = self.request(url)
            if not redirect:
                return body, headers, url
            url = redirect
        raise FetchError("실패", "리디렉션 한도 초과")


def decode_html(body, charset):
    declared = re.search(rb"<meta\b[^>]*charset\s*=\s*['\"]?([\w-]+)", body[:16384], re.I)
    for encoding in (charset, declared[1].decode("ascii") if declared else None, "utf-8-sig", "cp949"):
        if encoding:
            try:
                return body.decode("cp949" if encoding.lower() in {"euc-kr", "ks_c_5601-1987"} else encoding)
            except (UnicodeError, LookupError):
                pass
    return body.decode("utf-8", errors="replace")


class Page(HTMLParser):
    BLOCKS = set("p div section article main h1 h2 h3 h4 h5 h6 li ul ol tr td blockquote br hr dt dd".split())
    VOID = set("area base br col embed hr img input link meta param source track wbr".split())
    EXCLUDED = set("script style noscript template svg nav footer header aside iframe button select textarea".split())

    def __init__(self, structured_body=False):
        super().__init__()
        self.structured_body = structured_body
        self.stack = []
        self.paragraphs = []
        self.parts = []
        self.meta = {}
        self.title = ""
        self.heading = ""
        self.stream_sections = set()

    def flush(self):
        paragraph = normalized("".join(self.parts))
        if paragraph:
            self.paragraphs.append((paragraph, max((score for _, _, score in self.stack), default=0)))
        self.parts.clear()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        element_id = attrs.get("id") or ""
        # 스트리밍 HTML의 자리표시자와 본문 조각은 스크립트를 실행하지 않고 읽는다.
        if tag == "template" and element_id.startswith(("B:", "P:")):
            self.stream_sections.add("S:" + element_id[2:])
        if tag == "meta":
            key = attrs.get("property") or attrs.get("name") or attrs.get("itemprop")
            if key and attrs.get("content"):
                self.meta.setdefault(key.lower(), attrs["content"])
        if tag == "time" and attrs.get("datetime"):
            self.meta.setdefault("time", attrs["datetime"])
        if tag in self.BLOCKS:
            self.flush()
        if tag in self.VOID:
            return
        label = " ".join(attrs.get(key) or "" for key in ("id", "class", "itemprop"))
        hidden = (tag in self.EXCLUDED
                  or ("hidden" in attrs and element_id not in self.stream_sections)
                  or attrs.get("aria-hidden") == "true"
                  or (tag not in {"html", "body", "main", "form"} and re.search(
                      r"(?:^|[\s_-])(?:advert(?:isement)?|ads|banner|sidebar|related|comments|navigation)(?:$|[\s_-])", label, re.I)))
        score = 0
        if tag == "main" or re.search(r"\b(?:main[-_]content|content[-_]body|bbs[-_]view)\b", label, re.I):
            score = 1
        if tag == "article":
            score = 2
        if re.search(r"article[-_]?(?:view[-_]?)?(?:body|content)|articlebody|news[-_]?(?:body|content)|view[-_]?(?:con|content|body)|minutes[-_]?body|^article-view-content-div$", label, re.I):
            score = 3
        if self.structured_body and (attrs.get("itemprop") or "").lower() == "articlebody" and tag not in self.EXCLUDED:
            hidden = False
            score = 4
        self.stack.append((tag, hidden, score))

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                if tag in self.BLOCKS:
                    self.flush()
                del self.stack[index:]
                return

    def handle_data(self, data):
        tags = {tag for tag, _, _ in self.stack}
        if "title" in tags:
            self.title += data
        stack = self.stack
        if self.structured_body:
            body_index = next((index for index, (_, _, score) in enumerate(stack) if score == 4), None)
            if body_index is None:
                return
            stack = stack[body_index:]
        if any(hidden for _, hidden, _ in stack) or ("head" in tags and not self.structured_body):
            return
        if "h1" in tags and not self.heading:
            self.heading = normalized(data)
        self.parts.append(data)


def clean_sentences(paragraph):
    sentences = map(lambda sentence: BYLINE_PREFIX.sub("", sentence), SENTENCE.split(paragraph))
    return [redact(sentence) for sentence in sentences
            if sentence and not BYLINE.search(sentence)]


def date_from(value):
    value = value.strip()
    try:
        instant = datetime.fromisoformat(value[:-1] + "Z" if value.endswith("z") else value)
    except ValueError:
        try:
            instant = parsedate_to_datetime(value)
        except (TypeError, ValueError, OverflowError):
            instant = None
    if instant is not None and instant.utcoffset() is not None:
        return instant.astimezone(timezone(timedelta(hours=9))).date().isoformat()
    match = DATE.search(value)
    if match:
        year, month, day = map(int, match.groups())
        if 1 <= month <= 12 and 1 <= day <= 31:
            return f"{year:04}-{month:02}-{day:02}"
    return None


def extract(body, headers, url, refs, *, publication_only=False):
    if body.startswith(b"%PDF-") or headers.get_content_type() == "application/pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            raise FetchError("PDF 미처리", "pypdf가 설치되어 있지 않음") from None
        try:
            reader = PdfReader(BytesIO(body))
            paragraphs = [normalized(line) for page in reader.pages
                          for line in page.extract_text().split("\n") if line.strip()]
        except Exception:
            raise FetchError("PDF 미처리", "PDF 본문을 읽을 수 없음") from None
        if publication_only:
            date = next((parsed for text in paragraphs[:20]
                         if (marker := PRESS_DATE_LABEL.match(text) or DATE_LABEL.match(text)) and
                         (parsed := date_from(text[marker.end():]))), None)
            return paragraphs, "", "", date
        return paragraphs, "", "", None

    html = decode_html(body, headers.get_content_charset())
    page = Page()
    page.feed(html)
    page.close()
    page.flush()
    all_text = " ".join(text for text, _ in page.paragraphs)
    title = page.meta.get("og:title") or page.heading or page.title
    if re.search(r"access denied|just a moment|attention required|request blocked|captcha|접근 차단|접속이 제한|로그인이 필요", title, re.I) or re.search(
        r"verify (?:that )?you are (?:a )?human|checking your browser|로그인 후 이용(?:해 주세요|하실 수)|자동입력 방지문자를 입력", all_text[:1200], re.I
    ):
        raise FetchError("차단", "로그인, 캡차 또는 자동 접근 차단 안내")
    if re.search(r"page not found|404 not found|페이지를 찾을 수 없|존재하지 않는 게시", title + " " + all_text[:300], re.I):
        raise FetchError("없는 페이지", "본문에 없는 페이지 안내가 표시됨")
    # 범용 본문 표식이 없거나 근거가 그 밖에 있으면 보이는 문단을 사용한다.
    evidence = [normalized(value) for _, _, values in refs for value in values if value.strip()]
    expected_matches = sum(value in all_text for value in evidence)
    if (not all_text or expected_matches < len(evidence)) and re.search(
        r"\bitemprop\s*=\s*['\"]articleBody\b", html, re.I
    ):
        structured = Page(structured_body=True)
        structured.feed(html)
        structured.close()
        structured.flush()
        structured_text = " ".join(text for text, _ in structured.paragraphs)
        if structured_text and (not all_text or any(value in structured_text and value not in all_text for value in evidence)):
            page.paragraphs = structured.paragraphs + page.paragraphs
            all_text = " ".join(text for text, _ in page.paragraphs)
            expected_matches = sum(value in all_text for value in evidence)
    if not all_text:
        raise FetchError("실패", "HTML에서 읽을 수 있는 본문이 없음")
    for minimum in (4, 3, 2, 1, 0):
        paragraphs = [text for text, score in page.paragraphs if score >= minimum]
        candidate = " ".join(paragraphs)
        if paragraphs and (minimum == 0 or (sum(value in candidate for value in evidence) == expected_matches
                                           and (expected_matches or len(candidate) >= 200))):
            break
    # 메타 태그에 한국 시각을 UTC(Z)로 잘못 적는 사이트가 있어 +09:00이 명시된 구조화 데이터를 먼저 쓴다.
    korean = re.search(r'"datePublished"\s*:\s*"([^"]+\+09:?00)"', html)
    date = next((parsed for value in (korean[1] if korean else "", *(page.meta.get(key, "") for key in (
        "article:published_time", "datepublished", "pubdate", "date"))) if (parsed := date_from(value))), None)
    if not date:
        for index, (text, _) in enumerate(page.paragraphs):
            marker = DATE_LABEL.match(text.lstrip("-· "))
            if not marker:
                continue
            tail = marker.string[marker.end():]
            next_text = page.paragraphs[index + 1][0] if index + 1 < len(page.paragraphs) else ""
            candidate = tail or next_text
            if DATE.match(candidate):
                date = date_from(candidate)
                break
    if not date and not publication_only:
        date = date_from(page.meta.get("time", ""))
    return paragraphs, title, page.meta.get("og:site_name") or urlsplit(url).hostname, date


def fetch_one(fetcher, url, refs):
    raw, body_file, metadata = paths(url)
    if metadata.exists():
        previous = read_json(metadata)["상태"]
        if previous != "실패" and (previous != "가져옴" or (raw.exists() and body_file.exists())):
            return
    result = {}
    try:
        body, headers, final_url = fetcher.follow(url)
        raw.write_bytes(body)
        result = save_body(body, headers, final_url, refs, body_file)
    except FetchError as error:
        result = {"상태": error.status, "이유": error.reason}
    write_json(metadata, result)
    print(f"{metadata.stem} {result['상태']}", flush=True)


def save_body(body, headers, url, refs, body_file):
    paragraphs, title, publisher, date = extract(body, headers, url, refs)
    body_text = " ".join(paragraphs)
    matches = [hashlib.sha256(value.encode()).hexdigest()
               for _, _, values in refs for value in values
               if normalized(value) and normalized(value) in body_text]
    clean = [" ".join(clean_sentences(paragraph)) for paragraph in paragraphs]
    body_file.write_text("\n\n".join(filter(None, clean)) + "\n", encoding="utf-8", newline="\n")
    return {"상태": "가져옴", "제목": redact(normalized(title)) if not BYLINE.search(title) else "",
            "발행처": redact(normalized(publisher)) if not BYLINE.search(publisher) else "",
            "발표일": date, "원문_일치": matches}


def related(paragraphs, evidence, minutes):
    for index, paragraph in enumerate(paragraphs):
        if evidence.split()[0] not in paragraph:
            continue
        block = paragraphs[index:index + 2] if minutes else paragraphs[max(0, index - 1):index + 3]
        sentences = [sentence for item in block for sentence in SENTENCE.split(item)]
        joined = " ".join(sentences)
        start = joined.find(evidence)
        if start < 0:
            continue
        position = 0
        hit = 0
        for hit, sentence in enumerate(sentences):
            position += len(sentence) + 1
            if position > start:
                break
        focus = sentences[hit]
        if len(focus.split()) > 25 or evidence not in focus:
            return [" ".join(evidence.split()[:25])]
        before = sentences[max(0, hit - 2):hit]
        after = sentences[hit + 1:hit + 3]
        while len(" ".join(before + [focus] + after).split()) > 25:
            if after:
                after.pop()
            else:
                before.pop(0)
        return before + [focus] + after
    return []


def build(basis, refs):
    rows = []
    for url, uses in refs.items():
        _, body_file, metadata = paths(url)
        saved = read_json(metadata) if metadata.exists() else {}
        paragraphs = body_file.read_text(encoding="utf-8").strip().split("\n\n") if body_file.exists() else []
        status = saved.get("상태", "실패")
        notes = []
        if status == "가져옴" and not body_file.exists():
            status = "실패"
        if status != "가져옴":
            notes.append(saved.get("이유", "로컬에 저장된 본문이 없음"))
        date = saved.get("발표일")
        for label, old_date, _ in uses:
            if date and old_date and date != old_date:
                notes.append(f"{label} 기존 {old_date}, 원문 {date}")
        kind = source_type(url)
        matches = []
        excerpts = []
        original_matches = set(saved.get("원문_일치", []))
        body_text = " ".join(paragraphs)
        for label, _, evidence in uses:
            for value in evidence:
                safe = redact(normalized(value))
                found = (hashlib.sha256(value.encode()).hexdigest() in original_matches
                         or bool(normalized(value) and normalized(value) in body_text))
                matches.append({"쓰인_곳": label, "근거": safe if not BYLINE.search(safe) else "[가림]",
                                "일치": status == "가져옴" and found})
                if found and safe and not BYLINE.search(safe):
                    for sentence in related(paragraphs, safe, kind == "의회 회의록"):
                        if (sentence not in excerpts and len(excerpts) < 5
                                and len(" ".join(excerpts + [sentence]).split()) <= 25):
                            excerpts.append(sentence)
        rows.append({
            "url": url, "쓰인_곳": [label for label, _, _ in uses], "상태": status,
            "제목": saved.get("제목", ""), "발행처": saved.get("발행처", ""), "발표일": date,
            "본문_글자수": len("\n\n".join(paragraphs)),
            "본문_파일": body_file.relative_to(ROOT).as_posix() if status == "가져옴" else None,
            "근거_일치": matches, "관련문단": excerpts,
            "출처유형": kind, "주의": notes,
        })
    write_json(OUTPUT, {"기준일": basis, "설명": "웹 사례 원문 링크와 공개용 근거 주변 문장. 전체 본문은 로컬에 보관한다.",
                        "건수": len(rows), "자료": rows})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("fetch", "build"))
    args = parser.parse_args()
    basis, refs = sources()
    if args.command == "fetch":
        LOCAL.mkdir(parents=True, exist_ok=True)
        fetcher = Fetcher()
        groups = defaultdict(list)
        for url in refs:
            groups[urlsplit(url).hostname].append(url)

        def fetch_group(urls):
            for url in urls:
                fetch_one(fetcher, url, refs[url])

        with ThreadPoolExecutor(max_workers=12) as executor:
            list(executor.map(fetch_group, groups.values()))
    else:
        build(basis, refs)


if __name__ == "__main__":
    main()
