from dataclasses import dataclass
from decimal import Decimal
import re
from urllib.parse import urlsplit

from app.repositories import documents, events
from app.services.extraction import is_minutes


AWARD = re.compile(r"표창|수상|우수\s*(?:기관|사례|사업).{0,12}선정|성과\s*(?:발표|보고|홍보)|시상|장관상")
CONTINUATION = re.compile(r"(?:[2-9]|\d{2,})\s*기(?![가-힣\d])|마무리|종료|종강|수료")
FACILITY = r"센터|시설|관|지소|보건소|병원|의원"
OPENING = (r"(?<![\d가-힣])개소|개원|개관|문을\s*열(?:고|었|어)|"
           rf"(?:{FACILITY}).{{0,35}}운영(?:을)?\s*시작|조성한.{{0,35}}(?:{FACILITY}).{{0,6}}운영")
LAUNCH = (r"신설|신규\s*(?:개설|도입|운영|사업|프로그램|지원)|처음\s*(?:시행|도입)|새롭게\s*(?:시행|도입)"
          r"|프로그램.{0,12}운영(?:을)?\s*시작|이번\s*시범\s*운영")
EXPANSION = r"확대|확산|증설"
VAGUE_EXPANSION = re.compile(r"선택권(?:을|의)?\s*확대|확대해.{0,75}(?:가겠|되겠|힘쓰겠)")
PAST_OPENING = re.compile(r"지난\s*(?:\d{1,2}\s*월|해).{0,18}문을\s*열.{0,75}(?:제공|운영)하고\s*있")
CHANGE = (
    ("감소", r"축소|폐지|삭감|감액|수요\s*감소|(?:측정|평가)(?:을|를)?\s*(?:제외|중단|대체)|체\s*성분.{0,20}대신"),
    ("선정", r"선정"),
    ("개소", OPENING),
    ("교체", r"교체"),
    ("신설·확대", LAUNCH + "|" + EXPANSION),
)
YEAR = re.compile(r"(?:19|20)\d{2}\s*년")
PROGRAM = re.compile(r"[‘'「『“\"]([^’'」』”\"]{4,100}(?:사업|프로그램|정책|계획|제도))[’'」』”\"]")
MINISTRY = re.compile(r"(?:[가-힣]{2,}(?:부|처|청|위원회)|정부)")
BUYER_TYPE = r"보건소|건강생활지원센터|보건지소|보건진료소|의료기관|검진기관|병원|의원|학교|복지관|체육센터"
NATIONAL = re.compile(r"전국|국가|범정부|모든\s*(?:" + BUYER_TYPE + ")")
SITE_TITLE = re.compile(r"^\|?\s*(?:시정뉴스|생생부천|빛을 품은 광명시|[^ ]+ 홈페이지|[^ ]+교육지원청|중앙사회서비스원)$"
                        r"|의 상세보기\s*<")
HEADING_MARKER = re.compile(r"^(?:작성일|발행일|등록일|등록자|공지사항 게시판|이달의 주요 소식 게시물)")
ARTICLE_FOOTER = re.compile(r"(?m)^(?:다른\s*기사\s*보기\s*$|저작권자\s*©)")
PEOPLE = re.compile(r"(?<![\d,])([\d,]+)\s*(?:명|인)(?:을|를)?\s*(?:대상|모집|참여)|"
                    r"(?:대상(?:자|인원)?|참여\s*인원)\s*[:：]?\s*([\d,]+)\s*(?:명|인)")
MONTHS = re.compile(r"(\d{1,2})\s*월\s*(?:부터|[~∼～–-])\s*(\d{1,2})\s*월")
TERM = re.compile(r"(\d+)\s*(개월|주간|주|년간)\s*(?:동안|간|운영|시행|진행|프로그램|$)")
MONEY = re.compile(r"(?:사업비|예산|총액)\s*[:：]?\s*((?:\d[\d,.]*\s*(?:억|만|천)?\s*)+)원")


def compact(text):
    return "".join(text.split())


def article_body(doc):
    body = doc.body or ""
    if doc.source_type in {"언론", "그 밖"}:
        return ARTICLE_FOOTER.split(body, maxsplit=1)[0]
    return body


def project_title(doc):
    title = doc.title or ""
    if not SITE_TITLE.search(title):
        return title
    paragraphs = article_body(doc).split("\n\n")
    for index, paragraph in enumerate(paragraphs[:20]):
        heading = paragraph.strip().strip("<> ").strip()
        if not 8 <= len(heading) <= 130 or "\n" in heading:
            continue
        repeated = heading == paragraph and paragraphs.count(paragraph) > 1
        dated = index + 1 < len(paragraphs) and HEADING_MARKER.match(paragraphs[index + 1])
        after_label = index > 0 and paragraphs[index - 1].endswith("상세보기 테이블")
        if repeated or dated or after_label or paragraph.startswith("< "):
            return heading
    return ""


def change_kind(text, *, title=""):
    if AWARD.search(title or text):
        return None
    text = re.sub(r"\d[\d,]*\s*개소", "", VAGUE_EXPANSION.sub("", text))
    return next((kind for kind, pattern in CHANGE
                 if (kind != "신설·확대" or not CONTINUATION.search(title + " " + text))
                 and (kind != "개소" or not PAST_OPENING.search(text))
                 and re.search(pattern, text)), None)


def _facts(rows, item):
    return [str(row["값"]) for row in rows if row.get("구분") == "사실" and row["항목"] == item]


def _sentence(text, name):
    pieces = re.split(r"(?<=[.!?])\s+|\n\n", text)
    target = compact(name)
    for start, part in enumerate(pieces):
        if target in compact(part):
            return part.strip()
        if (start + 1 < len(pieces) and target not in compact(pieces[start + 1])
                and target in compact(part + pieces[start + 1])):
            return (part + "\n\n" + pieces[start + 1]).strip()
    return ""


