"""저장된 나라장터 원본을 자료와 구매 건으로 통합한다."""

import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from itertools import combinations
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.parse import parse_qs, urlencode, urlsplit

ROOT = Path(__file__).resolve().parents[1]
RECORDS = "g2b-records.json"
PURCHASES = "g2b-purchases.json"
ATTACHMENTS = "g2b-attachments.json"
ATTACHMENT_KINDS = {"사전규격", "입찰공고"}
BODY_COMPOSITION = "체성분(InBody·BWA)"
APIS = {
    "OrderPlanSttusService": ("발주계획", "orderPlanUntyNo"),
    "HrcspSsstndrdInfoService": ("사전규격", "bfSpecRgstNo"),
    "BidPublicInfoService02": ("입찰공고", "bidNtceNo"),
    "CntrctProcssIntgOpenService": ("계약과정통합", "bidNtceNo"),
}
KINDS = ("발주계획", "사전규격", "입찰공고", "낙찰", "계약")
CLASS_RANK = {"제외": 0, "참고": 1, "직접": 2}
RECORD_FIELDS = {
    "발주계획": ("bizNm", "nticeDt", "orderPlanDtlUrl"),
    "사전규격": ("prdctClsfcNoNm", "rcptDt", "bfSpecDtlUrl"),
    "입찰공고": ("bidNtceNm", "bidNtceDt", "bidNtceDtlUrl"),
    "낙찰": ("bidNtceNm", "개찰일", "bidNtceDtlUrl"),
    "계약": ("계약명", "계약일", "cntrctDtlUrl"),
}
REF_FIELDS = {
    "orderPlanUntyNo": "발주계획", "orderPlanNo": "발주계획",
    "bfSpecRgstNo": "사전규격", "bidNtceNoList": "입찰공고",
    "bidNtceNo": "입찰공고", "befBidBbancNo": "입찰공고",
    "untyNtceNo": "통합공고", "prcrmntReqNo": "조달요청",
}
# 조달요청 번호는 한 구매를 가리킨다는 근거가 없어 원본 값만 보존한다.
DIRECT = re.compile(
    r"(?:체\s*성분|채성분|체지방|체수분|(?:생체\s*)?임피던스|\bBIA\b)\s*(?:을\s*)?"
    r"(?:측정|분석|검사)\s*(?:기|계|장비|장치)|인바디|\binbody(?:\b|[0-9]+S?(?![A-Za-z0-9_]))", re.I
)
EXCLUDED = re.compile(
    r"동물\s*용|실험\s*동물|골밀도|이중에너지|\bDE?XA\b|(?<![A-Za-z])CT(?![A-Za-z])"
    r"|전산화\s*단층|딥캐치|DeepCatch", re.I
)
NON_PURCHASE = re.compile(r"(?:기초\s*연구|개발|설계)\s*용역|(?:시제품|시작품)\s*(?:제작|개발)")
HOME = re.compile(r"(?:어르신|노인|방문)\s*(?:건강\s*관리|건강\s*지원)")
PERSONAL_DEVICE = re.compile(r"스마트\s*워치|활동량계|개인용\s*혈당|가정용|웨어러블")
OTHER = re.compile(
    r"혈압계|혈압\s*측정|혈당계|맥파|동맥경화|악력|신장계|신장\s*체중|신체\s*계측|체중계"
    r"|체력\s*(?:측정|진단|시험|검정|평가)|건강\s*측정|근력\s*측정|근력\s*및\s*정밀\s*밸런스\s*측정|운동성\s*시험\s*평가"
)
UNRELATED = re.compile(
    r"혈관내혈압|마네킹|간호.*실습|해저케이블|재료시험|인장시험|신율|하지근력\s*운동"
)
NON_HEALTH_TITLE = re.compile(r"신율계|혈압\s*측정\s*실습용\s*팔\s*모형")
HEALTH_CODES = {
    "4218160201", "4921180901", "4921189001", "4921182001",
    "4111450301", "4218152301", "4218172101", "4218172201",
}
MIXED = re.compile(r"(?:[2-9]|[1-9]\d+)\s*종|(?:\s|기|계)외(?:\s|[)\]]|$)|재활운동\s*기자재|체력인증센터.*측정\s*장비")
MIXED_NOTE = "여러 장비 묶음, 금액은 체성분 장비만의 값이 아님"
ENCODED_ROW = re.compile(r"\[(\d+\^.*?)\](?=\s*(?:,?\s*\[\d+\^|$))")
PRODUCT_ENTRY = re.compile(r"\[\d+\^(\d{10})\^([^^\]]+)\]")
BID_NUMBER = re.compile(r"([A-Z]\d{2}BK\d{8}|\d{11})(?:\d{3})?")
ID = re.compile(r"[0-9A-Za-z-]+")
PHONE = re.compile(
    r"(?<![\dA-Za-z-])(?:\+?82[-. ()]*(?:\(0\)[-. ()]*)?|0)\d{1,2}[-. ()]+\d{3,4}[-. ()]+\d{4}(?!\d)"
    r"|(?<![\dA-Za-z-])01[016789]\d{7,8}(?!\d)|(?<!\d)1[568]\d{2}[-. ]\d{4}(?!\d)"
)
MAIL = re.compile(r"[\w.+%-]+(?:@|%40)[\w.-]+\.[A-Za-z]{2,}")
ROLE_NAME = re.compile(
    r"((?:대표(?:이사|자)|집행관|담당자(?:명)?|담당(?:주무관|관))\s*[:：=]\s*)[가-힣A-Za-z·]{2,15}(?![\w])"
)
PRIVATE_NAME = re.compile(r"(?:ofcl|chrg|exctv|crdtr|rprs?nt|repres|brffc).*(?:nm|name)$", re.I)
RESTRICTION = re.compile(r"(?:RgnLmt|indstrytyLmt|^bidPrtcptLmtYn$|^prdctClsfcLmtYn$)", re.I)
ATTACHMENT = re.compile(r"(?:ntceSpecDocUrl|ntceSpecFileNm|specDocFileUrl|specDocFileNm)\d+|stdNtceDocUrl")
INSTITUTION_NAMES = {
    "dminsttNm", "ntceInsttNm", "orderInsttNm", "rlDminsttNm", "bidDminsttNm", "bfSpecDminsttNm",
    "bfSpecNtceInsttNm", "demandInsttNm", "계약기관", "계약수요기관",
}
SOURCE_FIELDS = INSTITUTION_NAMES | REF_FIELDS.keys() | {
    "ntceInsttCd", "dminsttCd", "orderInsttCd", "rlDminsttCd", "bidDminsttCd",
    "bidNtceOrd", "bidClseDt", "opengDt", "opninRgstClseDt", "asignBdgtAmt", "presmptPrce",
    "sumOrderAmt", "prdctDtlList", "purchsObjPrdctList", "dtilPrdctClsfcNo", "dtilPrdctClsfcNoNm",
    "prdctClsfcNoNm", "prdctSpecNm", "specCntnts", "prdctQty", "qtyCntnts", "prdctUnit", "unit",
    "cntrctMthdNm", "cntrctCnclsMthdNm", "bidMethdNm", "bidMthdNm", "ntceKindNm",
    "개찰일", "낙찰금액", "계약금액", "계약방법", "낙찰업체", "계약업체",
} | {field for fields in RECORD_FIELDS.values() for field in fields}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path, data):
    # 파일 하나는 직렬화와 쓰기가 모두 끝난 뒤 교체한다.
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    temporary = NamedTemporaryFile(dir=path.parent, delete=False)
    temp_path = Path(temporary.name)
    try:
        with temporary:
            temporary.write(payload.encode("utf-8"))
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


