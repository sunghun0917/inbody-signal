"""data/raw의 API 원본과 DB에 넣을 자료를 사람이 읽는 CSV로 바꾼다. 같은 자료는 나중에 받은 것 하나만 남긴다."""

import csv
import json
import re
from pathlib import Path

from g2b_merge import ENCODED_ROW, PRODUCT_ENTRY

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw"
OUT = ROOT / "data/processed/csv"
LOCAL = ROOT / "data/local/g2b-attach"
FOUND = ("구매이유", "사업명", "대상", "설치장소·사용부서", "예산·기초금액", "수량", "납품기한", "참가제한",
         "특정제품명", "측정방식", "주파수", "측정부위", "요구기능", "인증")
FEATURES = ("기관유형", "목적", "변화", "대상", "장소", "사업", "장비")
FIRST = ("DB 저장", "자료 출처", "분류", "종류", "기관", "지역", "구매 내용", "관련 인바디 제품", "관련 상태", "결과",
         "계약금액(원)", "업체", "제품회사", "진행 단계와 금액", "웹 사례 진행 단계", *(f"특징: {name}" for name in FEATURES))
LAST = ("근거 문장", "주의", "링크", "원문 링크 전체", "구매건 번호", "다른 번호")


def load(prefix, keys):
    rows = {}
    for path in sorted(RAW.glob(f"*/{prefix}*.json")):
        for row in json.loads(path.read_text(encoding="utf-8"))["자료"]:
            rows[tuple(row.get(k) for k in keys)] = row
    return list(rows.values())


def money(value):
    number = float(value or 0)
    return int(number) if number else "공개 안 됨"


def products(value):
    return ", ".join(name for _, name in PRODUCT_ENTRY.findall(value or ""))


def day(value):
    digits = re.sub(r"\D", "", value or "")
    return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}" if len(digits) >= 8 else ""


def entries(value):
    return [item.split("^") for item in ENCODED_ROW.findall(value or "")]


def save(name, rows):
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / name).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"{name}: {len(rows)}행")


def read(name):
    return json.loads((ROOT / f"data/processed/{name}.json").read_text(encoding="utf-8"))["자료"]


def joined(values, mark=" / "):
    return mark.join(dict.fromkeys(str(v) for v in values if v))


def label(value):
    """장비 값은 '회사 모델 [확인 수준]'으로 적는다."""
    if isinstance(value, str):
        return value
    return " ".join(filter(None, (value["회사"], value["모델"], f'[{value["확인수준"]}]')))


def steps(stages):
    """(단계, 날짜, 금액, 금액 종류, 연결) 목록을 한 칸에 순서대로 적는다."""
    return " → ".join(
        f"{name} {day(date) or '날짜 없음'}" + (f" {int(float(won)):,}원({kind})" if won else "")
        + (" [후보]" if link == "후보" else "") for name, date, won, kind, link in stages)


