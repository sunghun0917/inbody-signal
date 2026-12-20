"""판정에서 사용한 사실과 그 영향을 짧은 문장으로 만든다."""

import re


DEADLINE_LABEL = {"발주계획": "발주 예정", "사전규격": "의견 마감", "입찰공고": "입찰 마감"}
REASONS = {
    "source": "원문 확인 대기. 원문과 발표일을 확인해야 합니다.",
    "excluded": "체성분 장비 구매나 관련 측정 수요로 분류할 근거가 부족합니다.",
    "conflict": "같은 단계의 원문 정보가 서로 달라 확인이 필요합니다.",
    "complete": "원문에 종료 사실이 확인됩니다.",
    "cancelled": "마지막 입찰공고가 취소됐습니다.",
    "closed": "입찰 접수가 끝났습니다. 낙찰과 납품은 별도로 확인해야 합니다.",
    "opened": "공고에 적힌 개찰 시각이 지났습니다. 낙찰 여부는 별도로 확인해야 합니다.",
    "deadline": "마감일을 확인할 수 없어 아직 대응할 수 있는지 판단하기 어렵습니다.",
    "related": "체성분 장비의 별도 구매 근거가 확인되지 않았습니다.",
    "waiting": "예정된 절차의 기한이 지났지만 후속 공고가 확인되지 않아 지금 대응할 수 있는지 판단하기 어렵습니다.",
    "expired": "예정된 절차의 기한 이후 5개월이 넘도록 후속 공고가 확인되지 않았습니다.",
    "proposal": "예산의 확정 여부를 확인해야 합니다.",
    "decline": "원문의 사업 변화가 체성분 측정 수요 감소로 이어질 수 있습니다.",
    "demand": "원문에 사업 변화와 체성분 측정 경로가 있습니다. 장비 구매는 확인이 필요합니다.",
    "equipment_plan": "원문에 체성분 장비 구입·교체·도입 계획이 명시돼 있습니다. 구매 절차는 확인이 필요합니다.",
    "policy": "전국 정책에 신설·확대 계획, 측정 활동, 시행기관 유형이 확인됩니다.",
    "policy_unconfirmed": "전국 정책에 신설·확대 계획, 평가 활동, 시행기관 유형이 확인됩니다. 체성분 측정 포함 여부는 확인이 필요합니다.",
    "screening": "원문에서 건강검진 신설·확대가 확인됩니다.",
    "news_expired": "소식 발표 뒤 12개월이 지났습니다.",
    "news_related": "사업 변화와 체성분 측정 수요를 함께 확인할 근거가 부족합니다.",
}
ACTIONS = {
    "source": "원문과 발표일을 확인하세요.",
    "excluded": "원문에서 다른 측정 방식이나 장비가 포함되는지 확인하세요.",
    "conflict": "충돌한 항목을 원문별로 대조하세요.",
    "complete": "계약 또는 설치 경위와 납품 제품을 확인하세요.",
    "cancelled": "취소 사유와 재공고 여부를 확인하세요.",
    "closed": "후속 공고와 낙찰·계약 여부를 확인하세요.",
    "opened": "개찰 결과와 낙찰·계약 여부를 확인하세요.",
    "deadline": "원문에서 일정을 확인하세요.",
    "related": "체성분 장비의 별도 구매 계획을 확인하세요.",
    "waiting": "후속 공고와 변경 일정을 확인하세요.",
    "expired": "후속 공고나 별도 구매 진행 여부를 확인하세요.",
    "incomplete": "원문 규격에서 체성분 장비와 실제 사용 기관을 확인하세요.",
    "proposal": "예산 확정 여부와 이후 구매 일정을 확인하세요.",
    "decline": "측정이 줄어드는 대상과 변경 일정을 확인하세요.",
    "demand": "측정 범위와 장비 구매 주체를 확인하세요.",
    "equipment_plan": "예산 확정 여부와 장비 구매 일정을 확인하세요.",
    "policy": "지역별 시행기관과 장비 구매 계획을 확인하세요.",
    "policy_unconfirmed": "세부 시행 지침에서 체성분 측정 포함 여부를 확인하세요.",
    "screening": "시행기관의 검진 항목과 사업 계획을 확인하세요.",
    "news_expired": "최근 발표된 후속 소식을 확인하세요.",
    "news_related": "후속 발표에서 사업 변화와 측정 범위를 확인하세요.",
}
OPEN_REASONS = {
    "발주계획": "체성분 장비를 살 기관과 발주 예정 월이 확인돼 규격이 정해지기 전에 문의할 수 있습니다.",
    "사전규격": "체성분 장비를 살 기관이 확인되고 아직 의견을 낼 수 있습니다. 규격과 일정은 바뀔 수 있습니다.",
    "입찰공고": "체성분 장비를 살 기관이 확인되고 입찰 제출 기한이 남아 있습니다.",
}
IMPACT = {
    "품목": "대상 장비 범위 확인",
    "수요기관": "장비를 사용할 기관 확인",
    "발주기관": "구매 절차를 진행하는 기관 확인",
    "측정 활동": "사업의 체성분 측정 여부 확인",
    "측정 이유": "사업과 측정 수요의 연결 확인",
    "사업 변화": "수요 방향과 구매 단계 확인",
    "참가제한": "참가 자격 검토에 사용",
    "예산": "원문에 적힌 금액 범위 확인",
}
BUNDLE = re.compile(r"(?:[2-9]|[1-9]\d+)\s*종|(?:\s|기|계)외(?:\s|[)\]]|$)|외\s*\d+\s*종|\]\s*,?\s*\[")
BUDGET_LABELS = {"asignBdgtAmt": "배정예산", "sumOrderAmt": "발주금액", "presmptPrce": "추정가격"}
EVIDENCE_ORDER = {
    "품목": 0, "의견 마감": 1, "입찰 마감": 1, "개찰": 1, "발주 예정": 1, "마감": 1,
    "예산": 2, "수요기관": 3, "발주기관": 4, "수량": 5,
    "측정방식": 6, "측정부위": 6, "주파수": 6, "요구기능": 6, "특정제품명": 6, "납품기한": 6, "규격": 6,
    "참가제한": 7,
}
NEWS_CHANGE_ENDINGS = {
    "운영": "운영합니다", "도입": "도입합니다", "추진": "추진할 계획입니다", "진행": "진행했습니다",
    "계획": "계획입니다", "방침": "방침입니다", "예정": "예정입니다",
    "선정했다": "선정했습니다", "선정됐다": "선정됐습니다", "선정되었다": "선정됐습니다",
    "들어갔다": "들어갔습니다", "재개관했다": "재개관했습니다", "개소하였습니다": "개소했습니다",
    "시작했다": "시작했습니다", "밝혔다": "밝혔습니다", "발표했다": "발표했습니다",
    "운영한다": "운영합니다", "진행한다": "진행합니다", "확대한다": "확대합니다", "신설한다": "신설합니다",
    "운영된다": "운영됩니다", "실시한다": "실시합니다", "진행했다": "진행했습니다",
    "예정이다": "예정입니다", "계획이다": "계획입니다", "종료했다": "종료했습니다",
}
NEWS_ENDING = re.compile(r"\s+(" + "|".join(NEWS_CHANGE_ENDINGS) + r")$")
NEWS_ORG_LIST = re.compile(r"[,·△]|\s및\s")


