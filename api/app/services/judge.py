"""기준 시각에 확인할 수 있는 원문만으로 사건을 판정한다."""

from calendar import monthrange
from dataclasses import dataclass
from datetime import datetime
import re
from zoneinfo import ZoneInfo

from .judgment_text import describe
from .projects import AWARD, BUYER_TYPE, MONEY, VAGUE_EXPANSION, change_kind


RULE_VERSION = "2026-12-20.5"
KST = ZoneInfo("Asia/Seoul")
STAGE_ORDER = ("소식", "협약", "예산", "발주계획", "사전규격", "입찰공고", "낙찰", "계약", "설치")
PURCHASE_STAGES = {"발주계획", "사전규격", "입찰공고"}
COMPLETED = {"낙찰", "계약", "설치"}
DIRECT = re.compile(r"[체채]\s*성분|체\s*지방|체\s*수분|임피던스|인바디|inbody|(?<![A-Z])BIA(?![A-Z])|4218270501", re.I)
DXA = re.compile(r"(?<![A-Z])DE?XA(?![A-Z])|이중\s*에너지\s*X선", re.I)
BIOIMPEDANCE = re.compile(r"(?<![A-Z])BIA(?![A-Z])|임피던스|인바디|inbody|4218270501", re.I)
EXCLUDED = re.compile(r"동물\s*용|가정\s*용|소모품\s*(?:단독|전용)", re.I)
CONSUMABLE = re.compile(r"소모품|전극\s*(?:패드|티슈)|전해질\s*티슈")
NON_COMPOSITION = re.compile(r"\bBMI\b|체질량\s*지수|악력", re.I)
DECREASE = re.compile(r"축소|폐지|삭감|감액|수요\s*감소|(?:측정|평가)(?:을|를)?\s*(?:제외|중단|대체|폐지)"
                      r"|체\s*성분.{0,20}대신|(?:DXA|골밀도)(?:로|만)", re.I)
INCREASE = re.compile(r"확대|신설|신규|증설|도입|추가|개소|증액")
PROPOSAL = re.compile(r"예산\s*(?:요구|심의)|(?:예산|추경)안")
POLICY_PLAN = re.compile(r"(?:신설|확대|확산|신규|처음).{0,45}(?:계획|예정|추진|한다|된다|할\s*방침)"
                         r"|(?:계획|예정|추진).{0,45}(?:신설|확대|확산|신규|처음)", re.S)
EQUIPMENT = re.compile(r"(?:[체채]\s*성분|체\s*지방|체\s*수분|임피던스)\s*(?:분석기|측정기|장비)|인바디|inbody", re.I)
EQUIPMENT_PLAN = re.compile(r"(?:구입|구매|교체|도입|발주)(?:한다|하기로|[^.!?\n]{0,65}(?:계획|방침|예정|검토|추진))")
FINISHED_PURCHASE = re.compile(r"(?:구입|구매|도입|설치|교체)(?:를)?\s*(?:했[다으며]|완료|하였)|(?:이미|기존에)\s*설치")


SCREENING = re.compile(r"건강\s*검진")
SCREENING_CHANGE = re.compile(
    r"건강\s*검진(?:\s*(?:사업|프로그램|지원|제도|항목|대상|횟수))*(?:을|를)?\s*"
    r"(?:신설|확대|신규\s*(?:도입|시행|실시|개설)|(?:처음|새로)\s*(?:시행|실시|시작)|늘리)"
    r"|건강\s*검진[^.!?,\n]{0,30}(?:까지|으로|대상으로)\s*확대"
    r"|(?:신설(?:되는|한|된)?|신규\s*도입하는)\s*(?:학생\s*)?건강\s*검진"
)
TEST_TARGET = re.compile(r"(?:검사|검진)\s*대상(?:을|은)?[^.!?\n]{0,45}(?:까지|으로)\s*(?:확대|늘린)")
PROMISE = re.compile(r"(?:확대|신설)(?:해\s*나가|하)겠")
UNDECIDED_CHANGE = re.compile(r"(?:확대|신설)\s*(?:여부|가능성|할지|[을를]\s*검토|하지\s*않)")
SPECIFIC_TARGET = re.compile(r"학생|아동|청소년|취약계층|장애인|노인|어르신|임산부|\d+\s*(?:명|학교|개교|회)")
COMPOSITION_TEST = re.compile(r"체\s*성분\s*(?:측정|검사|분석)")
UNCONFIRMED = re.compile(r"미정|미확인|확인\s*필요|검토|여부")