def redact(value, names=()):
    value = MAIL.sub("[가림]", PHONE.sub("[가림]", value))
    for name in names:
        value = value.replace(name, "[가림]")
    return ROLE_NAME.sub(r"\1[가림]", value).strip()


def source_fields(row, names):
    return {key: redact(value, () if key in INSTITUTION_NAMES else names) if isinstance(value, str) else value
            for key, value in row.items()
            if key in SOURCE_FIELDS or RESTRICTION.search(key) or ATTACHMENT.fullmatch(key)}


def encoded_rows(value, field):
    if not value:
        return []
    value = str(value).strip()
    if field == "cntrctInfoList" and ID.fullmatch(value.strip("[]")):
        return [[value.strip("[]")]]
    if ENCODED_ROW.sub("", value).strip(", \t\r\n"):
        raise ValueError(f"{field} 목록 형식 확인 필요")
    return [entry.split("^") for entry in ENCODED_ROW.findall(value)]


def identity(kind, number, revision="", sequence=""):
    return kind, number, revision, sequence


def validated_id(value, field):
    identifier = str(value or "").strip()
    if not ID.fullmatch(identifier):
        raise ValueError(f"{field} 식별 번호 확인 필요")
    return identifier


def variants(row, kind, id_field):
    number = validated_id(row.get(id_field), id_field)
    revision = ""
    if id_field == "bidNtceNo":
        revision = str(row.get("bidNtceOrd") or "000").zfill(3)
        if not revision.isdecimal():
            raise ValueError("bidNtceOrd 차수 확인 필요")
    awards = encoded_rows(row.get("bidwinrInfoList"), "bidwinrInfoList") if kind == "계약과정통합" else []
    names = {str(value).strip() for key, value in row.items() if value and PRIVATE_NAME.search(key)}
    names.update(award[3].strip() for award in awards if len(award) == 8)
    names = sorted((name for name in names if name not in {"", "-", "[가림]"}), key=lambda name: (-len(name), name))
    clean = source_fields(row, names)
    yield identity(kind, number, revision), clean
    if kind != "계약과정통합":
        return
    for award in awards:
        if len(award) != 8:
            raise ValueError("bidwinrInfoList 낙찰 필드 수 확인 필요")
        sequence, vendor, _, _, amount, _, _, opened = award
        number_in_list = validated_id(sequence, "낙찰 순번")
        yield identity("낙찰", number, revision, number_in_list), clean | {
            "낙찰업체": redact(vendor, names), "낙찰금액": amount, "개찰일": opened,
        }
    for contract in encoded_rows(row.get("cntrctInfoList"), "cntrctInfoList"):
        if len(contract) not in {1, 2, 8}:
            raise ValueError("cntrctInfoList 계약 필드 수 확인 필요")
        contract_no = validated_id(contract[min(len(contract) - 1, 1)], "계약번호")
        details = {}
        if len(contract) == 8:
            _, _, title, agency, buyer, method, amount, day = contract
            details = {
                "계약명": redact(title, names), "계약기관": redact(agency), "계약수요기관": redact(buyer),
                "계약방법": redact(method, names), "계약금액": amount, "계약일": day,
            }
        yield identity("계약", contract_no), clean | details