def integrated(g2b_rows, local_news):
    """DB에 넣을 자료를 한 표로 모은다. 나라장터와 같은 건으로 확인된 웹 사례는 그 행에 합친다."""
    places = {name: o["시도"] for o in read("organizations") for name in (o["이름"], *o["다른_표기"])}
    owner = {}
    for p in read("g2b-purchases"):
        for step in p["단계"]:
            owner[step["번호"]] = p["구매건_id"]
    facts, same, web = {}, {}, []
    for p in read("purchase-events"):
        linked = list(dict.fromkeys(owner[s["근거"]] for s in p["단계"] if s["근거"] in owner and s["연결"] == "확정"))
        if linked:
            for target in linked:
                same.setdefault(target, []).append(p)
        elif p["사례번호"]:
            web.append(p)
        else:
            raise ValueError(f"나라장터 구매와 이어지지 않은 사건: {p['번호']}")
    alias = {}
    for target, events in same.items():
        for p in events:
            alias.setdefault(p["번호"], target)  # 구매 여러 건에 걸친 사례의 정보는 첫 구매에만 붙인다
    for f in read("features"):
        facts.setdefault(alias.get(f["대상"], f["대상"]), []).append(f)
    for item in read("g2b-attachments"):
        for info in item["정보"]:
            facts.setdefault(item["구매건_id"], []).append(info | {"원문": item["링크"], "첨부": True})

    def described(row, key, events=()):
        found = facts.get(key, [])
        features = {name: joined(label(f["값"]) + (" (해석)" if f["구분"] == "해석" else "") for f in found
                                 if f["항목"] == name and not f.get("첨부")) for name in FEATURES}
        return row | {"지역": row.get("지역") or places.get(row["기관"]),
                      **{f"특징: {name}": value for name, value in features.items()},
                      "근거 문장": joined([row.get("근거 문장"),
                                         *(f"[{f['항목']}] {f['근거']}" for f in found if f["근거"])], " | "),
                      "원문 링크 전체": joined([*row.get("원문 링크 전체", []), *(s["원문"] for e in events for s in e["단계"]),
                                          *(f["원문"] for f in found)], " | "),
                      "주의": joined([*row.get("주의", []), *(e["주의"] for e in events)], " | ")}

    rows = []
    for row in g2b_rows:
        key = row["구매건 번호"]
        events = same.get(key, [])
        cases = [e for e in events if e["사례번호"]]
        rows.append(described(row | {
            "DB 저장": "아니오" if row["분류"] == "관련 없음" else "예",
            "자료 출처": "나라장터+웹 사례" if cases else "나라장터", "종류": "구매",
            "제품회사": joined(e["제품회사"] for e in events),
            "웹 사례 진행 단계": " | ".join(steps((s["단계"], s["날짜"], s["금액"], "종류 확인 필요", s["연결"]) for s in e["단계"]) for e in cases),
            "다른 번호": joined(n for e in events for n in (e["번호"], e["사례번호"]))}, key, events))
    for p in web:
        rows.append(described({
            "DB 저장": "예", "자료 출처": "웹 사례", "종류": p["종류"], "분류": "웹 사례", "기관": p["기관"],
            "구매 내용": p["내용"], "결과": p["결과"], "제품회사": p["제품회사"],
            "진행 단계와 금액": steps((s["단계"], s["날짜"], s["금액"], "종류 확인 필요", s["연결"]) for s in p["단계"]),
            "링크": next((s["원문"] for s in reversed(p["단계"]) if s["원문"]), ""), "구매건 번호": p["번호"],
            "다른 번호": p["사례번호"]}, p["번호"], [p]))
        rows[-1]["근거 문장"] = joined([*(f"[{s['단계']}] {s['근거']}" for s in p["단계"] if s["근거"]), rows[-1]["근거 문장"]], " | ")
    for u in read("usage-evidence"):
        rows.append(described({
            "DB 저장": "예", "자료 출처": "활용 사례", "종류": "활용(구매 아님)", "분류": "활용 사례", "기관": u["기관_표기"],
            "구매 내용": u["해석"], "결과": "구매 확인 안 됨", "링크": u["원문"], "원문 링크 전체": [u["원문"]],
            "주의": [u["주의"]], "구매건 번호": u["번호"]}, u["번호"]))
        rows[-1]["근거 문장"] = joined([*(f"[사례 원문] {e}" for e in u["근거"]), rows[-1]["근거 문장"]], " | ")
    for n in local_news:
        rows.append({"DB 저장": "확인 대기", "자료 출처": "지자체 소식", "종류": "소식", "분류": "지자체 소식", "기관": n["지자체"],
                     "구매 내용": n["제목"], "결과": "원문 확인 전", "진행 단계와 금액": f"게시 {n['게시일']}",
                     "근거 문장": n["관련 문장"], "링크": n["링크"], "원문 링크 전체": n["링크"]})
    columns = list(dict.fromkeys([*FIRST, *(k for row in rows for k in row if k not in LAST), *LAST]))
    for row in rows:
        row["근거 문장"] = " ".join(row["근거 문장"].split())
    return [{k: row.get(k, "") for k in columns} for row in rows]