def _screening_quote(doc, facts):
    if AWARD.search(doc.title):
        return None
    change = facts.get("사업 변화")
    quotes = (change.quote if change else "", doc.title)
    for quote in quotes:
        for clause in re.split(r"(?<=[.!?])\s+|\n", quote):
            text = VAGUE_EXPANSION.sub("", clause)
            if UNDECIDED_CHANGE.search(text) or PROMISE.search(text) and not SPECIFIC_TARGET.search(text):
                continue
            if SCREENING_CHANGE.search(text) or SCREENING.search(doc.title) and TEST_TARGET.search(text):
                return clause
    return None


def _screening_checks(doc, facts, plan):
    measurement = [facts[item].quote for item in ("측정 활동", "측정방식", "측정 이유") if item in facts]
    checks = []
    if (not any(DIRECT.search(text) and not UNCONFIRMED.search(text) for text in measurement)
            and not any(COMPOSITION_TEST.search(text) and not UNCONFIRMED.search(text) for text in (plan, doc.title))):
        checks.append("체성분 측정 포함 여부")
    if "예산" not in facts and not MONEY.search(plan + " " + doc.title):
        checks.append("예산")
    purchase = facts.get("장비 구매 여부")
    if not _equipment_quote(doc, facts) and (not purchase or UNCONFIRMED.search(str(purchase.value))):
        checks.append("장비 구매 여부")
    return checks


def _policy_quotes(text):
    return [quote for quote in text.splitlines() if POLICY_PLAN.search(VAGUE_EXPANSION.sub("", quote))]


def _equipment_quote(doc, facts):
    if AWARD.search(doc.title):
        return None
    change = facts.get("사업 변화")
    for quote in (change.quote if change else "", doc.title):
        for clause in re.split(r"(?<=[.!?])\s+|\n", quote):
            if EQUIPMENT.search(clause) and EQUIPMENT_PLAN.search(clause) and not FINISHED_PURCHASE.search(clause):
                return clause
    return None


@dataclass(frozen=True)
class Fact:
    value: object
    quote: str
    location: str | None


@dataclass(frozen=True)
class StageDoc:
    document_id: int
    kind: str
    number: str | None
    title: str
    visible_at: datetime
    occurred_at: datetime | None
    deadline: datetime | None
    deadline_time_known: bool
    cancelled: bool
    link_visible_at: datetime | None
    link_basis: str
    facts: dict[str, Fact]
    official: bool = False
    analysis_failed: bool = False
    api_conflicts: tuple[str, ...] = ()


@dataclass(frozen=True)
class Case:
    event_id: int
    kind: str
    scope: str | None
    org_name: str | None
    docs: tuple[StageDoc, ...]


@dataclass(frozen=True)
class Judgment:
    category: str
    result: str | None
    direction: str
    summary: str
    reason: str
    evidence: list[dict]
    products: list
    similar_cases: list
    next_actions: list[str]
    rule_version: str
    stages: list[dict]
    missing: list[str]
    document_id: int


def _chronology(doc):
    return ((doc.occurred_at or doc.visible_at).astimezone(KST), doc.visible_at.astimezone(KST),
            doc.number or "", doc.document_id)


def _stage_order(doc):
    return (STAGE_ORDER.index(doc.kind), *_chronology(doc))