def raw_paths(raw, extra_raw=None):
    for root in (raw, extra_raw):
        if root is not None:
            for path in sorted(root.glob("*/g2b_*.json"), key=lambda p: (p.parent.name, "institution_repair" in p.name, p.name)):
                yield root, path


def collect(raw, extra_raw=None):
    paths = list(raw_paths(raw, extra_raw))
    if not paths:
        raise ValueError("data/raw에서 나라장터 원본 파일을 찾지 못했습니다.")
    files, merged, sources, warnings = [], {}, defaultdict(set), defaultdict(set)
    raw_counts, extracted_counts, contract_notices = Counter(), Counter(), defaultdict(set)
    for root, path in paths:
        prefix = "data/raw" if root == raw else "live/raw"
        filename = (Path(prefix) / path.relative_to(root)).as_posix()
        files.append(filename)
        data = read_json(path)
        service = next((part for part in urlsplit(data["API"]).path.split("/") if part in APIS), None)
        if service is None:
            raise ValueError(f"{filename}의 나라장터 API 확인 필요")
        kind, id_field = APIS[service]
        raw_counts[kind] += len(data["자료"])
        for row in data["자료"]:
            try:
                for key, fields in variants(row, kind, id_field):
                    extracted_counts[key[0]] += 1
                    sources[key].add(filename)
                    previous = merged.setdefault(key, {})
                    warnings[key].update(field for field, value in fields.items()
                                         if field in previous and previous[field] != value)
                    previous.update(fields)
                    if key[0] == "계약":
                        contract_notices[key].add((fields["bidNtceNo"], fields.get("bidNtceOrd") or "000"))
            except ValueError as error:
                raise ValueError(f"{filename}의 자료 확인 필요 ({error})") from None
    return files, merged, sources, warnings, raw_counts, extracted_counts, contract_notices


def classify(title_field, title, products, spec_field, row):
    title_evidence = [(title_field, title)] if title else []
    product_evidence = [(field, name or code, original) for code, name, field, original in products]
    spec = row.get(spec_field) or ""
    text = " ".join((title, spec, *(value for _, value, _ in product_evidence)))
    if NON_PURCHASE.search(title) or NON_HEALTH_TITLE.search(title):
        warning = "개발·연구 발주로, 측정장비 구매 확인 필요" if NON_PURCHASE.search(title) else "제목과 세부품명이 가리키는 물품 확인 필요"
        return "제외", None, [{"필드": title_field, "값": title}], warning
    blocked = [(field, value) for field, value in title_evidence if EXCLUDED.search(value)]
    if spec and EXCLUDED.search(spec):
        blocked.append((spec_field, spec))
    direct_products = [product for product in products
                       if product[0] == "4218270501"
                       or (DIRECT.search(product[1]) and not UNRELATED.search(product[1]))]
    blocked.extend((field, original) for code, name, field, original in products
                   if EXCLUDED.search(name or code)
                   and (not direct_products or (code, name, field, original) in direct_products))
    mixed = len({code or name for code, name, _, _ in products}) > 1 or bool(MIXED.search(f"{title} {spec}"))
    bundle = HOME.search(title) and (
        PERSONAL_DEVICE.search(text) or re.search(r"디바이스|건강\s*측정\s*기기", title)
        or ("물품" in title and not DIRECT.search(title))
    )
    if blocked:
        category, group, evidence = "제외", None, blocked
    elif bundle or (mixed and PERSONAL_DEVICE.search(text) and re.search(r"건강\s*관리|가정용", title)):
        category, group, evidence = "참고", "어르신·방문 건강관리 사업", title_evidence
        evidence += [(f, original) for f, name, original in product_evidence if PERSONAL_DEVICE.search(name)]
    else:
        direct = [(field, title) for field, _ in title_evidence
                  if DIRECT.search(title) and not UNRELATED.search(title)]
        direct += [(field, original) for _, _, field, original in direct_products]
        other = [(field, title) for field, _ in title_evidence if OTHER.search(title) and not UNRELATED.search(title)]
        other += [(field, original) for code, name, field, original in products
                  if code in HEALTH_CODES or (OTHER.search(name) and not UNRELATED.search(name))]
        if direct:
            category, group, evidence = "직접", "체성분 측정", direct
        elif other:
            category, group, evidence = "참고", "체력시험·체력측정" if re.search(r"체력|악력|근력", text) else "건강 측정 장비", other
        else:
            category, group, evidence = "제외", None, []
    note = MIXED_NOTE if category == "직접" and mixed else None
    if not evidence:
        if spec and DIRECT.search(spec):
            note = "규격에 체성분 표현이 있으나 공고명과 품목에서 장비 확인 필요"
            evidence.append((spec_field, spec))
        elif not products and title:
            note = "품목 확인 필요"
        evidence.extend(title_evidence)
    return category, group, [{"필드": f, "값": v} for f, v in dict.fromkeys(evidence)], note


