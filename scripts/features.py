"""로컬 자료에서 기관과 특징을 재생성한다."""

import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data/processed"
REFERENCE = ROOT / "data/reference"
REPORT = ROOT / "docs/report"
VOCABULARY = json.loads((REFERENCE / "feature-vocabulary.json").read_text(encoding="utf-8"))
PRODUCTS = {
    row["name"]: row["id"]
    for row in json.loads((REFERENCE / "inbody_products_kr.json").read_text(encoding="utf-8"))["products"]
}
CONTACT = re.compile(
    r"[\w.+-]+@[\w.-]+\.[a-z]{2,}|"
    r"(?<!\d)(?:\+82[ .-]?|0)(?:2|[1-6]\d|70|80)[ .)-]+\d{3,4}[ .-]+\d{4}(?!\d)|"
    r"(?<!\d)\d{3,4}-\d{4}(?!\d)", re.I
)

TYPE_RULES = {
    "보건지소·보건진료소": r"보건\s*(?:지소|진료소)",
    "보건소": r"보건\s*소|건강\s*생활\s*지원\s*센터",
    "공공병원": r"일산병원|경찰병원|청주의료원|영월의료원|안동의료원|원주의료원|김천의료원|서귀포의료원|서산의료원|공주의료원|충주의료원|서울의료원|인천광역시 의료원|도립.*병원|서울특별시 어린이병원|근로복지공단.*병원|국립(?:소방병원|소록도병원|암센터|재활원|중앙의료원|정신건강센터)|지방의료원",
    "대학병원": r"대학(?:교)?\s*병원|서울성모병원",
    "대학": r"대학교|전문대학|대학$|산학협력단",
    "초중고": r"초등학교|중학교|고등학교|초·중학교",
    "장애인시설·단체": r"장애인(?:복지관|체육회|복지시설|협회)",
    "노인복지시설": r"경로당|노인.*복지관|실버복지관|시니어 케어 입주 센터",
    "체육시설·체육단체": r"국민체육센터|체육회|체육센터|선수촌|스포츠센터|대한축구협회|장애인체육회|다이노스|체육진흥공단",
    "민간병원·의원": r"검단탑병원|365mc|의료법인.*병원",
    "연구기관": r"연구원|연구소|산업기술원",
    "공공기관·공기업": r"시설관리공단|도시공사|교통공사|테크노파크|교육청|교육지원청|국민건강보험공단|국립생물자원관|조달청|질병관리청|한국(?:가스|수자원|공항)공사|한국산림복지진흥원|근로복지공단",
    "군": r"육군|(?<!남)해군|공군|해병대|국군|국방부|제\d+부대|^군\(",
    "경찰": r"경찰",
    "소방": r"소방서|소방.*본부|소방학교|소방청|119특수구조단",
    "약국": r"약국",
    "건설·주거": r"아파트|롯데캐슬|건설|에코플랜트|쏘시오리빙",
    "기업": r"주식회사|\(\s*주\s*\)|㈜|현대모비스|코리아에프티|헤링스|제로웹|솔닥|현대에이치티|농협|[A-Z]사의",
    "지자체": r"(?:특별시|광역시|특별자치시|특별자치도|통합특별시|경기도|충청[남북]도|전라[남북]도|경상[남북]도|^[가-힣]{2}\s).*(?:[시군구동도]|사업소)$|^[가-힣]{2,5}(?:시청|군청|구청)$|^[가-힣]{2,4}(?:특별시|광역시|특별자치도|도)$",
}
TEXT_RULES = {
    "변화": {
        "노후 교체": r"노후.{0,12}교체|대체\s*구입",
        "추가 구매": r"추가\s*(?:구매|구입)",
        "신규 도입": r"신규\s*(?:도입|구매|구입)",
        "공동구매": r"공동\s*구매",
        "시설 개소·신축·이전": r"이전\s*신축|신축.{0,12}(?:장비|기자재)|개소.{0,12}(?:장비|기자재)",
    },
    "대상": {
        "어르신": r"어르신\s*(?:건강|체력)|노인\s*건강",
        "학생·청소년": r"학생건강체력평가|청소년\s*건강",
        "직원": r"(?:임직원|근로자|직원)\s*건강",
    },
    "목적": {
        "체력 측정·인증": r"체력\s*(?:측정|인증)|학생건강체력평가",
        "교육·실습": r"실습(?:실|용|기자재)|교육용",
        "재활": r"재활\s*(?:운동(?!관리과)|치료|훈련)",
        "연구": r"연구용|연구과제",
        "비만 관리": r"비만\s*관리",
        "건강관리·만성질환 예방": r"만성질환\s*(?:예방|관리)|건강관리사업",
        "진료·검진": r"검진(?:센터|용)|진료용",
    },
    "장소": {
        "동주민센터·민원실": r"주민센터|행정복지센터|민원실",
        "보건소·건강생활지원센터": r"건강\s*생활\s*지원\s*센터",
        "경로당·복지관": r"경로당|복지관",
        "체육관·체력인증센터": r"체육관|체력\s*인증\s*센터",
        "학교 보건실": r"학교\s*보건실",
        "병원 진료과·검진센터": r"검진센터",
        "실습실·연구실": r"실습실|연구실",
    },
}
MODEL = re.compile(
    r"(?<![A-Za-z0-9])(?:In\s*Body|인바디)[ -]?\d{2,4}[Ss]?(?![A-Za-z0-9])", re.I
)
BUSINESS = re.compile(
    r"농어촌\s*의료\s*서비스\s*개선\s*사업|"
    r"AI\s*[^\w\s]?\s*IoT\s*(?:기반\s*)?어르신\s*건강관리\s*사업|"
    r"주민참여예산|(?:[가-힣]{2,4})?RISE|학생건강체력평가|디지털헬스케어사업",
    re.I,
)
# 같은 사업의 표기 차이만 하나로 맞춘다. 원문 표기는 근거에 남는다.
BUSINESS_NAMES = {
    "AI·IoT 기반 어르신 건강관리사업": r"AI\W*IoT.*어르신\s*건강관리\s*사업",
    "농어촌의료서비스개선사업": r"농어촌\s*의료\s*서비스\s*개선\s*사업",
    "주민참여예산": r"주민참여예산",
}
REGIONS = {
    "서울": "서울특별시", "부산": "부산광역시", "대구": "대구광역시", "인천": "인천광역시",
    "광주": "광주광역시", "대전": "대전광역시", "울산": "울산광역시", "세종": "세종특별자치시",
    "경기": "경기도", "강원": "강원특별자치도", "충북": "충청북도", "충남": "충청남도",
    "전북": "전북특별자치도", "전남": "전라남도", "경북": "경상북도", "경남": "경상남도",
    "제주": "제주특별자치도",
}