def _visible_stages(case, as_of):
    latest = {}
    for doc in case.docs:
        for instant in (doc.visible_at, doc.occurred_at, doc.deadline, doc.link_visible_at):
            if instant is not None and instant.utcoffset() is None:
                raise ValueError("문서 시각에는 시간대가 필요합니다.")
        visible_at = doc.visible_at.astimezone(KST)
        if visible_at > as_of or (doc.occurred_at and doc.occurred_at > as_of):
            continue
        previous = latest.get(doc.document_id)
        if previous is None or previous.visible_at.astimezone(KST) <= visible_at:
            latest[doc.document_id] = doc
    visible = sorted(latest.values(), key=_stage_order)
    eligible = [
        doc for doc in visible
        if not doc.link_basis.startswith("후보:")
    ]
    linked = [
        doc for doc in eligible
        if doc.link_visible_at is None or doc.link_visible_at.astimezone(KST) <= as_of
    ]
    # 공개된 공식 번호가 같은 차수도 연결 근거로 쓴다.
    lead = eligible[-1] if eligible else None
    revisions = [
        doc for doc in eligible if doc is lead or (lead.number and doc.kind == lead.kind and doc.number == lead.number)
    ]
    rooted = any(doc in linked for doc in revisions)
    known_numbers = {(doc.kind, doc.number) for doc in linked if doc.number}
    confirmed = [
        doc for doc in eligible
        if doc in revisions or (rooted and (doc in linked or (doc.kind, doc.number) in known_numbers))
    ]
    anchor = lead if len(confirmed) == 1 and len(eligible) > 1 else None
    stages = [
        {
            "document_id": doc.document_id,
            "kind": doc.kind,
            "link_status": "확정" if doc in confirmed else "후보",
            "link_basis": (
                doc.link_basis if doc.link_basis.startswith("후보:") and case.kind in {"사업", "정책"}
                else "공개된 자료에서 연결을 확인하지 못했습니다." if doc not in confirmed
                else "기준 자료" if doc is anchor
                else f"공식 번호 {doc.number}가 같음" if doc not in linked
                else doc.link_basis
            ),
        }
        for doc in visible
    ]
    return confirmed, stages


def _last_waiting_day(deadline):
    year, month = divmod(deadline.year * 12 + deadline.month - 1 + 5, 12)
    month += 1
    return deadline.date().replace(year=year, month=month, day=min(deadline.day, monthrange(year, month)[1]))


def _text(facts, *keys):
    return " ".join(str(facts[key].value) for key in keys if key in facts)


def _has_value(fact):
    return (fact.value is not None and fact.value != [] and fact.value != ()
            and str(fact.value).strip() not in {"", "-", "확인 필요"}
            and fact.quote and fact.quote.strip())


def _opening_time(fact):
    if fact is None or not isinstance(fact.value, str):
        return None
    try:
        instant = datetime.fromisoformat(fact.value)
    except ValueError:
        return None
    if len(fact.value) <= 10:
        return None
    return instant.replace(tzinfo=KST) if instant.tzinfo is None else instant.astimezone(KST)


def _excluded_product(name):
    return EXCLUDED.search(name) or CONSUMABLE.search(name) or (DXA.search(name) and not BIOIMPEDANCE.search(name))


def _conflict(doc, facts, confirmed):
    if doc.kind not in PURCHASE_STAGES:
        return None
    for other in confirmed:
        if (other is doc or other.kind != doc.kind or other.occurred_at != doc.occurred_at
                or (other.number is not None and other.number == doc.number)):
            continue
        for item in ("품목", "수요기관"):
            if (item in facts and item in other.facts and other.facts[item].quote
                    and facts[item].value != other.facts[item].value):
                return other, item
        if doc.deadline and other.deadline and doc.deadline.astimezone(KST) != other.deadline.astimezone(KST):
            return other, "마감"
    return None