def product_entries(kind, row):
    field = {"사전규격": "prdctDtlList", "입찰공고": "purchsObjPrdctList"}.get(kind)
    entries = [(m[1], m[2], field, m[0]) for m in PRODUCT_ENTRY.finditer(row.get(field) or "")]
    code, name = row.get("dtilPrdctClsfcNo"), row.get("dtilPrdctClsfcNoNm")
    name_field = "dtilPrdctClsfcNoNm"
    if not name and kind == "발주계획":
        name, name_field = row.get("prdctClsfcNoNm"), "prdctClsfcNoNm"
    if code:
        entries.append((code, name, "dtilPrdctClsfcNo", code))
    if name:
        entries.append((code, name, name_field, name))
    return entries


def positive_amount(value):
    digits = str(value or "").replace(",", "").strip()
    return int(digits) if digits.isdecimal() and int(digits) > 0 else None


def details_link(route, **parameters):
    return f"https://www.g2b.go.kr/link/{route}/single/?{urlencode(parameters)}"


def attachments(row):
    files = []
    for url_field, name_field, length in (("ntceSpecDocUrl", "ntceSpecFileNm", 9),
                                          ("specDocFileUrl", "specDocFileNm", 5)):
        for index in range(1, length + 1):
            link = row.get(f"{url_field}{index}")
            if link:
                query = parse_qs(urlsplit(link).query)
                name = row.get(f"{name_field}{index}") or next(iter(query.get("fileNm", ())), None)
                files.append({"이름": name, "링크": link})
    if row.get("stdNtceDocUrl") and all(f["링크"] != row["stdNtceDocUrl"] for f in files):
        files.append({"이름": None, "링크": row["stdNtceDocUrl"]})
    return files


def reference_numbers(field, value):
    for piece in re.split(r"[,\s]+", str(value)):
        if field in {"bidNtceNoList", "bidNtceNo", "befBidBbancNo"}:
            match = BID_NUMBER.fullmatch(piece)
            if match:
                yield match[1]
        elif ID.fullmatch(piece):
            yield piece