def main():
    merged = json.loads((ROOT / "data/processed/g2b-records.json").read_text(encoding="utf-8"))["자료"]
    names = {"직접": "체성분분석기", "참고": "다른 건강 측정 장비", "제외": "관련 없음"}
    kind = {(r["종류"], r["번호"], r["차수"] if r["종류"] == "입찰공고" else None): names[r["구분"]] for r in merged}
    attachments = []

    detail = {(r["종류"], r["번호"], r["차수"]): r for r in merged}
    found, received = {}, {}
    for item in read("g2b-attachments"):
        if item.get("바이트") and item.get("형식") != "HTML":
            received[item["링크"]] = item["파일이름"]
        for info in item["정보"]:
            value = info["값"] + (" (해석)" if info["구분"] == "해석" else "")
            found.setdefault((item["구매건_id"], info["항목"]), {})[value] = None
    rows = []
    for p in json.loads((ROOT / "data/processed/g2b-purchases.json").read_text(encoding="utf-8"))["자료"]:
        stages = [(step, detail[(step["종류"], step["번호"], step["차수"])]) for step in p["단계"]]
        row = {"분류": names[p["구분"]], "기관": p["수요기관"] or p["발주기관"], "구매 내용": p["제목"],
               "관련 인바디 제품": ", ".join(f'{f["제품군"]}와 같은 종류' for f in p["관련_제품군"]),
               "관련 상태": p["관련_상태"],
               "결과": p["결과"], "계약금액(원)": p["계약금액"], "업체": ", ".join(p["업체"]), "서류 수": len(stages)}
        review = p.get("첨부_확인", {})
        evidence = review.get("근거", [])
        row["첨부 확인"] = review.get("상태", "")
        row["첨부 확인 이유"] = joined(review.get("이유", []))
        for name in ("발주계획", "사전규격", "입찰공고", "낙찰", "계약"):
            row[f"{name} 날짜"] = " / ".join(day(s["날짜"]) or "날짜 없음" for s, _ in stages if s["종류"] == name)
        links = [r["원문"] for s, r in stages if s["종류"] in ("입찰공고", "발주계획", "사전규격") and r["원문"]]
        row |= {f"첨부: {name}": " / ".join(found.get((p["구매건_id"], name), ())) for name in FOUND}
        row["진행 단계와 금액"] = steps((s["종류"], s["날짜"], r["금액"], r["금액_종류"], s["연결"]) for s, r in stages)
        rows.append(row | {"링크": links[-1] if links else "", "구매건 번호": p["구매건_id"],
                           "근거 문장": joined((e["문장"] for e in evidence), " | "),
                           "원문 링크 전체": [r["원문"] for _, r in stages] + [e["링크"] for e in evidence],
                           "주의": [*p["주의"], *(w for _, r in stages for w in r["주의"])]})
    order = list(names.values())
    purchases = sorted(rows, key=lambda r: order.index(r["분류"]))

    plans = load("g2b_order_plan", ["orderPlanUntyNo"])
    save("1-발주계획.csv", [{
        "분류": kind[("발주계획", r["orderPlanUntyNo"], None)], "사업명": r["bizNm"], "발주기관": r["orderInsttNm"],
        "담당부서": r.get("deptNm"), "게시일": day(r["nticeDt"]), "발주예정": f'{r["orderYear"]}-{r["orderMnth"]}',
        "예상금액(원)": money(r["sumOrderAmt"]), "품목": r.get("dtilPrdctClsfcNoNm") or r.get("prdctClsfcNoNm"),
        "용도": r.get("usgCntnts"), "수량": r.get("qtyCntnts"), "첨부 있음": {"Y": "예", "N": "아니오"}[r["atchFileExistnceYn"].strip()],
        "이어진 공고번호": r.get("bidNtceNoList"), "발주계획번호": r["orderPlanUntyNo"], "링크": r["orderPlanDtlUrl"],
    } for r in plans])

    specs, rows = load("g2b_pre_spec", ["bfSpecRgstNo"]), []
    for r in specs:
        links = [r[k] for k in (f"specDocFileUrl{i}" for i in range(1, 6)) if r.get(k)]
        label = kind[("사전규격", r["bfSpecRgstNo"], None)]
        attachments += [("사전규격", label, r["rlDminsttNm"], r["prdctClsfcNoNm"], r["bfSpecRgstNo"], "",
                         received.get(link) or "이름 없음(API가 주지 않음)", link,
                         "예" if link in received else "아니오") for link in links]
        rows.append({
            "분류": label, "사업명": r["prdctClsfcNoNm"], "수요기관": r["rlDminsttNm"], "발주기관": r["orderInsttNm"],
            "접수일": day(r["rcptDt"]), "의견마감일": day(r["opninRgstClseDt"]), "배정예산(원)": money(r["asignBdgtAmt"]),
            "품목": products(r.get("prdctDtlList")), "첨부 개수": len(links),
            "이어진 공고번호": r.get("bidNtceNoList"), "사전규격번호": r["bfSpecRgstNo"],
        })
    save("2-사전규격.csv", rows)

    notices, rows = load("g2b_bid_notice", ["bidNtceNo", "bidNtceOrd"]), []
    for r in notices:
        number, revision = r["bidNtceNo"], r["bidNtceOrd"]
        label, files = kind[("입찰공고", number, revision)], 0
        for i in range(1, 11):
            if link := r.get(f"ntceSpecDocUrl{i}"):
                files += 1
                got = link in received or (revision == "000" and (LOCAL / number / f"{i}.bin").is_file())
                attachments.append(("입찰공고", label, r["dminsttNm"], r["bidNtceNm"], number, revision,
                                    r.get(f"ntceSpecFileNm{i}"), link, "예" if got else "아니오"))
        rows.append({
            "분류": label, "공고명": r["bidNtceNm"], "수요기관": r["dminsttNm"], "공고기관": r["ntceInsttNm"],
            "공고종류": r["ntceKindNm"], "게시일": day(r["bidNtceDt"]), "마감일": day(r.get("bidClseDt")),
            "배정예산(원)": money(r.get("asignBdgtAmt")), "계약방법": r["cntrctCnclsMthdNm"],
            "품목": products(r.get("purchsObjPrdctList")) or r.get("dtilPrdctClsfcNoNm"), "첨부 개수": files,
            "공고번호": number, "차수": revision, "링크": r["bidNtceDtlUrl"],
        })
    save("3-입찰공고.csv", rows)

    rows = []
    for r in load("g2b_contract_process", ["bidNtceNo", "bidNtceOrd"]):
        winners, contracts = entries(r.get("bidwinrInfoList")), entries(r.get("cntrctInfoList"))
        rows.append({
            "분류": kind.get(("입찰공고", r["bidNtceNo"], r["bidNtceOrd"]), "확인 필요"), "공고명": r["bidNtceNm"],
            "수요기관": r["bidDminsttNm"], "계약 확인": "예" if contracts else "아니오",
            "낙찰업체": " / ".join(w[1] for w in winners), "낙찰금액(원)": " / ".join(w[4] for w in winners),
            "계약금액(원)": " / ".join(c[-2] or "확인 필요" for c in contracts),
            "계약일": " / ".join(day(c[-1]) or "확인 필요" for c in contracts),
            "발주계획번호": r.get("orderPlanUntyNo"), "사전규격번호": r.get("bfSpecRgstNo"),
            "공고번호": r["bidNtceNo"], "차수": r["bidNtceOrd"],
        })
    save("4-낙찰과계약.csv", rows)

    news = [{
        "제목": r["docTtl"], "지자체": r["lclgvNm"], "담당부서": r.get("tkcgDeptNm"), "종류": r["docSe"],
        "게시일": day(r["pstgDt"]), "관련 문장": " / ".join(r["관련문장"]), "링크": r["orgnlUrl"],
    } for r in load("local_gov_documents", ["docUnqId"])]
    save("5-지자체소식.csv", news)
    save("0-나라장터통합.csv", integrated(purchases, news))

    columns = ["API", "분류", "수요기관", "공고명", "번호", "차수", "첨부파일 이름", "첨부 링크", "파일 받음"]
    save("6-첨부파일목록.csv", [dict(zip(columns, row)) for row in attachments])

    cases, rows = json.loads((ROOT / "data/processed/agreement-cases.json").read_text(encoding="utf-8"))["자료"], []
    for r in cases:
        row = {"번호": r["번호"], "기관": r["기관"], "기관유형": r["기관유형"], "결과": r["결과"],
               "내용": r["내용"], "제품회사": r["제품회사"]}
        for label, field in (("먼저 나온 소식", "먼저_나온_소식"), ("확인한 소식", "확인한_소식"), ("이후 소식", "이후_소식")):
            news = r[field] or {}
            row |= {f"{label} 날짜": news.get("날짜"), f"{label} 원문 문장": news.get("근거"), f"{label} 링크": news.get("원문")}
        rows.append(row | {"주의": r["주의"]})
    save("7-웹검색사례.csv", rows)


if __name__ == "__main__":
    main()