def _decide(case, doc, facts, conflict, completion, deadline, elapsed, opening, as_of, direct, products):
    item = _text(facts, "품목", "측정방식", "특정제품명", "측정 활동")
    change = _text(facts, "사업 변화", "측정 이유", "측정 활동")
    reduced = case.kind != "구매" and bool(DECREASE.search(change))
    institution = _text(facts, "수요기관", "발주기관")

    if doc.occurred_at is None:
        return "걸러냄", None, "source"
    if case.kind in {"사업", "정책"} and doc.kind == "소식":
        published = doc.occurred_at.astimezone(KST).date()
        year = published.year + 1
        if as_of.date() > published.replace(year=year, day=min(published.day, monthrange(year, published.month)[1])):
            return "진행 확인 안 됨", None, "news_expired"
        evidence = lambda *items: " ".join(facts[key].quote for key in items if key in facts)
        change_text = evidence("사업 변화")
        measurement = evidence("측정 활동", "측정 이유", "측정방식")
        changed = change_kind(doc.title, title=doc.title) or change_kind(change_text, title=doc.title)
        dxa_only = DXA.search(measurement) and not BIOIMPEDANCE.search(measurement)
        measures_composition = DIRECT.search(measurement) and not dxa_only
        if dxa_only and not (changed == "감소" and DIRECT.search(change_text)):
            return "걸러냄", None, "excluded"
        if not dxa_only and (case.org_name or _text(facts, "기관", "수요기관", "발주기관")) and (
                plan := _screening_quote(doc, facts)):
            if DXA.search(plan) and not BIOIMPEDANCE.search(measurement + " " + plan):
                return "걸러냄", None, "excluded"
            return "수요 가능성", "추가 확인", "screening"
        if case.kind == "정책":
            plans = _policy_quotes(change_text)
            if (changed and plans
                    and re.search(r"측정|평가|검사", " ".join([evidence("측정 활동"), *plans]))
                    and re.search(BUYER_TYPE, evidence("기관", "대상", "사업 변화", "측정 활동", "측정 이유", "사업명"))):
                return "수요 가능성", "추가 확인", "policy" if measures_composition else "policy_unconfirmed"
            if changed == "감소" and DIRECT.search(change_text + " " + measurement):
                return "수요 가능성", "추가 확인", "decline"
        elif (case.org_name or _text(facts, "기관", "수요기관")) and _equipment_quote(doc, facts):
            return "수요 가능성", "추가 확인", "equipment_plan"
        elif changed and _text(facts, "기관", "수요기관") and (
            measures_composition or changed == "감소" and DIRECT.search(change_text)
        ):
            return "수요 가능성", "추가 확인", "decline" if changed == "감소" else "demand"
        return "수요 가능성", "참고", "news_related"
    if products:
        method = _text(facts, "측정방식", "특정제품명")
        excluded = all(_excluded_product(product) for product in products) or (
            len(products) == 1 and DXA.search(method) and not BIOIMPEDANCE.search(products[0] + " " + method)
        )
    else:
        excluded = _excluded_product(item + " " + doc.title + " " + _text(facts, "측정 이유"))
    if excluded and not reduced:
        return "걸러냄", None, "excluded"
    if conflict:
        category = "구매 진행" if case.kind == "구매" else "수요 가능성"
        return category, "추가 확인", "conflict"
    if doc.kind == "입찰공고":
        if doc.cancelled:
            return "진행 확인 안 됨", None, "cancelled"
        if completion:
            return "구매 이력", None, "complete"
        if elapsed:
            return "구매 이력", None, "closed"
        if deadline is None and opening is not None and opening <= as_of:
            return "구매 이력", None, "opened"
    if doc.kind in PURCHASE_STAGES:
        if doc.kind != "입찰공고" and elapsed and as_of.date() > _last_waiting_day(deadline):
            return "진행 확인 안 됨", None, "expired"
        if case.scope == "참고" or (case.scope == "직접" and NON_COMPOSITION.search(item) and not direct):
            return "구매 진행", "참고", "related"
        if deadline is None:
            return "구매 진행", "추가 확인", "deadline"
        if doc.kind != "입찰공고" and elapsed:
            return "구매 진행", "추가 확인", "waiting"
        if case.scope != "직접" or not direct or not institution:
            return "구매 진행", "추가 확인", "incomplete"
        if PROPOSAL.search(doc.title + " " + change):
            return "구매 진행", "추가 확인", "proposal"
        return "구매 진행", "우선 대응", "open"
    if doc.kind in COMPLETED:
        return "구매 이력", None, "complete"
    agreement_plan = re.search(r"구매|구입|발주", _text(facts, "사업 변화"))
    agreement_already_with_inbody = re.search(r"인바디|inbody", doc.title, re.I)
    if (case.kind != "협약" or (agreement_plan and not agreement_already_with_inbody)) and "사업 변화" in facts and (
        _text(facts, "기관", "대상", "수요기관") or case.org_name
    ) and (DIRECT.search(_text(facts, "측정 활동", "측정 이유")) or (reduced and DIRECT.search(change))):
        return "수요 가능성", "추가 확인", "decline" if reduced else "demand"
    if case.kind in {"협약", "활용", "정책"} or case.scope in {"참고", "직접"}:
        return "수요 가능성", "참고", "related"
    return "걸러냄", None, "excluded"