def record(key, row, files, conflicts, bids_for_contract):
    kind, number, revision, sequence = key
    title_field, date_field, url_field = RECORD_FIELDS[kind]
    stage_date = (row.get(date_field) or "").strip()
    stage_date = stage_date if stage_date and stage_date != "-" else None
    if kind == "계약" and not row.get(title_field):
        title_field = "bidNtceNm"
    title = row.get(title_field) or ""
    spec_field = "specCntnts" if kind == "발주계획" else "prdctSpecNm"
    products = product_entries(kind, row)
    category, group, evidence, note = classify(title_field, title, products, spec_field, row)
    goods = dict.fromkeys((code, name) for code, name, _, _ in products)
    named_codes = {code for code, name in goods if name}
    amount_fields = {
        "발주계획": (("sumOrderAmt", "발주금액"),), "사전규격": (("asignBdgtAmt", "배정예산"),),
        "입찰공고": (("asignBdgtAmt", "배정예산"), ("presmptPrce", "추정가격")),
        "낙찰": (("낙찰금액", "낙찰금액"),), "계약": (("계약금액", "계약금액"),),
    }[kind]
    amount = None
    amount_type = amount_fields[0][1]
    for amount_field, label in amount_fields:
        amount = positive_amount(row.get(amount_field))
        if amount is not None:
            amount_type = label
            break

    cautions = [note] if note else []
    if conflicts:
        cautions.append("원본 값 차이. 최신 폴더, 같은 날은 파일 처리 순서에 따라 적용함 (" +
                        ", ".join(sorted(conflicts)) + ")")
    if amount is None:
        cautions.append("금액 공개 안 됨")
    if kind == "계약" and stage_date is None:
        cautions.append("계약일 없음")
    if kind == "계약" and not row.get("계약업체"):
        cautions.append("계약 업체 확인 필요")
    refs = {field: row[field] for field in REF_FIELDS if row.get(field) and
            (field != "bidNtceNo" or kind in {"낙찰", "계약"}) and
            (field != "orderPlanUntyNo" or kind != "발주계획") and
            (field != "bfSpecRgstNo" or kind != "사전규격")}
    if kind in {"낙찰", "계약"}:
        refs["bidNtceOrd"] = row.get("bidNtceOrd") or "000"
    if len(bids_for_contract) > 1:
        refs["공고번호_차수"] = [{"bidNtceNo": no, "bidNtceOrd": order}
                            for no, order in sorted(bids_for_contract)]
        refs["bidNtceNo"] = ",".join(sorted({no for no, _ in bids_for_contract}))

    files_attached = attachments(row)
    link = row.get(url_field)
    if not link and kind == "발주계획":
        link = details_link("PRPA015_01", oderPlanNo=number)
    if not link and kind in {"입찰공고", "낙찰", "계약"}:
        link = details_link("PNPE027_01", bidPbancNo=row["bidNtceNo"],
                            bidPbancOrd=str(row.get("bidNtceOrd") or "000").zfill(3))
        if kind != "입찰공고":
            cautions.append("연결된 입찰공고 상세 링크")
    if not link and kind == "사전규격":
        # shortcut: 사전규격 상세 URL이 없으면 원본 첨부를 쓴다. 응답에 상세 URL이 생기면 그 값을 우선한다.
        link = files_attached[0]["링크"] if files_attached else None
        cautions.append("사전규격 상세 링크 확인 필요" + (" (원본 첨부 링크)" if link else ""))

    return {
        "종류": kind, "번호": number, "차수": revision or None,
        **({"순번": sequence} if sequence else {}),
        "날짜": stage_date,
        "마감일": (row.get("bidClseDt") or row.get("opengDt") or None) if kind == "입찰공고"
        else (row.get("opninRgstClseDt") or None) if kind == "사전규격" else None,
        "공고기관": row.get("ntceInsttNm") or (row.get("orderInsttNm") if kind == "사전규격" else None),
        "수요기관": row.get("계약수요기관") or row.get("dminsttNm") or row.get("rlDminsttNm")
        or row.get("bidDminsttNm") or row.get("bfSpecDminsttNm") or row.get("demandInsttNm") or None,
        "발주기관": (row.get("계약기관") if kind == "계약" else None) or row.get("orderInsttNm") or None,
        "기관코드": {role: row[field] for role, field in (
            ("공고기관", "ntceInsttCd"), ("수요기관", "dminsttCd"), ("수요기관", "rlDminsttCd"),
            ("수요기관", "bidDminsttCd"), ("발주기관", "orderInsttCd"),
        ) if row.get(field)},
        "제목": title or None,
        "품목": [{"번호": code, "품명": name} for code, name in goods if name or code not in named_codes],
        "규격": row.get(spec_field) or None, "수량": row.get("prdctQty") or row.get("qtyCntnts") or None,
        "금액": amount, "금액_종류": amount_type, "업체": row.get("계약업체") or row.get("낙찰업체") or None,
        "이어진_번호": refs, "계약방법": row.get("계약방법") or row.get("cntrctCnclsMthdNm") or row.get("cntrctMthdNm") or None,
        "참가제한": {field: value for field, value in sorted(row.items()) if value and RESTRICTION.search(field)},
        "원문": link, "첨부": files_attached, "구분": category, "묶음": group, "품목_근거": evidence,
        "출처_파일": sorted(files), "주의": cautions,
    }


def stage_key(stage):
    return identity(stage["종류"], stage["번호"], stage.get("차수") or "", stage.get("순번") or "")


def stage_order(stage):
    return (stage["날짜"] is None, stage["날짜"] or "", KINDS.index(stage["종류"]), stage_key(stage))


def purchase_id(stage):
    return "-".join(filter(None, stage_key(stage)))


