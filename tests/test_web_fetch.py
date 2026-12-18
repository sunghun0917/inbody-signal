import subprocess
import sys
import unittest

from scripts import web_fetch


DONGDAEMUN = "http://www.hkbs.co.kr/news/articleView.html?idxno=466451"
DONGDAEMUN_EVIDENCE = "14개동 주민센터 민원실에 체성분 분석기(인바디 측정기)를 설치"


class ContactTests(unittest.TestCase):
    def test_phone_numbers_adjacent_to_korean_labels(self):
        self.assertEqual(web_fetch.redact("전화02-123-4567, 연락처:010-1234-5678"),
                         "전화[가림], 연락처:[가림]")


class WebFetchTests(unittest.TestCase):
    def setUp(self):
        if not web_fetch.LOCAL.exists() or not any(web_fetch.LOCAL.glob("*.txt")):
            self.skipTest("로컬에 실제 원문 본문이 없음")

    def test_dongdaemun_related_paragraph(self):
        if not web_fetch.paths(DONGDAEMUN)[1].exists():
            self.skipTest("동대문구 원문 본문이 없음")
        basis, refs = web_fetch.sources()
        web_fetch.build(basis, refs)
        row = next(row for row in web_fetch.read_json(web_fetch.OUTPUT)["자료"]
                   if row["url"] == DONGDAEMUN)
        self.assertIn(DONGDAEMUN_EVIDENCE, " ".join(row["관련문단"]))

    def test_public_output_has_no_contact_details(self):
        web_fetch.build(*web_fetch.sources())
        self.assertIsNone(web_fetch.CONTACT.search(web_fetch.OUTPUT.read_text(encoding="utf-8")))
        for path in web_fetch.LOCAL.glob("*.txt"):
            with self.subTest(body=path.name):
                self.assertIsNone(web_fetch.CONTACT.search(path.read_text(encoding="utf-8")))

    def test_offline_build_is_deterministic(self):
        command = [sys.executable, "scripts/web_fetch.py", "build"]
        subprocess.run(command, cwd=web_fetch.ROOT, check=True)
        first = web_fetch.OUTPUT.read_bytes()
        subprocess.run(command, cwd=web_fetch.ROOT, check=True)
        self.assertEqual(first, web_fetch.OUTPUT.read_bytes())