def _joined(value):
    return ", ".join(dict.fromkeys(map(str, value))) if isinstance(value, (list, tuple)) else str(value)


def _particle(word, consonant, vowel):
    ending = ord(word[-1]) - ord("가")
    if not 0 <= ending <= ord("힣") - ord("가"):
        return f"‘{word}’ 항목{consonant}"
    return word + (consonant if ending % 28 else vowel)


def _news_values(fact, limit=180):
    if not fact:
        return []
    values = fact.value if isinstance(fact.value, (list, tuple)) else [fact.value]
    return [text for value in values if isinstance(value, str) and
            (text := " ".join(value.split()).strip(" .")) and len(text) <= limit and "…" not in text]


def _news_object(text):
    stem = text.rstrip("’'”")
    if stem and stem != text:
        return text + _particle(stem, "을", "를")[-1]
    return _particle(text, "을", "를")


def _news_sentence(value):
    ending = NEWS_ENDING.search(value)
    if not ending:
        return None
    prefix, word = value[:ending.start()], ending[1]
    if word == "운영":
        if prefix.endswith("개소 및"):
            prefix = _news_object(prefix.removesuffix(" 개소 및")) + " 개소해"
        elif match := re.fullmatch(r"(.+?(?:사업|센터|프로그램|교실|[’'”]))( 시범)?", prefix):
            prefix = _news_object(match[1]) + (match[2] or "")
        elif not re.search(r"(?:을|를)(?:\s|$)", prefix):
            return None
    if word == "진행" and prefix.endswith("검사"):
        prefix = _news_object(prefix)
    if word == "추진" and prefix.endswith(("확산", "확대")):
        prefix = _particle(prefix, "을", "를")
    if word == "예정" and (match := re.fullmatch(r"(.+?) (운영|비교|확대|구축)", prefix)):
        noun, verb = match.groups()
        prefix = f"{noun if noun.endswith(('을', '를')) else _news_object(noun)} {verb}할"
    return f"{prefix} {NEWS_CHANGE_ENDINGS[word]}."