def product_relevance(stages):
    texts = [("품목명", item["품명"]) for s in stages for item in s["품목"] if item.get("품명")]
    texts += [("제목", s["제목"]) for s in stages if s["제목"]]
    texts += [("규격", s["규격"]) for s in stages if s["규격"]]
    combined = " ".join(value for _, value in texts)
    material = re.search(r"비디오\s*신장계|신율계|\bDIC\b|extensometer|\bDCPD\b|재료\s*시험|인장\s*시험", combined, re.I)
    ambiguous_height = re.search(r"공동실험실습관|기초과학연구|디지털측정기기", combined) and "신장계" in combined
    circular = re.search(r"순환식.*(?:체력|종목)|(?:체력|종목).*순환식", combined)
    patterns = (
        (BODY_COMPOSITION, DIRECT.pattern),
        ("자동혈압계(BPBIO·KOROT)", r"자동\s*(?:전자)?\s*혈압|전자\s*혈압|혈압\s*자동\s*측정|BPBIO|KOROT"),
        ("신장·체중계(BSM·PUSH)", r"신장\s*체중|체중\s*신장|신장계|신장\s*측정"),
        ("체중계(InBody Dial·H2)", r"(?<!신장)체중계"),
        ("스마트밴드(InBodyBAND)", r"스마트\s*밴드|손목\s*활동량계|(?<!워치또는)활동량계"),
        ("악력계(InGrip)", r"악력계|악력기"),
        ("하체 근력 측정(IB-LS)", r"등척성.{0,15}하체.{0,15}근력|하체.{0,15}등척성"),
        ("균형 측정(FRA510S)", r"(?<!자율신경 )균형\s*(?:능력|측정|평가|검사|훈련)|밸런스\s*(?:측정|평가)"),
    )
    families = []
    for family, pattern in patterns:
        if (material or ambiguous_height) and family.startswith("신장"):
            continue
        for field, value in texts:
            if re.search(pattern, value, re.I):
                families.append({"제품군": family, "근거_필드": field, "근거": value})
                break
    uncertain = ambiguous_height or re.search(r"혈압계|스마트\s*워치|종합\s*체력|체력\s*(?:측정|진단)|동맥경화|맥파|운동성\s*시험|근력\s*측정|신체\s*계측|신체검사용", combined)
    excluded = re.search(r"동물\s*용(?!개별전기자극기)|실험\s*동물|(?:기초\s*연구|개발|설계)\s*용역|(?:시제품|시작품)\s*(?:제작|개발)|동맥경화용제|골밀도|이중\s*X.?선|\bDEXA\b|(?<![A-Za-z])CT(?![A-Za-z])|딥캐치|DeepCatch", combined, re.I)
    if excluded and not any(stage["구분"] == "직접" for stage in stages):
        return [], "없음"
    if families:
        return families, "있음"
    if circular or material or re.search(r"아네로이드|수은\s*혈압|혈압\s*측정\s*(?:용)?\s*(?:팔)?\s*모형|지면반력|등속성|혀\s*근력", combined):
        return [], "없음"
    return [], "확인 필요" if uncertain else "없음"


def grouped_records(records, merged, sources, contract_notices):
    parents = {}

    def root(key):
        parents.setdefault(key, key)
        while parents[key] != key:
            parents[key] = parents[parents[key]]
            key = parents[key]
        return key

    def join(left, right):
        parents[root(right)] = root(left)

    for (kind, number, revision, sequence), row in sorted(merged.items()):
        if kind in {"계약과정통합", "낙찰"}:
            node = ("입찰공고", number)
        else:
            node = (kind, number)
        for field, target_kind in REF_FIELDS.items():
            if target_kind == "조달요청" or not row.get(field):
                continue
            for target in reference_numbers(field, row[field]):
                join(node, (target_kind, target))
        for notice_no, _ in contract_notices.get(identity(kind, number, revision, sequence), ()):
            join(node, ("입찰공고", notice_no))

    groups = defaultdict(list)
    for item in records:
        kind = "입찰공고" if item["종류"] == "낙찰" else item["종류"]
        groups[root((kind, item["번호"]))].append(item)

    bridges = defaultdict(list)
    for key, row in sorted(merged.items()):
        kind, number, revision, _ = key
        if kind != "계약과정통합":
            continue
        bid = merged.get(identity("입찰공고", number, revision), {})
        links = {field: row[field] for field in ("orderPlanUntyNo", "bfSpecRgstNo")
                 if row.get(field) and row[field] != bid.get(field)}
        if row.get("orderPlanNo") and row["orderPlanNo"] not in {bid.get("orderPlanUntyNo"), links.get("orderPlanUntyNo")}:
            links["orderPlanNo"] = row["orderPlanNo"]
        if links:
            bridges[root(("입찰공고", number))].append({"번호": number, "차수": revision,
                                                     "이어진_번호": links, "출처_파일": sorted(sources[key])})
    return sorted(((sorted(group, key=stage_order), bridges[key]) for key, group in groups.items()),
                  key=lambda group: stage_order(group[0][0]))