def _constraints(text, rows):
    people = {int((left or right).replace(",", "")) for left, right in PEOPLE.findall(text)}
    months = {(int(start), int(end)) for start, end in MONTHS.findall(text)}
    periods = {(int(number), unit.removesuffix("간")) for number, unit in TERM.findall(text)}
    amounts = set()
    for money in MONEY.findall(text + "\n" + "\n".join(f"예산 {value}" for value in _facts(rows, "예산"))):
        chunks = re.findall(r"(\d[\d,.]*)\s*(억|만|천)?", money)
        units = {"억": 100000000, "만": 10000, "천": 1000, "": 1}
        amounts.add(sum(Decimal(number.replace(",", "")) * units[unit] for number, unit in chunks))
    return people, months, periods, amounts


@dataclass(frozen=True)
class News:
    kind: str
    org: str
    name: str
    change: str | None
    basis: str
    constraints: tuple


def identify(doc, rows):
    title = project_title(doc)
    body = article_body(doc)
    original = title + "\n\n" + body
    original_compact = compact(original)
    rows = [row for row in rows if compact(row.get("근거", "")) in original_compact]
    actors = list(dict.fromkeys((*_facts(rows, "기관"), *_facts(rows, "수요기관"))))
    actor = next((value for value in actors if not re.search(r"[,·]|\s및\s", value)
                  and _sentence(original, value)), "")
    publisher = (doc.raw or {}).get("publisher") or ""
    central = next((value for value in (publisher, actor) if MINISTRY.fullmatch(value)
                    and re.search(re.escape(value) + r"(?:\([^\n)]*\))?(?:는|은|이|가|에서)", body)), "")
    if not central and re.match(r"정부(?:는|가)\s", body) and doc.source_type == "정책 자료":
        central = "정부"
    if central and NATIONAL.search(original) and re.search(BUYER_TYPE, original):
        # 개별 기관의 선정·운영 소식은 부처를 언급해도 시행기관의 사업이다.
        if not actor or actor == central or re.fullmatch(BUYER_TYPE, actor) or (
                doc.source_type == "정책 자료" and publisher == central and not title.startswith(actor)):
            actor = central
            kind = "정책"
        else:
            kind = "사업"
    else:
        kind = "사업"
    changes = [row["근거"] for row in rows if row.get("구분") == "사실" and row["항목"] == "사업 변화"]
    change = change_kind(title, title=title) or next(
        (action for quote in changes if (action := change_kind(quote, title=title))), None)
    names = (*_facts(rows, "사업명"), *PROGRAM.findall(original))
    name = next((value for value in names if YEAR.search(value) and _sentence(original, value)), "")
    if not name:
        name = next((value for value in names if _sentence(original, value)), "")
    return News(kind, actor, name, change, _sentence(original, name) if name else "", _constraints(original, rows))


def link_conditions(left, right):
    return (
        bool(left.org and compact(left.org) == compact(right.org)),
        bool(left.basis and right.basis and YEAR.search(left.name) and compact(left.name) == compact(right.name)),
        bool(left.change and left.change == right.change),
        all(not a or not b or a == b for a, b in zip(left.constraints, right.constraints)),
    )


def _similar(left, right):
    def name(news):
        return compact(YEAR.sub("", news.name)).replace("시범", "")

    one, two = name(left), name(right)
    org, official_name, change, details = link_conditions(left, right)
    return bool(org and one and two and (one in two or two in one) and details
                and (change or not left.change or not right.change)
                and (official_name or not (YEAR.search(left.name) and YEAR.search(right.name))))


def is_official(doc, org):
    host = urlsplit(doc.url or "").hostname or ""
    publisher = (doc.raw or {}).get("publisher") or ""
    if host.removeprefix("www.") == "korea.kr":
        return bool(org and org == publisher and doc.source_type == "정책 자료")
    return bool(org and host.endswith(".go.kr") and (
        org == publisher or (doc.source_type in {"지자체·공공기관", "정책 자료"} and (
            org in project_title(doc) or org in (doc.body or "")[:180]
        ))
    ))


def build_projects(session, as_of):
    sources = events.web_news(session, as_of)
    extracted = documents.document_extractions(session, {doc.id for doc, _ in sources})
    groups = {}
    pending = []
    for doc, event_id in sources:
        if doc.id not in extracted or is_minutes(doc):
            continue
        data = identify(doc, extracted[doc.id])
        if event_id is not None:
            groups.setdefault(event_id, []).append((doc, data))
        else:
            pending.append((doc, data))
    for doc, data in pending:
        matches = [event_id for event_id, group in groups.items()
                   if all(data.kind == previous.kind and all(link_conditions(data, previous))
                          for _, previous in group)]
        event_id = matches[0] if len(matches) == 1 else events.save_news(
            session, data.kind, project_title(doc) or doc.url, data.org or None)
        events.save_stage(session, event_id, "소식", doc, "확정", data.basis or "기준 자료")
        groups.setdefault(event_id, []).append((doc, data))
    candidates = set()
    for event_id, group in groups.items():
        for other_id, others in groups.items():
            if other_id == event_id:
                continue
            for doc, candidate in others:
                if any(data.kind == candidate.kind and _similar(data, candidate) for _, data in group):
                    candidates.add((event_id, doc.id))
                    events.save_stage(session, event_id, "소식", doc, "후보", "후보: 같은 사업일 수 있는 소식")
    events.remove_stale_news_candidates(session, {doc.id for doc, _ in sources}, candidates)