def _news_summary(doc, facts, change, institution, day):
    changes = _news_values(change)
    program = next(iter(_news_values(facts.get("사업명"), 70)), "")
    sentences = []
    for value in changes:
        if institution and value.endswith("공모에 선정"):
            sentences.append(f"{_particle(institution, '이', '가')} {value}됐습니다.")
        elif value.endswith("로 선정"):
            sentences.append(f"{value}됐습니다.")
        elif re.search(r"\d+\s*(?:개소|곳) 선정$", value):
            sentences.append(f"{_particle(value.removesuffix(' 선정'), '이', '가')} 선정됐습니다.")
        elif re.search(r"대상.{0,65}(?:까지|으로) 확대$", value):
            sentences.append(f"{value}합니다.")
        elif "→" not in value and (sentence := _news_sentence(value)):
            if program and value.startswith("프로그램 "):
                sentence = f"‘{program}’ " + sentence
            sentences.append(sentence)
    sentences = sentences[:2]
    if not sentences:
        title = f"‘{doc.title}’ " if doc.title else ""
        sentences = [f"{day}에 {title}소식이 공개됐습니다."]
    target = next(iter(_news_values(facts.get("대상"), 85)), None)
    if target:
        target = re.sub(r"^(\d[\d,]*명) (어르신|주민|학생)$", r"\2 \1", target)
    when = next(iter(_news_values(facts.get("일정"), 130)), None)
    if when:
        when = re.sub(r"^(?:오는|올해|지난)\s+", "", when)
    if target and when and re.fullmatch(r"\d{1,2}월부터 \d{1,2}월까지", when):
        sentences.append(f"{_particle(target, '을', '를')} 대상으로 {when} 운영합니다."
                         if target[-1].isalpha() else f"대상은 {target}이며, {when} 운영합니다.")
    else:
        if target:
            sentences.append(f"대상은 {target}입니다.")
        if when and "→" not in when:
            if when.endswith(" 운영") and re.search(r"\d|하반기|상반기", when):
                past = re.search(r"마무리|성과|효과|수료", doc.title)
                sentences.append(f"{when}{'했습니다' if past else '합니다'}.")
            elif sentence := _news_sentence(when):
                sentences.append(sentence)
            elif re.fullmatch(r"\d{1,2}월 \d{1,2}일부터", when):
                sentences.append(f"운영 시작일은 {when.removesuffix('부터')}입니다.")
            elif re.fullmatch(r"\d{4}년 \d{1,2}월 \d{1,2}일|\d{1,2}월 \d{1,2}일", when):
                sentences.append(f"원문에 명시된 날짜는 {when}입니다.")
            elif re.fullmatch(r"\d{1,2}월 \d{1,2}일부터 .+?\d시까지", when):
                sentences.append(f"운영 일정은 {when}로 안내됐습니다.")
            elif match := re.fullmatch(r"(\d+월 \d+일)부터 (\d+월 \d+일)까지 (주 .+회)", when):
                sentences.append(f"운영 기간은 {match[1]}부터 {match[2]}까지이며, {match[3]} 진행합니다.")
    measures = _news_values(facts.get("측정 활동"))
    if measures:
        if match := re.fullmatch(r"(.+?)(?: 등을)? 활용한 (.+)", measures[0]):
            sentences.append(f"{match[2]}에 {_particle(match[1], '을', '를')} 활용합니다.")
        elif sentence := _news_sentence(measures[-1]):
            sentences.append(sentence)
        elif match := re.fullmatch(r"(.+(?:을|를|으로)) (측정|진단|분류)", measures[-1]):
            past = re.search(r"마무리|성과|수료", doc.title) and not re.search(r"계획|예정", facts["측정 활동"].quote)
            sentences.append(f"{match[1]} {match[2]}{'했습니다' if past else '합니다'}.")
        elif re.search(r"(?:측정|평가|검사|진단|상담|분석|관리)(?:\)|\s*실시)?$", measures[-1]):
            sentences.append(f"원문에서 {measures[-1].removesuffix(' 실시')} 활동을 확인했습니다.")
    return sentences