def purchase_result(stages, merged, cutoff):
    notices, superseded = {}, set()
    day = cutoff.isoformat()
    published = [stage for stage in stages if not stage["날짜"] or stage["날짜"][:10] <= day]
    for stage in published:
        if stage["종류"] == "입찰공고":
            number = stage["번호"]
            if number not in notices or int(stage["차수"]) > int(notices[number]["차수"]):
                notices[number] = stage
    cutoff_time = datetime.combine(cutoff, datetime.min.time())
    for stage in notices.values():
        previous = stage["이어진_번호"].get("befBidBbancNo")
        if previous:
            superseded.update(reference_numbers("befBidBbancNo", previous))
    relevant = [stage for no, stage in notices.items() if no not in superseded
                and not re.search(r"취소|삭제", merged[stage_key(stage)].get("ntceKindNm") or "")]
    if not notices:
        relevant = [stage for stage in published if stage["종류"] == "사전규격"]
    deadlines = [stage["마감일"] for stage in relevant if stage["마감일"]]
    if any(datetime.fromisoformat(deadline) > cutoff_time for deadline in deadlines):
        return "진행 중", []
    return "계약 미확인", ([] if deadlines else ["판정에 쓸 마감일 없음"])


def build_purchases(records, merged, sources, contract_notices, previous, cutoff):
    existing = {stage_key(stage): old["구매건_id"] for old in previous for stage in old["단계"]}
    by_id = {old["구매건_id"]: old for old in previous}
    groups = grouped_records(records, merged, sources, contract_notices)
    owners = defaultdict(list)
    for index, (stages, _) in enumerate(groups):
        for old_id, count in Counter(existing[stage_key(s)] for s in stages if stage_key(s) in existing).items():
            anchor = any(purchase_id(stage) == old_id for stage in stages)
            owners[old_id].append((not anchor, -count, index))
    inherited = defaultdict(list)
    for old_id, options in owners.items():
        inherited[min(options)[2]].append(old_id)

    purchases, by_title = [], defaultdict(set)
    for index, (stages, bridges) in enumerate(groups):
        available = sorted(inherited[index], key=lambda old_id: (by_id[old_id]["첫_날짜"] or "9999", old_id))
        primary = available[0] if available else purchase_id(stages[0])
        aliases = set(available[1:]) | {alias for old_id in available for alias in by_id[old_id].get("이전_구매건_id", [])}
        notices = [stage for stage in stages if stage["종류"] == "입찰공고"]
        contracts = [stage for stage in stages if stage["종류"] == "계약"]
        awards = [stage for stage in stages if stage["종류"] == "낙찰"]
        vendors = sorted({stage["업체"] for stage in (contracts + awards) if stage["업체"]})
        dates = [stage["날짜"] for stage in stages if stage["날짜"]]
        fields = {field: next((stage[field] for stage in (notices + stages) if stage[field]), None)
                  for field in ("수요기관", "발주기관", "제목")}
        total = None
        notes = []
        if contracts:
            result = "계약 확인"
            if all(stage["금액"] is not None for stage in contracts):
                total = sum(stage["금액"] for stage in contracts)
            else:
                notes.append("계약금액을 확인하지 못한 단계가 있음")
            if vendors and not any(stage["업체"] for stage in contracts):
                notes.append("업체는 낙찰 자료에서 확인함")
        elif awards:
            result = "낙찰 확인"
        else:
            result, notes = purchase_result(stages, merged, cutoff)
        if any(MIXED_NOTE in stage["주의"] for stage in stages):
            notes.append(MIXED_NOTE)
        purchase = {
            "구매건_id": primary, **fields,
            "구분": max((stage["구분"] for stage in stages), key=CLASS_RANK.get),
            "단계": [{key: stage[key] for key in ("종류", "번호", "차수", "순번", "날짜") if key in stage}
                   | {"연결": "확정" if len(stages) > 1 else None} for stage in stages],
            "결과": result, "첫_날짜": dates[0] if dates else None, "마지막_날짜": dates[-1] if dates else None,
            "계약금액": total, "업체": vendors, "후보_연결": [], "주의": notes,
        }
        families, relevance = product_relevance(stages)
        purchase["관련_제품군"] = families
        purchase["관련_상태"] = relevance
        if purchase["구분"] != "직접":
            purchase["구분"] = "제외" if relevance == "없음" else "참고"
            if relevance == "없음":
                purchase["주의"].append("같은 종류의 인바디 제품에 해당하는 구매 품목을 확인하지 못함")
        if aliases:
            purchase["이전_구매건_id"] = sorted(aliases)
        if bridges:
            purchase["계약과정_연결_근거"] = bridges
        purchases.append(purchase)
        for stage in stages:
            if stage["수요기관"] and stage["제목"] and "[가림]" not in stage["수요기관"]:
                by_title[(" ".join(stage["수요기관"].split()), " ".join(stage["제목"].split()))].add(primary)

    matches = defaultdict(set)
    for ids in by_title.values():
        for left, right in combinations(sorted(ids), 2):
            matches[left].add(right)
            matches[right].add(left)
    for purchase in purchases:
        purchase["후보_연결"] = [{"구매건_id": match, "근거": "수요기관과 제목 일치"}
                             for match in sorted(matches[purchase["구매건_id"]])]
    return purchases