def judge(case: Case, as_of: datetime) -> Judgment | None:
    if as_of.utcoffset() is None:
        raise ValueError("판정 기준 시각에는 시간대가 필요합니다.")
    as_of = as_of.astimezone(KST)
    confirmed, stages = _visible_stages(case, as_of)
    if not confirmed:
        return None

    bid = next((doc for doc in reversed(confirmed) if doc.kind == "입찰공고"), None)
    closed = [doc for doc in confirmed if doc.kind in COMPLETED and doc.occurred_at
              and (bid is None or _chronology(doc)[0] >= _chronology(bid)[0])]
    completion = max(closed, key=_chronology, default=None)
    news = case.kind in {"사업", "정책"} and all(doc.kind == "소식" for doc in confirmed)
    doc = (min(confirmed, key=lambda doc: (not doc.official, _chronology(doc))) if news
           else bid or completion or confirmed[-1])
    facts = {item: fact for item, fact in doc.facts.items() if _has_value(fact)}
    news_change = facts.get("사업 변화") if news else None
    origins = dict.fromkeys(facts, doc)
    earlier = sorted((stage for stage in confirmed if STAGE_ORDER.index(stage.kind) < STAGE_ORDER.index(doc.kind)
                      and _chronology(stage)[0] <= _chronology(doc)[0]), key=_chronology, reverse=True)
    for stage in earlier:
        for item, fact in stage.facts.items():
            if item not in facts and item not in {"발주 예정", "의견 마감", "입찰 마감", "개찰"} and _has_value(fact):
                facts[item] = fact
                origins[item] = stage
    deadline = doc.deadline.astimezone(KST) if doc.deadline else None
    elapsed = deadline is not None and (
        deadline <= as_of if doc.deadline_time_known and doc.kind != "발주계획"
        else deadline.date() < as_of.date()
    )
    opening = _opening_time(facts.get("개찰"))
    conflict = _conflict(doc, {item: fact for item, fact in facts.items() if origins[item] is doc}, confirmed)
    product_fact = facts.get("품목")
    products = []
    if product_fact:
        values = product_fact.value if isinstance(product_fact.value, (tuple, list)) else [product_fact.value]
        products = [name for value in values for name in re.split(r"\s+및\s+", str(value))]
    eligible_products = [name for name in products if not _excluded_product(name)]
    composition_products = [name for name in eligible_products if DIRECT.search(name)]
    direct = bool(eligible_products) and bool(
        composition_products or DIRECT.search(_text(facts, "측정방식", "특정제품명"))
        or DIRECT.search(product_fact.quote)
    )
    category, result, reason_code = _decide(
        case, doc, facts, conflict, completion, deadline, elapsed, opening, as_of, direct, products,
    )
    screening_checks = []
    if reason_code == "screening":
        quote = _screening_quote(doc, facts)
        screening_checks = _screening_checks(doc, facts, quote)
        facts["사업 변화"] = Fact(quote, quote, "제목" if quote == doc.title else "본문")
        origins["사업 변화"] = doc
    elif reason_code in {"policy", "policy_unconfirmed"}:
        plan = facts["사업 변화"]
        quotes = _policy_quotes(plan.quote)
        selected = "\n".join(quote for quote in quotes if re.search(r"측정|평가|검사", quote)) or "\n".join(quotes)
        facts["사업 변화"] = Fact(selected, selected, plan.location)
    elif reason_code == "equipment_plan":
        quote = _equipment_quote(doc, facts)
        facts["사업 변화"] = Fact(quote, quote, "제목" if quote == doc.title else "본문")
        origins["사업 변화"] = doc
    change = _text(facts, "사업 변화")
    direction = "모름"
    if reason_code == "decline":
        direction = "감소"
    elif (reason_code in {"open", "policy", "policy_unconfirmed", "equipment_plan", "screening"} or
          reason_code == "demand" and (news or INCREASE.search(change))):
        direction = "증가"
    summary, reason, evidence, next_actions, missing = describe(
        doc, facts, origins, deadline, elapsed, opening, as_of, result, reason_code,
        direct and case.scope == "직접", composition_products,
        conflict if reason_code == "conflict" else None,
        completion if reason_code == "complete" else None,
        screening_checks=screening_checks, news=news, news_change=news_change,
    )
    if doc.api_conflicts:
        reason += f" AI 추출과 다른 {'·'.join(doc.api_conflicts)} 값은 나라장터 API 응답을 적용했습니다."
    if any(stage.analysis_failed for stage in confirmed):
        reason += " AI 분석 실패. 확인된 원문 근거로 판정했습니다."
    return Judgment(category, result, direction, summary, reason, evidence, [], [],
                    next_actions, RULE_VERSION, stages, missing, doc.document_id)
