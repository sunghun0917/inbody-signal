"""기준 시각에 확인할 수 있는 원문만으로 사건을 판정한다."""

from calendar import monthrange
from dataclasses import dataclass
from datetime import datetime
import re
from zoneinfo import ZoneInfo

from .judgment_text import describe


RULE_VERSION = "2026-12-19.2"
KST = ZoneInfo("Asia/Seoul")
STAGE_ORDER = ("소식", "협약", "예산", "발주계획", "사전규격", "입찰공고", "낙찰", "계약", "설치")
PURCHASE_STAGES = {"발주계획", "사전규격", "입찰공고"}
COMPLETED = {"낙찰", "계약", "설치"}
DIRECT = re.compile(r"[체채]\s*성분|체\s*지방|체\s*수분|임피던스|인바디|inbody|\bBIA\b|4218270501", re.I)
DXA = re.compile(r"\bDE?XA\b|이중\s*에너지\s*X선", re.I)
BIOIMPEDANCE = re.compile(r"\bBIA\b|임피던스|인바디|inbody|4218270501", re.I)
EXCLUDED = re.compile(r"동물\s*용|가정\s*용|소모품\s*(?:단독|전용)", re.I)
CONSUMABLE = re.compile(r"소모품|전극\s*(?:패드|티슈)|전해질\s*티슈")
NON_COMPOSITION = re.compile(r"\bBMI\b|체질량\s*지수|악력", re.I)
DECREASE = re.compile(r"축소|폐지|삭감|감액|수요\s*감소|(?:측정|평가)(?:을|를)?\s*(?:제외|중단|대체|폐지)"
                      r"|체\s*성분.{0,20}대신|(?:DXA|골밀도)(?:로|만)", re.I)
INCREASE = re.compile(r"확대|신설|신규|증설|도입|추가|개소|증액")
PROPOSAL = re.compile(r"예산\s*(?:요구|심의)|(?:예산|추경)안")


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
        if visible_at > as_of:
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
                "공개된 자료에서 연결을 확인하지 못했습니다." if doc not in confirmed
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
    doc = bid or completion or confirmed[-1]
    facts = {item: fact for item, fact in doc.facts.items() if _has_value(fact)}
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
    change = _text(facts, "사업 변화")
    direction = "모름"
    if reason_code == "decline":
        direction = "감소"
    elif reason_code == "open" or (reason_code == "demand" and INCREASE.search(change)):
        direction = "증가"
    summary, reason, evidence, next_actions, missing = describe(
        doc, facts, origins, deadline, elapsed, opening, as_of, result, reason_code,
        direct and case.scope == "직접", composition_products,
        conflict if reason_code == "conflict" else None,
        completion if reason_code == "complete" else None,
    )
    return Judgment(category, result, direction, summary, reason, evidence, [], [],
                    next_actions, RULE_VERSION, stages, missing, doc.document_id)