def apply_attachment_results(purchases, records, attachments, cutoff):
    record_index = {stage_key(record): record for record in records}
    inspected = {(stage_key(row), row["링크"]): row for row in attachments}
    day = cutoff.isoformat()
    for purchase in purchases:
        previous = purchase.pop("첨부_확인", None)
        if purchase["구분"] == "제외" or (purchase["구분"] == "직접" and previous is None):
            continue
        if previous and previous["상태"] == "있음":
            # build는 이미 승격된 구매도 원본 필드에서 다시 판정한다.
            stages = [record_index[stage_key(stage)] for stage in purchase["단계"]]
            purchase["구분"] = "참고"
            purchase["관련_제품군"], purchase["관련_상태"] = product_relevance(stages)
        evidence, reasons = [], set()
        eligible = 0
        has_published_stage = False
        for stage in purchase["단계"]:
            if stage["종류"] not in ATTACHMENT_KINDS:
                continue
            identity = stage_key(stage)
            files = record_index[identity]["첨부"]
            if not stage["날짜"]:
                if files:
                    reasons.add("공개일 확인 불가")
                continue
            if stage["날짜"][:10] > day:
                continue
            has_published_stage = True
            eligible += len(files)
            for item in files:
                row = inspected.get((identity, item["링크"]))
                if not row or "체성분_근거" not in row:
                    reasons.add("첨부 미확인")
                    continue
                if row["체성분_근거"]:
                    evidence.append({field: row[field] for field in
                                     ("종류", "번호", "차수", "파일이름", "파일이름_출처", "링크") if field in row}
                                    | {"날짜": stage["날짜"], "문장": row["체성분_근거"]})
                if row["상태"] != "읽음":
                    reasons.add(row["상태"])
                if row.get("일부_읽기_실패"):
                    reasons.add("압축파일 일부 읽기 실패")
                if row.get("압축_내부_미확인"):
                    reasons.add("기존 압축 추출의 내부 파일 읽기 결과 없음")
        if not eligible:
            reasons.add("첨부 없음" if has_published_stage else "기준일까지 공개된 사전규격·입찰공고 첨부 없음")
        if evidence:
            purchase["첨부_확인"] = {"상태": "있음", "근거": evidence}
            purchase["구분"] = "직접"
            purchase["관련_상태"] = "있음"
            if not any(f["제품군"] == BODY_COMPOSITION for f in purchase["관련_제품군"]):
                purchase["관련_제품군"].insert(0, {"제품군": BODY_COMPOSITION, "근거_필드": "첨부",
                                                 "근거": evidence[0]["문장"]})
        elif reasons:
            purchase["첨부_확인"] = {"상태": "확인 불가", "이유": sorted(reasons)}
        else:
            purchase["첨부_확인"] = {"상태": "없음"}


def run(raw, output, cutoff, *, extra_raw=None):
    files, merged, sources, conflicts, raw_counts, extracted_counts, contract_notices = collect(raw, extra_raw)
    records = [record(key, merged[key], sources[key], conflicts[key], contract_notices.get(key, ()))
               for key in sorted(merged) if key[0] in KINDS]
    records.sort(key=stage_order)
    previous_path = output / PURCHASES
    previous = read_json(previous_path)["자료"] if previous_path.is_file() else []
    purchases = build_purchases(records, merged, sources, contract_notices, previous, cutoff)
    attachment_path = output / ATTACHMENTS
    attachments = read_json(attachment_path)["자료"] if attachment_path.is_file() else []
    apply_attachment_results(purchases, records, attachments, cutoff)
    output.mkdir(parents=True, exist_ok=True)
    for name, description, rows in (
        (RECORDS, "나라장터 4종 API에서 모은 발주계획, 사전규격, 입찰공고, 낙찰, 계약 자료", records),
        (PURCHASES, "원본 번호로 이은 나라장터 구매 건. 별도 검토가 필요한 연결은 후보로 표시", purchases),
    ):
        write_json(output / name, {"기준일": cutoff.isoformat(), "설명": description,
                                  "입력_파일": files, "건수": len(rows), "자료": rows})
    return files, raw_counts, extracted_counts, records, purchases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    today = datetime.now(timezone(timedelta(hours=9))).date()
    parser.add_argument("--기준일", "--as-of", type=date.fromisoformat, default=today, metavar="YYYY-MM-DD",
                        help="진행 중 판정 기준일. 기본값은 실행한 날의 한국 날짜")
    args = parser.parse_args()
    files, raw_counts, extracted_counts, records, purchases = run(
        ROOT / "data" / "raw", ROOT / "data" / "processed", args.기준일,
    )
    print(f"입력 파일 {len(files)}개, 원본 행 {raw_counts.total()}개")
    print(f"단계 항목 {sum(extracted_counts[k] for k in KINDS)}개 → 고유 자료 {len(records)}건")
    counts = Counter(item["종류"] for item in records)
    print(", ".join(f"{kind} {counts[kind]}건" for kind in KINDS))
    print(f"구매 건 {len(purchases)}건")


if __name__ == "__main__":
    main()