def _news_interpretation(code, facts, institution, missing):
    contact = f"{institution} 사업 담당 부서에" if institution else "사업을 운영하는 기관의 담당 부서에"
    if code == "demand":
        purpose = next(iter(_news_values(facts.get("측정 이유"), 70)), "")
        purpose = re.sub(r"(?:하기 위해|하기 위한 목적)$", "", purpose).strip()
        why = "사업에서 체성분을 측정하므로 장비를 사용할 수요가 있습니다."
        if re.search(r"(?:^|\s)[가-힣]+(?:을|를) .*(?:확인|관리)$", purpose) and "측정" not in purpose:
            why = f"체성분 측정은 {purpose}하는 데 활용할 수 있습니다."
        buyer = _particle(institution, "이", "가") if institution else "시행기관이"
        reason = f"{why} {buyer} 기존 장비를 쓸지와 별도 구매 절차를 진행할지는 확인이 필요합니다."
        budget = ", 장비 예산" if "예산" in missing else ""
        action = f"{contact} 필요한 측정 항목, 기존 장비 활용 여부{budget}, 장비 구매 담당 부서를 문의하세요."
    elif code in {"policy", "policy_unconfirmed"}:
        buyer = "지역 보건소 등 시행기관" if any("보건소" in fact.quote for fact in facts.values()) else "지역별 시행기관"
        reason = (f"평가를 포함한 사업이 확대되면 {buyer}의 측정 업무가 늘어날 수 있습니다. "
                  "시행기관의 장비 구매 계획은 아직 확인이 필요합니다.")
        if code == "policy_unconfirmed":
            reason += " 평가에 체성분 측정이 포함되는지도 확인이 필요합니다."
        action = (f"{contact} 지역별 시행기관과 세부 평가 항목을 문의하고, "
                  "시행기관에 체성분 측정 포함 여부와 장비 구매 계획을 확인하세요.")
    elif code == "screening":
        reason = ("건강검진 신설·확대에 따라 시행기관의 측정 업무가 늘어날 수 있습니다. "
                  "장비 구매 일정은 확인이 필요합니다.")
        if "체성분 측정 포함 여부" in missing:
            reason += " 체성분 측정 포함 여부는 확인이 필요합니다."
        action = ("검진 시행기관의 사업 담당 부서에 검진 항목에 체성분 측정이 포함되는지, "
                  "장비를 새로 살 계획과 예산이 있는지 문의하세요.")
    elif code == "equipment_plan":
        reason = "시행기관의 체성분 장비 도입·교체 수요가 확인됩니다. 예산과 구매 절차는 확인이 필요합니다."
        action = f"{contact} 구매 담당 부서와 예산 확정 여부, 발주 예정 시점을 문의하세요."
    elif code == "decline":
        reason = ("사업 변경으로 시행기관의 체성분 측정 업무가 줄어들 수 있습니다. "
                  "변경 대상과 적용 일정이 확인되어야 장비 수요에 미치는 영향을 판단할 수 있습니다.")
        action = f"{contact} 줄어드는 측정 항목과 적용 범위, 변경 일정을 문의하세요."
    else:
        return REASONS[code], [ACTIONS[code]]
    if code in {"demand", "policy", "policy_unconfirmed", "screening"}:
        reason += " 구매 계획이 확인되지 않아 추가 확인으로 분류했습니다."
    return reason, [action]