def read(name):
    return json.loads((PROCESSED / f"{name}.json").read_text(encoding="utf-8"))["자료"]


def write(name, rows, **summary):
    payload = {"건수": len(rows), "자료": rows, **summary}
    (PROCESSED / f"{name}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


def feature(target, item, value, evidence, url, author="규칙", kind="해석", note=""):
    return {"대상": target, "항목": item, "값": value, "구분": kind,
            "근거": evidence, "원문": url, "작성": author, "주의": note}


def business_name(value):
    return next((name for name, pattern in BUSINESS_NAMES.items() if re.search(pattern, value, re.I)), value)


def product_key(model):
    return re.sub(r"[\s-]", "", model).casefold().replace("인바디", "inbody")


PRODUCT_IDS = {product_key(name): product_id for name, product_id in PRODUCTS.items()}


def classify(name, override=None):
    if override:
        return override, name if override == "그 밖" else ""
    if "체력인증센터" in name.replace(" ", ""):
        return "그 밖", "체력인증센터의 운영 주체와 기관 유형을 확인해야 함"
    if "시니어 레지던스" in name:
        return "건설·주거", "대학 연계 주거 시설"
    if "대학교" in name and "보건진료소" in name.replace(" ", ""):
        return "대학", "대학 소속 보건진료소"
    for value, pattern in TYPE_RULES.items():
        if re.search(pattern, name):
            return value, ""
    return "그 밖", name


def equipment(model, company, level):
    return {"회사": company, "모델": model, "제품_id": PRODUCT_IDS.get(product_key(model or "")), "확인수준": level}


def record_key(row):
    return row["종류"], row["번호"], row["차수"]


def inputs():
    records = read("g2b-records")
    purchases = [r for r in read("g2b-purchases") if r["구분"] in {"직접", "참고"}]
    events = read("purchase-events")
    web = [p for p in events if p.get("사례번호")]
    usage = read("usage-evidence")
    return records, purchases, events, web, usage


def procurement_groups(records, purchases, events):
    index = {record_key(r): r for r in records}
    by_number = defaultdict(list)
    for record in records:
        by_number[record_key(record)[:2]].append(record)
    for row in purchases:
        yield row["구매건_id"], row["수요기관"], [index[record_key(stage)] for stage in row["단계"]]
    for row in events:
        if row.get("사례번호"):
            continue
        stages = []
        for stage in row["단계"]:
            key = stage["단계"], stage["근거"]
            candidates = by_number[key]
            exact = [r for r in candidates if r["원문"] == stage["원문"]]
            if stage["연결"] == "확정" and (exact or len(candidates) == 1):
                stages.extend(exact or candidates)
        yield row["번호"], row["기관"], stages


def procurement_features(target, name, records):
    for record in records:
        url = record["원문"]
        if not url:
            continue
        demand = record["수요기관"]
        if demand and normalized(demand) == normalized(name):
            value, note = classify(demand)
            yield feature(target, "기관유형", value, demand, url, note=note)
        title = record["제목"] or ""
        for item, values in TEXT_RULES.items():
            for value, pattern in values.items():
                if re.search(pattern, title):
                    yield feature(target, item, value, title, url)
        for match in BUSINESS.finditer(title):
            yield feature(target, "사업", match[0], title, url, kind="사실")
        for source in (record["규격"], title, *(p["품명"] for p in record["품목"])):
            if not isinstance(source, str):
                continue
            models = dict.fromkeys(match[0] for match in MODEL.finditer(source))
            for model in PRODUCTS:
                if re.search(r"(?<![A-Za-z0-9])" + re.escape(model) + r"(?![A-Za-z0-9])", source):
                    models[model] = None
            for model in models:
                yield feature(target, "장비", equipment(model, "인바디", "원문 명시"), source, url, kind="사실")
        for item in record["품목"]:
            if item["번호"] in {"4218270501", "7316909401"}:
                yield feature(target, "장비", equipment(None, "모름", "품목번호만"), item["번호"], url, kind="사실")


def usage_features(rows):
    for row in rows:
        target, url = row["번호"], row["원문"]
        name = row.get("기관_표기")
        if name:
            value, note = classify(name)
            yield feature(target, "기관유형", value, name, url, note=note)
        for evidence in [*row["근거"], *([name] if name else [])]:
            for item, values in USAGE_RULES.items():
                for value, pattern in values.items():
                    if re.search(pattern, evidence):
                        yield feature(target, item, value, evidence, url)
        for product in row.get("장비") or []:
            model = product["이름"]
            company = "인바디" if model in PRODUCTS or MODEL.fullmatch(model) or product.get("제품_id") in PRODUCTS.values() else "모름"
            yield feature(target, "장비", equipment(model, company, "원문 명시"), model, url, kind="사실")


USAGE_RULES = {
    "대상": {
        "주민": r"(?<!입)주민|시민", "어르신": r"어르신|노인", "학생·청소년": r"학생|청소년",
        "선수": r"선수(?:의|들)|운동선수", "환자": r"환자", "직원": r"임직원|직원",
        "입주민": r"입주민",
    },
    "목적": {
        "건강관리·만성질환 예방": r"건강\s*관리|만성질환",
        "직원 복지": r"임직원.{0,15}건강|직원\s*복지",
        "비만 관리": r"비만\s*관리|체중\s*관리",
        "근감소·노쇠 예방": r"근감소.{0,15}예방|노쇠.{0,15}예방",
        "재활": r"재활", "진료·검진": r"건강검진|진료",
        "연구": r"연구", "선수 관리": r"선수.{0,20}관리",
    },
    "장소": {
        "보건소·건강생활지원센터": r"보건소|건강\s*생활\s*지원\s*센터",
        "학교 보건실": r"(?:중|고등)학교\s*보건실",
        "병원 진료과·검진센터": r"간담췌외과|검진센터",
        "아파트 커뮤니티": r"아파트.{0,10}커뮤니티",
        "회사 사무실·라운지": r"임직원 건강 라운지",
    },
}


def normalized(name):
    for short, full in {**REGIONS, "전라북도": "전북특별자치도", "강원도": "강원특별자치도"}.items():
        if name.startswith(short + " "):
            name = full + name[len(short):]
            break
    return re.sub(r"^(?:주식회사|재단법인|사단법인|의료법인|\(주\)|\(사\)|\(재\)|㈜)|(?:주식회사|\(주\)|㈜)$",
                  "", re.sub(r"\s+", "", name))


def region(name):
    if name.startswith("전남광주통합특별시"):
        return "전남광주통합특별시"
    for short, full in REGIONS.items():
        if name.startswith(full) or name.startswith(short + " "):
            return full
    for old, current in (("전라북도", "전북특별자치도"), ("강원도", "강원특별자치도")):
        if name.startswith(old):
            return current
    return None


def organizations(groups, web, usage, rows):
    evidence = defaultdict(list)
    for row in rows:
        if row["항목"] == "기관유형":
            evidence[row["대상"]].append(row)
    entries = set()
    aliases = defaultdict(set)
    for target, name, records in groups:
        if name:
            entries.add((name, None, "", target))
        for record in records:
            demand, issuer = record["수요기관"], record["발주기관"]
            if demand:
                code = record["기관코드"].get("수요기관") or None
                if code:
                    aliases[normalized(demand)].add(code)
                entries.add((demand, code, "", target))
            if issuer and (not demand or normalized(demand) != normalized(issuer)):
                code = record["기관코드"].get("발주기관") or None
                if code:
                    aliases[normalized(issuer)].add(code)
                role = "발주 대행" if normalized(issuer) == "이지메디컴" else "발주기관"
                entries.add((issuer, code, role, target))
    for row in [*web, *usage]:
        name = row.get("기관") or row.get("기관_표기")
        if name:
            # 원본이 공동 주체를 명시한 두 행만 분리한다.
            names = name.split("·") if row["번호"] in {"P-028", "P-053"} else [name]
            entries.update((n, None, "", row["번호"]) for n in names)
    grouped = defaultdict(list)
    for name, code, role, target in sorted(entries, key=lambda item: tuple(x or "" for x in item)):
        codes = aliases[normalized(name)]
        key = code or (next(iter(codes)) if len(codes) == 1 else normalized(name))
        grouped[key].append((name, role, target))
    result = []
    for key, items in sorted(grouped.items(), key=lambda item: item[1][0][0]):
        name = items[0][0]
        names = sorted({entry[0] for entry in items})
        value, note = classify(name)
        candidates = [row for n, role, target in items for row in evidence[target]
                      if not role and (n in row["근거"] or len(evidence[target]) == 1 and target.startswith(("P-", "U-")))]
        chosen = next((r for r in candidates if r["값"] == value), None)
        if not chosen and value == "그 밖" and candidates:
            chosen = candidates[0]
        if chosen:
            value, note = chosen["값"], chosen["주의"]
        if len(aliases[normalized(name)]) > 1:
            note = "같은 이름에 기관코드가 여러 개 있어 별도 유지"
        roles = {role for _, role, _ in items if role}
        row = {"기관_id": f"O-{len(result)+1:03}", "이름": name, "정규화_이름": normalized(name),
               "기관유형": value, "시도": region(name) or next((region(n) for n in names if region(n)), None),
               "나라장터_기관코드": key if any(key in aliases[normalized(n)] for n in names) else None,
               "다른_표기": [n for n in names if n != name],
               "근거": chosen["근거"] if chosen else name, "주의": note}
        if roles:
            row["역할"] = "발주 대행" if "발주 대행" in roles else "발주기관"
        result.append(row)
    by_name = {row["이름"]: row for row in result}
    for names, reason in (
        (("경북 경산시보건소", "경상북도 경산시"), "보건소와 지자체의 수요기관 범위 확인 필요"),
        (("인천교통공사", "검단탑병원"), "공동 사업이며 구매 주체 확인 필요"),
    ):
        for name in names:
            if name in by_name:
                row = by_name[name]
                row["주의"] = " / ".join(filter(None, (row["주의"], reason)))
    old, new = "전라남도 여수시 보건소", "전남광주통합특별시 여수시 보건소"
    if old in by_name and new in by_name:
        for name, alias in ((old, new), (new, old)):
            by_name[name]["다른_표기"].append(alias)
            by_name[name]["주의"] = "행정구역 변경 전후 표기 연결, 이전 기관코드 확인 필요"
    return result


def source_fields(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for entry in value:
            yield from source_fields(entry)
    elif isinstance(value, dict):
        for entry in value.values():
            yield from source_fields(entry)


def check_evidence(rows, groups, web, usage):
    web_ids = {p["번호"] for p in web}
    sources = {r["url"]: r["본문_파일"] for r in read("web-sources")}
    bodies = {}
    public = defaultdict(list)
    for target, _, records in groups:
        for row in records:
            fields = [row[k] for k in ("수요기관", "제목", "품목", "규격")]
            public[target, row["원문"]].extend(source_fields(fields))
    for row in usage:
        fields = [row["근거"], row.get("기관_표기"), row.get("장비")]
        public[row["번호"], row["원문"]].extend(source_fields(fields))
    matched = skipped = 0
    for row in rows:
        target, url, quote = (row[k] for k in ("대상", "원문", "근거"))
        if not quote or CONTACT.search(quote) or CONTACT.search(url):
            raise ValueError(f"근거 누락 또는 연락처 포함: {target}")
        if target in web_ids:
            if url not in bodies:
                filename = sources[url]
                path = ROOT / filename if filename else None
                bodies[url] = path.read_text(encoding="utf-8") if path and path.is_file() else None
            if bodies[url] is None:
                skipped += 1
                continue
            ok = quote in bodies[url]
        else:
            ok = quote in public[target, url]
        if not ok:
            raise ValueError(f"근거 불일치: {target} {row['항목']} {quote!r}")
        matched += 1
    return matched, skipped


def write_review(rows, purchases, web):
    samples = []
    for cases, id_key, name_key in ((web, "번호", "기관"), (
            [p for p in purchases if p["구분"] == "직접"], "구매건_id", "수요기관")):
        used = set()
        for case in cases:
            target = case[id_key]
            name = case[name_key]
            kind = next((r["값"] for r in rows if r["대상"] == target and r["항목"] == "기관유형"), None)
            if kind and kind not in used and "[가림]" not in name:
                used.add(kind)
                samples.append((target, name))
            if len(used) == 10:
                break
        if len(used) != 10:
            raise ValueError(f"검토 표본 기관유형 수: {len(used)}")
    columns = ["대상", "기관", "항목", "값", "구분", "근거", "원문", "맞음(O/X)", "고친 값", "메모"]
    with (REPORT / "2026-12-18-features-review.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(columns)
        for target, name in samples:
            for row in rows:
                if row["대상"] == target:
                    value = row["값"]
                    if isinstance(value, dict):
                        value = json.dumps(value, ensure_ascii=False)
                    writer.writerow([target, name, row["항목"], value, row["구분"], row["근거"], row["원문"], "", "", ""])


def main():
    records, purchases, events, web, usage = inputs()
    groups = list(procurement_groups(records, purchases, events))
    rows = [*read("features-web-ai"), *usage_features(usage)]
    for target, name, stages in groups:
        rows.extend(procurement_features(target, name, stages))
    for row in rows:
        if row["항목"] == "사업":
            row["값"] = business_name(row["값"])
        elif row["항목"] == "장비" and row["값"]["모델"]:
            row["값"]["제품_id"] = PRODUCT_IDS.get(product_key(row["값"]["모델"]))
    unique = {}
    for row in rows:
        key = row["대상"], row["항목"], json.dumps(row["값"], ensure_ascii=False)
        unique.setdefault(key, row)
    rows = [unique[k] for k in sorted(unique)]
    matched, skipped = check_evidence(rows, groups, web, usage)
    orgs = organizations(groups, web, usage, rows)
    cohorts = {
        "웹": [p["번호"] for p in web],
        "나라장터_P": [p["번호"] for p in events if not p.get("사례번호")],
        "나라장터_구매건": [p["구매건_id"] for p in purchases],
        "활용": [p["번호"] for p in usage],
    }
    known = defaultdict(set)
    for row in rows:
        if row["값"] != "확인 필요":
            known[row["대상"]].add(row["항목"])
    missing = {target: [item for item in VOCABULARY if item not in known[target]
                        and (cohort != "활용" or item != "변화")]
               for cohort, targets in cohorts.items() for target in targets}
    counts = {cohort: {"자료": len(targets), "채움": {item: sum(item in known[t] for t in targets)
                                                        for item in VOCABULARY}}
              for cohort, targets in cohorts.items()}
    write("organizations", orgs)
    write("features", rows, 요약={"입력": counts, "구분": dict(Counter(r["구분"] for r in rows)),
                                 "missing": missing})
    # 사람이 적은 검토 결과를 덮어쓰지 않도록 따로 요청할 때만 표본을 만든다.
    if sys.argv[1:] == ["review"]:
        write_review(rows, purchases, web)
    print(f"기관 {len(orgs)}행, 특징 {len(rows)}행, 입력 {len(missing)}건")
    print(f"근거 전체 {len(rows)}건, 일치 {matched}건, 로컬 본문 없음 {skipped}건")


if __name__ == "__main__":
    main()
