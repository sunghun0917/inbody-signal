import csv
import json
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import raw_csv


class RawCsvTest(unittest.TestCase):
    def test_real_raw_data(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(raw_csv, "OUT", Path(folder)):
            raw_csv.main()
            tables = {path.name[0]: list(csv.DictReader(path.read_text(encoding="utf-8").splitlines()))
                      for path in Path(folder).glob("*.csv")}
        merged = json.loads((ROOT / "data/processed/g2b-records.json").read_text(encoding="utf-8"))["자료"]
        for key, kind in (("1", "발주계획"), ("2", "사전규격"), ("3", "입찰공고")):
            self.assertEqual(len(tables[key]), sum(r["종류"] == kind for r in merged))
        self.assertEqual(sum(int(r["서류 수"] or 0) for r in tables["0"]), len(merged))
        attached = json.loads((ROOT / "data/processed/g2b-attachments.json").read_text(encoding="utf-8"))["자료"]
        expected = {(a["구매건_id"], i["항목"]) for a in attached for i in a["정보"]}
        shown = {(r["구매건 번호"], k[4:]) for r in tables["0"] for k, v in r.items() if k.startswith("첨부: ") and v}
        self.assertEqual(shown, expected)
        count = Counter(r["자료 출처"] for r in tables["0"])
        self.assertEqual(count, {"나라장터": 472, "나라장터+웹 사례": 1, "웹 사례": 65, "활용 사례": 26, "지자체 소식": 45})
        self.assertTrue(all((r["DB 저장"] == "아니오") == (r["분류"] == "관련 없음") for r in tables["0"]))
        merged_case = next(r for r in tables["0"] if "P-059" in r["다른 번호"].split(" / "))
        self.assertEqual(merged_case["구매건 번호"], "발주계획-R26DD20885101")
        # 구매 두 건에 걸친 P-096의 품목번호가 실행할 때마다 다른 구매에 붙지 않아야 한다
        second = next(r for r in tables["0"] if r["구매건 번호"] == "입찰공고-R26BK01833926-000")
        self.assertNotIn("7316909401", second["근거 문장"])
        # DB로 갈 근거 문장이 표에서 빠지지 않아야 한다
        text = "".join(r["근거 문장"] for r in tables["0"])
        features = json.loads((ROOT / "data/processed/features.json").read_text(encoding="utf-8"))["자료"]
        self.assertEqual([f["근거"] for f in features if " ".join(f["근거"].split()) not in text], [])
        self.assertEqual([i["근거"] for a in attached for i in a["정보"] if " ".join(i["근거"].split()) not in text], [])
        purchases = json.loads((ROOT / "data/processed/g2b-purchases.json").read_bytes())["자료"]
        integrated = {r["구매건 번호"]: r for r in tables["0"]}
        for p in purchases:
            if review := p.get("첨부_확인"):
                row = integrated[p["구매건_id"]]
                self.assertEqual(row["첨부 확인"], review["상태"])
                for evidence in review.get("근거", []):
                    self.assertIn(evidence["문장"], row["근거 문장"])
                    self.assertIn(evidence["링크"], row["원문 링크 전체"])
        contract = next(r for r in tables["4"] if r["공고번호"] == "R26BK01454794")
        self.assertEqual((contract["계약금액(원)"], contract["계약일"]), ("24462500", "2026-04-17"))
        self.assertEqual(len(tables["6"]), sum(int(r["첨부 개수"]) for r in tables["2"] + tables["3"]))
        received = {a["링크"] for a in attached if a.get("바이트") and a.get("형식") != "HTML"}
        self.assertTrue(all(r["파일 받음"] == "예" for r in tables["6"] if r["첨부 링크"] in received))


if __name__ == "__main__":
    unittest.main()
