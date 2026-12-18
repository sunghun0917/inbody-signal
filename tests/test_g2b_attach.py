import unittest
import json
import tempfile
import re
from pathlib import Path
from unittest.mock import patch

from scripts import g2b_attach


class AttachmentTests(unittest.TestCase):
    def test_redact_contacts(self):
        text = '담당자: 홍길동 전화 010-1234-5678 test@example.com\n김철수(010-1234-5678)'
        cleaned = g2b_attach.redact(text)
        for value in ('홍길동', '김철수', '010-1234-5678', 'test@example.com'):
            self.assertNotIn(value, cleaned)

    def test_unknown_format(self):
        with self.assertRaises(ValueError):
            g2b_attach.extract(b'not a document')

    def test_direct_purchase_scope(self):
        rows = g2b_attach.targets()
        self.assertEqual(len({x['링크'] for x in rows}), len(rows))
        self.assertGreater(len(rows), 0)

    def test_build_is_repeatable(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'result.json'
            with patch.object(g2b_attach, 'OUTPUT', output):
                g2b_attach.build()
                first = output.read_bytes()
                g2b_attach.build()
                self.assertEqual(first, output.read_bytes())

    def test_real_evidence_and_privacy(self):
        if not g2b_attach.OUTPUT.exists():
            self.skipTest('추출 결과 없음')
        rows = json.loads(g2b_attach.OUTPUT.read_text(encoding='utf-8'))['자료']
        checked = 0
        for row in rows:
            public = re.sub(r'\d+원', '금액', json.dumps({'파일이름': row['파일이름'], '정보': row['정보']}, ensure_ascii=False))
            self.assertFalse(g2b_attach.PHONE.search(public))
            self.assertFalse(g2b_attach.EMAIL.search(public))
            path = g2b_attach.LOCAL / (g2b_attach.key(row['링크']) + '.txt')
            if not path.exists():
                continue
            body = path.read_text(encoding='utf-8')
            for item in row['정보']:
                self.assertTrue(g2b_attach.normalize(item['근거']) in g2b_attach.normalize(body) and len(item['근거']) <= 200)
                self.assertFalse(g2b_attach.PHONE.search(item['근거']))
                self.assertFalse(g2b_attach.EMAIL.search(item['근거']))
                checked += 1
        if not checked:
            self.skipTest('검증할 근거 없음')

    def test_real_cheongju(self):
        rows = [x for x in g2b_attach.targets() if x['번호'] == 'R26BD00199231']
        path = g2b_attach.LOCAL / (g2b_attach.key(rows[0]['링크']) + '.txt')
        if not path.exists():
            self.skipTest('청주의료원 원문 없음')
        labels = {x['항목'] for r in json.loads(g2b_attach.OUTPUT.read_text(encoding='utf-8'))['자료'] if r['번호'] == 'R26BD00199231' for x in r['정보']}
        self.assertTrue({'수량', '주파수'} <= labels)

    def test_real_yeosu(self):
        rows = [x for x in g2b_attach.targets() if x['번호'] == 'R26BD00221650']
        paths = [g2b_attach.LOCAL / (g2b_attach.key(row['링크']) + '.txt') for row in rows]
        if not any(path.exists() for path in paths):
            self.skipTest('여수시 원문 없음')
        items = [x for row in json.loads(g2b_attach.OUTPUT.read_text(encoding='utf-8'))['자료'] if row['번호'] == 'R26BD00221650' for x in row['정보']]
        specs = [x for x in items if x['항목'] in ('주파수', '측정부위', '측정방식', '요구기능')]
        self.assertTrue(bool(specs))
        self.assertTrue(all('당화혈색소' not in item['근거'] for item in specs))
        self.assertTrue(any(item['항목'] == '주파수' and item['값'] == '5,50,500kHz' for item in specs))

    def test_curated_values_are_usable(self):
        rows = json.loads(g2b_attach.OUTPUT.read_text(encoding='utf-8'))['자료']
        infos = [item for row in rows for item in row['정보']]
        self.assertTrue(all(len(item['값']) <= 80 for item in infos))
        self.assertTrue(all(not re.search(r'Linear\s+probe|Toneburst|Pure:\s*434', item['근거'] + ' ' + item['값'], re.I) for item in infos if item['항목'] == '주파수'))
        self.assertTrue(all(not re.fullmatch(r'\s*(?:\d+\s*[.)]\s*)?(?:입찰)?참가\s*자격\s*', item['근거']) for item in infos))
        allowed = {'체수분', '위상각', '소아용 결과지', '내장지방', '부위별 근육·지방', '결과 전산 연동', '자가측정', '휴대형', '그 밖'}
        self.assertTrue(all(item['값'] in allowed for item in infos if item['항목'] == '요구기능'))

    def test_normalize_only_ignores_whitespace(self):
        self.assertEqual(g2b_attach.normalize('5 kHz\n 50 kHz'), g2b_attach.normalize('5kHz 50kHz'))
        self.assertNotEqual(g2b_attach.normalize('5 kHz'), g2b_attach.normalize('50 kHz'))

    def test_no_duplicate_purchase_values(self):
        path = g2b_attach.ROOT / 'data/processed/g2b-attachments-ai.json'
        items = json.loads(path.read_text(encoding='utf-8'))['자료']
        keys = [(x['구매건_id'], x['항목'], x['값']) for x in items]
        self.assertEqual(len(keys), len(set(keys)))

    def test_impedance_frequency_is_reported(self):
        path = g2b_attach.ROOT / 'data/processed/g2b-attachments-ai.json'
        items = json.loads(path.read_text(encoding='utf-8'))['자료']
        self.assertTrue(any(x['번호'] == 'R26BK01904448' and x['항목'] == '주파수' and x['값'] == '5,50,250kHz' for x in items))

    def test_all_gap_candidates_are_accounted_for(self):
        path = g2b_attach.ROOT / 'data/processed/g2b-attachments-ai.json'
        data = json.loads(path.read_text(encoding='utf-8'))
        handled = data['빈칸처리']
        self.assertEqual({x['번호'] for x in handled}, set(range(100)))
        self.assertEqual(len(handled), 100)
        filled = {(x['구매건_id'], x['항목']) for x in data['자료']}
        excluded = {(x['구매건_id'], x['항목']) for x in data['제외한_후보'] if x['이유']}
        for item in handled:
            key = (item['구매건_id'], item['항목'])
            self.assertTrue((item['처리'] == '채움' and key in filled and key not in excluded)
                            or (item['처리'] == '제외' and key in excluded and key not in filled))


if __name__ == '__main__':
    unittest.main()