def _budget(fact):
    label = next((label for field, label in BUDGET_LABELS.items()
                  if fact.location == field or fact.quote.startswith(f"{field}:")), "예산")
    amount = str(fact.value).replace(",", "").strip()
    if amount.isdecimal():
        amount = int(amount)
        eok, man = divmod(amount // 10_000, 10_000)
        korean = " ".join(part for part in (eok and f"{eok:,}억", man and f"{man:,}만") if part)
        amount = f"{korean} 원" if korean and amount % 10_000 == 0 else f"{amount:,}원"
    return f"{label}은 {amount}"


def _entry(sign, item, value, impact, doc=None, quote=None, location=None):
    entry = {"부호": sign, "항목": item, "내용": str(value), "영향": impact}
    if doc is not None:
        entry.update({"문서": doc.document_id, "근거 문장": quote, "위치": location})
    return entry


def _deadline_entry(doc, deadline, elapsed, facts, origins):
    label = DEADLINE_LABEL[doc.kind]
    if doc.kind == "발주계획":
        text = f"{deadline:%Y-%m}"
        fact = facts.get(label)
        quote, location = (fact.quote, fact.location) if fact else (f"{deadline:%Y-%m}", None)
    elif doc.deadline_time_known:
        text = f"{deadline:%Y-%m-%d %H:%M}"
        if deadline.second:
            text += f":{deadline:%S}"
        quote, location = doc.deadline.strftime("%Y-%m-%d %H:%M:%S"), None
    else:
        text = f"{deadline:%Y-%m-%d} (시각 미확인)"
        quote, location = f"{doc.deadline:%Y-%m-%d}", None
    sign, impact = ("－", "공고에 적힌 기한이 지남") if elapsed else ("＋", "원문에서 일정 확인")
    return _entry(sign, label, text, impact, origins.get(label, doc), quote, location)


def describe(doc, facts, origins, deadline, elapsed, opening, as_of, result, code, direct, composition_products,
             conflict, completion, *, screening_checks, news=False, news_change=None):
    if code == "source":
        return "원문과 발표일 확인 필요", REASONS[code], [
            _entry("？", "원문·발표일", "확인 필요", "판정 보류"),
        ], [ACTIONS[code]], ["원문·발표일"]

    label = DEADLINE_LABEL.get(doc.kind)
    institution = next((str(facts[item].value) for item in ("수요기관", "발주기관", "기관")
                        if item in facts), None)
    if news and institution and (len(institution) > 70 or NEWS_ORG_LIST.search(institution)):
        institution = None
    day = doc.occurred_at.astimezone(as_of.tzinfo).strftime("%Y-%m-%d")
    subject = _particle(institution, "이", "가") if institution else None
    item_fact = facts.get("품목")
    names = item_fact.value if item_fact else None
    product = _joined(names) if names else None
    if isinstance(names, (list, tuple)) and len(names) > 3:
        product = f"{_joined((composition_products or names)[:2])} 등 여러 장비"
    elif direct and not composition_products and doc.title:
        product = None
    if label:
        bought = f"{_particle(product, '을', '를')} 구매하는" if product else f"‘{doc.title}’의"
        summary = [f"{subject} {bought} {_particle(doc.kind, '을', '를')} {day}에 공개했습니다." if institution
                   else f"{day}에 {bought} {_particle(doc.kind, '이', '가')} 공개됐습니다."]
    elif news:
        summary = _news_summary(doc, facts, news_change or facts.get("사업 변화"), institution, day)
    else:
        label_title = f"‘{doc.title}’ " if doc.title else ""
        summary = [f"{day}에 {label_title}소식이 공개됐습니다."]
    evidence = []
    missing = []
    bundle = bool(BUNDLE.search(doc.title) or (item_fact and BUNDLE.search(item_fact.quote)))
    if item_fact and isinstance(item_fact.value, (list, tuple)):
        bundle = bundle or len(set(item_fact.value)) > 1
    budget = _budget(facts["예산"]) if "예산" in facts else None
    schedule = None
    for item, fact in sorted(facts.items()):
        if (label == item and deadline is not None) or (item == "개찰" and opening):
            continue
        adverse = (
            (code == "decline" and item in {"사업 변화", "측정 이유", "측정 활동"})
            or (code == "excluded" and item in {"품목", "측정방식", "측정 활동"})
            or item == "참가제한"
        )
        impact = IMPACT.get(item, "원문에 명시된 조건 확인")
        if item == "예산" and bundle:
            impact = "묶음 구매 전체 금액이며 체성분 장비만의 금액은 확인 필요"
        value = budget if item == "예산" else _joined(fact.value)
        evidence.append(_entry("－" if adverse else "＋", item, value, impact, origins[item], fact.quote, fact.location))
    if label:
        if deadline is not None:
            date_entry = _deadline_entry(doc, deadline, elapsed, facts, origins)
            evidence.append(date_entry)
            schedule = f"{deadline.year}년 {deadline.month}월" if doc.kind == "발주계획" else date_entry["내용"]
        elif code != "opened":
            missing.append(label)
        if not ({"수요기관", "발주기관"} & facts.keys()):
            missing.append("수요기관")
        missing.extend(item for item in ("품목", "예산", "수량") if item not in facts)
    if opening:
        fact = facts["개찰"]
        evidence.append(_entry("－" if opening <= as_of else "＋", "개찰", f"{opening:%Y-%m-%d %H:%M}",
                               "공고에 적힌 개찰 시각", origins["개찰"], fact.quote, fact.location))
    if code == "incomplete" and "품목" in facts and not direct:
        missing.append("체성분 장비 포함 여부")
    if code in {"demand", "decline", "proposal", "equipment_plan"} and "예산" not in facts and "예산" not in missing:
        missing.append("예산")
    if code in {"demand", "policy", "policy_unconfirmed"}:
        missing.append("장비 구매 여부")
    if code == "equipment_plan":
        missing.append("구매 일정")
    if code == "policy_unconfirmed":
        missing.append("체성분 측정 포함 여부")
    missing.extend(screening_checks)
    if doc.cancelled:
        evidence.append(_entry("－", "공고 상태", "취소", "해당 공고에는 대응할 수 없음", doc, "취소공고"))
        summary.append("이 공고는 취소됐습니다.")
    elif label:
        if schedule:
            if doc.kind == "발주계획":
                schedule_text = f"발주는 {schedule}로 예정돼 있습니다" if not elapsed else f"발주 예정 월은 {schedule}이었습니다"
            elif doc.kind == "사전규격":
                schedule_text = f"의견은 {schedule}까지 받습니다" if not elapsed else f"의견 접수는 {schedule}에 마감됐습니다"
            else:
                schedule_text = f"입찰은 {schedule}까지 받습니다" if not elapsed else f"입찰은 {schedule}에 마감됐습니다"
        elif opening:
            schedule_text = (f"공고에 적힌 개찰 시각은 {opening:%Y-%m-%d %H:%M}입니다" if opening > as_of
                             else f"공고에 적힌 개찰 시각은 {opening:%Y-%m-%d %H:%M}이었습니다")
        else:
            schedule_text = f"{_particle(label, '은', '는')} 아직 확인하지 못했습니다"
        summary.append(f"{budget}이고, {schedule_text}." if budget and not bundle else f"{schedule_text}.")
        if budget and bundle:
            summary.append(f"묶음 전체 {budget}이며, 체성분 장비만의 금액은 별도 확인이 필요합니다.")
        elif details := [
            "전체 구매 수량" if bundle and item == "수량" else item
            for item in ("수요기관", "예산", "수량") if item in missing
        ]:
            summary.append(f"{_particle('·'.join(details), '은', '는')} 아직 확인하지 못했습니다.")
    if completion and completion.title:
        date = completion.occurred_at.astimezone(as_of.tzinfo)
        evidence.append(_entry("－", "종료 단계", f"{completion.kind} ({date:%Y-%m-%d})",
                               "진행 중인 구매에서 제외", completion, completion.title, "제목"))
    if conflict:
        other, item = conflict
        if item == "마감":
            raw = other.deadline
            quote = raw.strftime("%Y-%m-%d %H:%M:%S" if other.deadline_time_known else "%Y-%m-%d")
            evidence.append(_entry("－", item, quote, "같은 단계에 다른 마감이 명시됨", other, quote))
        else:
            fact = other.facts[item]
            evidence.append(_entry("－", item, fact.value, "같은 단계에 다른 값이 명시됨", other, fact.quote, fact.location))
    order = {"측정 활동": 0, "사업 변화": 1} if code in {"demand", "policy", "policy_unconfirmed"} else EVIDENCE_ORDER
    if code == "screening":
        order = {"사업 변화": 0}
    evidence.sort(key=lambda item: order.get(item["항목"], 8))
    evidence.extend(_entry("？", item, "확인 필요", f"{item} 확인 후 대응 범위 판단") for item in missing)

    if code == "open":
        reason = OPEN_REASONS[doc.kind]
        if doc.kind == "사전규격":
            actions = [f"{schedule} 전까지 측정 방식과 요구 기능을 제품 사양과 비교하고, 의견을 낼지 정하세요."]
        elif doc.kind == "입찰공고":
            actions = [f"{schedule} 전까지 공고 규격과 참가 조건을 확인하고, 입찰에 참여할지 정하세요."]
        else:
            actions = [f"발주 예정 월인 {schedule}에 {'기관' if not institution else institution}에 규격과 공고 일정을 확인하세요."]
    elif code == "incomplete":
        checks = [item for item in ("품목", "체성분 장비 포함 여부", "수요기관") if item in missing]
        reason = f"{_particle('·'.join(checks), '이', '가')} 확인되지 않아 대응 여부를 정하기 어렵습니다."
        actions = [ACTIONS[code]]
    elif news:
        reason, actions = _news_interpretation(code, facts, institution, missing)
    else:
        reason = REASONS[code]
        actions = [ACTIONS[code]]
    if label and result == "추가 확인":
        contact = f"{institution}에 " if institution else ""
        if code == "deadline":
            actions = [f"{contact}{day}에 공개된 {doc.kind}의 마감 또는 변경 일정을 확인하세요."]
        elif code == "waiting":
            actions = [f"{contact}{schedule} 이후 새 공고가 나왔는지 확인하세요."]
        elif code == "incomplete" and institution:
            actions = [f"{contact}{day}에 공개된 규격의 체성분 장비 포함 여부를 확인하세요."]
    if completion:
        if completion.kind == "설치":
            reason = "원문에서 설치나 기증 완료가 확인됩니다. 구매 여부는 별도 확인이 필요합니다."
        else:
            reason = f"원문에서 {completion.kind}을 확인했습니다. 납품은 별도 확인이 필요합니다."
    if result in {"우선 대응", "추가 확인"}:
        if schedule and "시각 미확인" in schedule:
            actions.append("원문에서 마감 시각을 확인하세요.")
        checks = ["전체 구매 수량" if bundle and item == "수량" else item
                  for item in ("예산", "수량") if item in missing]
        if "설치장소·사용부서" not in facts and code == "open":
            checks.append("설치 장소")
        if checks and not news:
            contact = f"{institution}에" if institution else "기관에"
            actions.append(f"{_particle('·'.join(checks), '을', '를')} 원문에서 확인하고, 없으면 {contact} 문의하세요.")
        if "참가제한" in facts:
            actions.append("원문의 참가 제한을 대조하고 직접 참여가 어렵다면 적법한 유통 경로를 검토하세요.")
    return " ".join(summary), reason, evidence, actions, missing
