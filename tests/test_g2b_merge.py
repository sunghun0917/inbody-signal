import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "g2b_merge.py"
FILES = ("g2b-records.json", "g2b-purchases.json")


class G2BMergeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not SCRIPT.is_file():
            return
        from scripts.g2b_merge import run

        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.output = Path(cls.temp.name)
        cls.raw = ROOT / "data" / "raw"
        run(cls.raw, cls.output, date(2026, 12, 18))
        cls.documents = [json.loads((cls.output / name).read_bytes()) for name in FILES]
        cls.records, cls.purchases = (doc["자료"] for doc in cls.documents)

    def setUp(self):
        self.assertTrue(SCRIPT.is_file(), "나라장터 통합 스크립트가 필요합니다.")

    def purchase_for(self, number):
        return next(purchase for purchase in self.purchases
                    if any(step["번호"] == number for step in purchase["단계"]))

    def assert_linked(self, numbers):
        purchase = self.purchase_for(numbers[0])
        stages = {step["번호"]: step for step in purchase["단계"]}
        for number in numbers:
            self.assertEqual(stages[number]["연결"], "확정")
        self.assertEqual(purchase["구분"], "직접")

    def test_product_relevance_from_actual_purchases(self):
        for number, status, category in (
            ("1453176", "없음", "제외"),
            ("1430324", "있음", "참고"),
            ("R25BD00029636", "있음", "참고"),
            ("R26DD20575879", "있음", "참고"),
            ("1415474", "없음", "제외"),
            ("R25BD00033497", "있음", "참고"),
            ("R26DD20616201", "없음", "제외"),
            ("R25BD00146966", "확인 필요", "참고"),
            ("R26BD00172488", "있음", "참고"),
            ("1506788", "있음", "참고"),
            ("R25BD00080382", "없음", "제외"),
        ):
            with self.subTest(number=number):
                purchase = self.purchase_for(number)
                self.assertEqual((purchase["관련_상태"], purchase["구분"]), (status, category))

    def test_reference_attachment_requires_a_published_source(self):
        from copy import deepcopy
        from scripts.g2b_merge import apply_attachment_results

        purchase = deepcopy(self.purchase_for("R25BD00146966"))
        record = next(r for r in self.records if r["번호"] == "R25BD00146966")
        document = {key: record[key] for key in ("종류", "번호", "차수")} | {
            "파일이름": "", "링크": record["첨부"][0]["링크"], "상태": "읽음",
            "체성분_근거": "1 체성분분석기 InBody970 1 (주) 인바디",
        }
        apply_attachment_results([purchase], self.records, [document], date(2026, 12, 18))
        self.assertEqual((purchase["구분"], purchase["관련_상태"]), ("직접", "있음"))
        self.assertEqual(purchase["첨부_확인"]["근거"][0]["날짜"], record["날짜"])
        self.assertEqual(purchase["관련_제품군"][0]["근거_필드"], "첨부")
        apply_attachment_results([purchase], self.records, [document], date(2024, 12, 31))
        self.assertEqual((purchase["구분"], purchase["관련_상태"]), ("참고", "확인 필요"))
        self.assertEqual(purchase["첨부_확인"]["상태"], "확인 불가")

    def test_no_attachments_on_one_stage_does_not_prevent_negative_review(self):
        from copy import deepcopy
        from scripts.g2b_merge import ATTACHMENT_KINDS, apply_attachment_results, stage_key

        purchase = deepcopy(self.purchase_for("R26BD00193642"))
        stages = {stage_key(s) for s in purchase["단계"] if s["종류"] in ATTACHMENT_KINDS}
        records = [r for r in self.records if stage_key(r) in stages]
        attachments = [{field: record[field] for field in ("종류", "번호", "차수")} |
                       {"링크": item["링크"], "상태": "읽음", "체성분_근거": None}
                       for record in records for item in record["첨부"]]
        self.assertEqual(len(attachments), 17)
        self.assertTrue(any(not r["첨부"] for r in records))
        apply_attachment_results([purchase], records, attachments, date(2026, 12, 18))
        self.assertEqual(purchase["첨부_확인"]["상태"], "없음")

    def test_cheongju_medical_center(self):
        self.assert_linked(("R26DD20694561", "R26BD00199231", "R26BK01427255", "R26BK01448783"))

    def test_national_cancer_center(self):
        self.assert_linked(("R26DD20923098", "R26BD00297289", "R26BK01834287", "R26BK01859128"))

    def test_gyeryong_contract(self):
        purchase = self.purchase_for("R26BK01454794")
        self.assertEqual(purchase["결과"], "계약 확인")
        self.assertEqual(purchase["계약금액"], 24_462_500)
        self.assertTrue(any(step["종류"] == "계약" and step["번호"] == "R26TA0176369600"
                            for step in purchase["단계"]))

    def test_classification(self):
        for number, expected in (("20240430250", "제외"), ("R26BK01339894", "참고"),
                                 ("20240212920", "참고"), ("R26BK01413597", "제외"),
                                 ("R26BK01596178", "제외")):
            with self.subTest(number=number):
                notices = [r for r in self.records if r["종류"] == "입찰공고" and r["번호"] == number]
                self.assertTrue(notices)
                self.assertEqual({r["구분"] for r in notices}, {expected})
                self.assertTrue(all(r["품목_근거"] for r in notices))
        strain_gauge = next(r for r in self.records if r["종류"] == "입찰공고"
                            and (r["번호"], r["차수"]) == ("R26BK01518953", "001"))
        self.assertEqual(strain_gauge["구분"], "제외")
        self.assertTrue(any("세부품명" in warning for warning in strain_gauge["주의"]))

    def test_pre_spec_classification(self):
        from scripts.g2b_merge import MIXED_NOTE

        for expected, numbers in (
            ("직접", ("R25BD00115401", "R25BD00119281", "1515523")),
            ("제외", ("1449620", "R25BD00089427", "R26BD00217965")),
        ):
            for number in numbers:
                with self.subTest(number=number):
                    record, = [r for r in self.records if r["종류"] == "사전규격" and r["번호"] == number]
                    purchase = self.purchase_for(number)
                    self.assertEqual(record["구분"], expected)
                    self.assertEqual(purchase["구분"], expected)
                    if expected == "직접":
                        self.assertIn(MIXED_NOTE, record["주의"])
                        self.assertIn(MIXED_NOTE, purchase["주의"])

    def test_excluded_equipment_and_inbody_word_boundaries(self):
        from scripts.g2b_merge import classify

        direct = ("4218270501", "체지방측정기", "품목", "체지방측정기")
        blocked = ("4218270501", "골밀도 겸용 체지방측정기", "품목", "골밀도 겸용 체지방측정기")
        for title, products, spec in (
            ("장비 구매", [direct, blocked], ""),
            ("동물용 장비 구매", [direct], ""),
            ("장비 구매", [direct], "DXA 겸용"),
            ("InBody380extra", [], ""),
            ("skinbody380", [], ""),
            ("in body", [], ""),
        ):
            with self.subTest(title=title, products=products, spec=spec):
                self.assertEqual(classify("제목", title, products, "규격", {"규격": spec})[0], "제외")

    def test_same_organization_and_title_are_candidates_only(self):
        first, second = (self.purchase_for(number) for number in ("20240519170", "20240705745"))
        self.assertNotEqual(first["구매건_id"], second["구매건_id"])
        self.assertIn(second["구매건_id"], {link["구매건_id"] for link in first["후보_연결"]})
        self.assertIn(first["구매건_id"], {link["구매건_id"] for link in second["후보_연결"]})

    def test_contract_number_only_is_a_contract(self):
        contract = next(row for row in self.records if row["번호"] == "2024031345C00")
        self.assertEqual(contract["종류"], "계약")
        self.assertIsNone(contract["금액"])
        self.assertIsNone(contract["날짜"])
        self.assertIn("금액 공개 안 됨", contract["주의"])

    def test_uiwang_contract_without_date_sorts_last(self):
        number = "R26TA0252844300"
        contract = next(row for row in self.records if row["번호"] == number)
        self.assertIsNone(contract["날짜"])
        self.assertIn("계약일 없음", contract["주의"])
        steps = self.purchase_for(number)["단계"]
        self.assertTrue(any(step["종류"] == "사전규격" and step["날짜"] for step in steps))
        self.assertEqual(steps[-1]["번호"], number)
        self.assertIsNone(steps[-1]["날짜"])

    def test_unique_records_match_source_notices(self):
        def read_notices(path):
            return json.loads(path.read_bytes())["자료"]

        expected = {(row["bidNtceNo"], row["bidNtceOrd"])
                    for path in self.raw.glob("*/g2b_bid_notice*.json") for row in read_notices(path)}
        actual = {(row["번호"], row["차수"]) for row in self.records if row["종류"] == "입찰공고"}
        self.assertEqual(expected, actual)
        keys = [(r["종류"], r["번호"], r["차수"], r.get("순번")) for r in self.records]
        self.assertEqual(len(keys), len(set(keys)))
        for document in self.documents:
            self.assertEqual(document["건수"], len(document["자료"]))

    def test_privacy(self):
        forbidden = re.compile(r'ofcl|exctv|rprsnt|tel(?:No|Num)|e-?mail|대표자|담당자|전화번호', re.I)
        masked_institutions = set()
        for record in self.records:
            self.assertFalse(any(forbidden.search(key) for key in record))
            fields = record["참가제한"] | record["이어진_번호"]
            self.assertFalse(any(forbidden.search(key) for key in fields))
            institutions = (record[key] or "" for key in ("공고기관", "수요기관", "발주기관"))
            if any("[가림]" in value for value in institutions):
                masked_institutions.add(record["번호"])
        self.assertLessEqual(masked_institutions, {"20240443547"})

        # 실제 원본에 남은 담당자 값이 출력의 본문이나 근거에도 들어가지 않는지 확인한다.
        # 채권자와 기관이 같은 경우 기관 역할로 확인된 이름은 보존한다.
        output = json.dumps([[{key: value for key, value in row.items() if key not in
                               {"공고기관", "수요기관", "발주기관"}} for row in document["자료"]]
                             for document in self.documents], ensure_ascii=False)
        private = {str(value) for path in self.raw.glob("*/g2b_*.json")
                   for row in json.loads(path.read_bytes())["자료"] for key, value in row.items()
                   if re.search(r'ofcl|exctv|crdtrNm|^telNo$', key, re.I)
                   and value not in ("[가림]", "-", None, "")}
        self.assertFalse(any(f'"{value}"' in output for value in private))

    def test_cli_outputs_are_byte_identical(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            script = root / "scripts" / SCRIPT.name
            script.parent.mkdir()
            script.write_bytes(SCRIPT.read_bytes())
            for path in self.raw.glob("*/g2b_*.json"):
                copy = root / "data" / "raw" / path.relative_to(self.raw)
                copy.parent.mkdir(parents=True, exist_ok=True)
                copy.write_bytes(path.read_bytes())
            output = root / "data" / "processed"
            command = [sys.executable, str(script), "--기준일", "2026-12-18"]
            env = dict(os.environ, PYTHONIOENCODING="utf-8")
            subprocess.run(command, cwd=root, env=env, capture_output=True, check=True)
            before = [(output / name).read_bytes() for name in FILES]
            subprocess.run(command, cwd=root, env=env, capture_output=True, check=True)
            self.assertEqual(before, [(output / name).read_bytes() for name in FILES])

    def test_purchase_id_survives_earlier_stage_and_institution_patch(self):
        from scripts.g2b_merge import run

        with tempfile.TemporaryDirectory() as temporary:
            raw, output = (Path(temporary) / name for name in ("raw", "processed"))
            number = "R26BK01427255"
            inputs = {}
            for name in ("g2b_bid_notice.json", "g2b_order_plan.json"):
                inputs[name] = json.loads((self.raw / "2026-12-17" / name).read_bytes())
            notice_source = inputs["g2b_bid_notice.json"]
            notice = next(r for r in notice_source["자료"] if r["bidNtceNo"] == number)
            plan_source = inputs["g2b_order_plan.json"]
            plan_source["자료"] = [r for r in plan_source["자료"] if r["orderPlanUntyNo"] == notice["orderPlanUntyNo"]]
            # 공고와 계획 양쪽에 번호가 빠진 경우 계약과정 원본만으로 이을 수 있는지 확인한다.
            plan_source["자료"][0].pop("bidNtceNoList")
            notice_source["자료"] = [dict(notice, dminsttNm="[가림]", orderPlanUntyNo="")]
            process_name = "g2b_contract_process.json"
            process = json.loads((self.raw / "2026-12-18" / process_name).read_bytes())
            process["자료"] = [row for row in process["자료"] if row["bidNtceNo"] == number]

            def write(folder, name, data):
                path = raw / folder / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

            def purchases():
                run(raw, output, date(2026, 12, 18))
                return json.loads((output / FILES[1]).read_bytes())["자료"]

            write("2026-12-17", "g2b_bid_notice.json", notice_source)
            initial = purchases()
            write("2026-12-18", "g2b_order_plan_2026_retry.json", plan_source)
            write("2026-12-18", process_name, process)
            write("2026-12-18", "g2b_bid_notice_institution_repair.json", {
                "API": notice_source["API"], "조회조건": "기관명 보정",
                "자료": [{key: notice[key] for key in ("bidNtceNo", "bidNtceOrd", "dminsttNm")}],
            })
            updated, = purchases()
            self.assertEqual(updated["구매건_id"], initial[0]["구매건_id"])
            self.assertEqual(updated["단계"][0]["종류"], "발주계획")
            self.assertEqual(updated["수요기관"], notice["dminsttNm"])
            self.assertEqual(updated["계약과정_연결_근거"][0]["이어진_번호"]["orderPlanUntyNo"],
                             notice["orderPlanUntyNo"])
            merged_notice = next(r for r in json.loads((output / FILES[0]).read_bytes())["자료"]
                                 if r["종류"] == "입찰공고")
            self.assertEqual(merged_notice["제목"], notice["bidNtceNm"])
            self.assertEqual(len(merged_notice["출처_파일"]), 2)
            self.assertTrue(any("dminsttNm" in warning for warning in merged_notice["주의"]))
