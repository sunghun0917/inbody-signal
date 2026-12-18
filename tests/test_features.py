import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("features", ROOT / "scripts/features.py")
features = importlib.util.module_from_spec(spec)
spec.loader.exec_module(features)
OUTPUTS = [ROOT / f"data/processed/{name}.json" for name in ("features", "organizations")]


class FeaturesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = features.read("features")
        cls.orgs = {row["이름"]: row for row in features.read("organizations")}

    def test_evidence_is_verbatim(self):
        records, purchases, events, web, usage = features.inputs()
        groups = list(features.procurement_groups(records, purchases, events))
        matched, skipped = features.check_evidence(self.rows, groups, web, usage)
        self.assertEqual(matched + skipped, len(self.rows))
        if skipped:
            self.skipTest(f"로컬 본문이 없어 {skipped}건을 확인하지 못함")

    def test_values_are_in_vocabulary(self):
        for row in self.rows:
            allowed = features.VOCABULARY[row["항목"]]
            if row["항목"] == "장비":
                value = row["값"]
                self.assertTrue(value["회사"] in {"인바디", "모름"} or value["회사"].startswith("타사: "))
                self.assertIn(value["확인수준"], allowed["확인수준"])
            elif allowed:
                self.assertIn(row["값"], [*allowed, "확인 필요"])

    def test_organization_types(self):
        for name, expected in {
            "충청북도청주의료원": "공공병원", "국민건강보험공단 일산병원": "공공병원",
            "경상남도 남해군": "지자체", "대전광역시 중구 보건소": "보건소",
        }.items():
            self.assertEqual(self.orgs[name]["기관유형"], expected, name)
        self.assertEqual(self.orgs["(주)이지메디컴"]["역할"], "발주 대행")

    def test_spelling_variants(self):
        self.assertEqual(features.normalized("대구 수성구보건소"), features.normalized("대구광역시 수성구 보건소"))
        for name in ("AI.IoT기반 어르신건강관리사업", "AIIoT기반 어르신건강관리사업"):
            self.assertEqual(features.business_name(features.BUSINESS.search(name)[0]),
                             "AI·IoT 기반 어르신 건강관리사업")

    def test_resident_is_not_counted_as_citizen(self):
        row = {"번호": "U-00", "원문": "", "근거": ["아파트 입주민을 위한 공간"]}
        self.assertEqual([r["값"] for r in features.usage_features([row]) if r["항목"] == "대상"], ["입주민"])

    def test_no_contacts_in_public_files(self):
        for path in [*OUTPUTS, ROOT / "data/processed/features-web-ai.json"]:
            for row in json.loads(path.read_text(encoding="utf-8"))["자료"]:
                for text in features.source_fields({k: v for k, v in row.items() if k != "원문"}):
                    self.assertIsNone(features.CONTACT.search(text), text)

    def test_rerun_is_identical(self):
        before = [path.read_bytes() for path in OUTPUTS]
        subprocess.run([sys.executable, ROOT / "scripts/features.py"], check=True, capture_output=True)
        self.assertEqual(before, [path.read_bytes() for path in OUTPUTS])


if __name__ == "__main__":
    unittest.main()
