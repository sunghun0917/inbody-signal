import unittest
import json
import tempfile
import re
import shutil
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

    def test_legacy_xls_inventory_from_cache(self):
        row = next(r for r in g2b_attach.targets()
                   if r['번호'] == '20240317651' and r['파일이름'].endswith('물품구입내역서.xls'))
        meta = g2b_attach.LOCAL / (g2b_attach.key(row['링크']) + '.json')
        if not meta.exists():
            self.skipTest('옛 엑셀 첨부 캐시 없음')
        self.assertEqual(json.loads(meta.read_bytes()).get('형식'), 'XLS')
        body = meta.with_suffix('.txt').read_text(encoding='utf-8')
        self.assertRegex(body, r'(?m)^.*(?:체중계|체성분계|체지방계).*\d+.*$')

    def test_unknown_ole_stream_is_unsupported(self):
        with patch.object(g2b_attach.olefile, 'OleFileIO') as ole:
            ole.return_value.__enter__.return_value.exists.return_value = False
            with self.assertRaisesRegex(ValueError, '지원하지 않는 형식'):
                g2b_attach.extract(bytes.fromhex('d0cf11e0a1b11ae1'))

    def test_refresh_only_reopens_legacy_reference_zip_and_ole_errors(self):
        rows = g2b_attach.targets()
        selected = [next(r for r in rows if r['번호'] == number) for number in
                    ('1433613', 'R26BD00199231', '1448707', 'R26BK01359755', '1531952')]
        cached = [
            {'형식': 'ZIP', '추출버전': 1, '상태': '읽음'},
            {'형식': 'ZIP', '추출버전': 1, '상태': '읽음'},
            {'형식': 'ZIP', '추출버전': 2, '상태': '읽음'},
            {'상태': '읽기 실패: OSError', 'sha256': '이전 응답 해시'},
            {'형식': 'HWP', '추출버전': 1, '상태': '읽음'},
        ]
        with tempfile.TemporaryDirectory() as directory:
            local = Path(directory)
            for row, meta in zip(selected, cached):
                (local / (g2b_attach.key(row['링크']) + '.json')).write_text(
                    json.dumps(meta, ensure_ascii=False), encoding='utf-8')
            purchase = {'구매건_id': selected[0]['구매건_id'], '구분': '참고',
                        '첨부_확인': {'이유': ['기존 압축 추출의 내부 파일 읽기 결과 없음']}}
            read_json = g2b_attach.g2b_merge.read_json
            with (patch.object(g2b_attach, 'LOCAL', local),
                  patch.object(g2b_attach, 'targets', return_value=selected),
                  patch.object(g2b_attach.g2b_merge, 'read_json', side_effect=lambda path:
                               {'자료': [purchase]} if path.name == 'g2b-purchases.json' else read_json(path)),
                  patch.object(g2b_attach.urllib.request, 'build_opener') as opener):
                request = opener.return_value.open
                request.side_effect = ValueError('지원하지 않는 형식')
                g2b_attach.fetch(refresh=True)
                self.assertEqual([c.args[0].full_url for c in request.call_args_list],
                                 [selected[i]['링크'] for i in (0, 3)])

    def test_item_only_evidence_includes_its_next_cells(self):
        rows = [r for r in g2b_attach.targets() if r['번호'] in ('R25BD00024890', 'R25BD00028208')]
        samples = [(r, g2b_attach.LOCAL / (g2b_attach.key(r['링크']) + '.txt')) for r in rows]
        checked = set()
        for row, path in samples:
            if path.exists():
                body = path.read_text(encoding='utf-8')
                if '356(W) × 796(L) × 995(H)mm' in body:
                    self.assertEqual(g2b_attach.purchase_evidence(body), '체성분분석기 356(W) × 796(L) × 995(H)mm 1')
                    checked.add(row['번호'])
        if not checked:
            self.skipTest('해남군 첨부 원문 없음')
        self.assertEqual(len(checked), 2)
        self.assertEqual(g2b_attach.purchase_evidence('체성분분석기\n혈압계\n356mm\n2'), '체성분분석기')
        self.assertEqual(g2b_attach.purchase_evidence('체성분분석기\n2 혈압계 356mm'), '체성분분석기')

    def test_attachment_scope_includes_reference_purchases(self):
        rows = g2b_attach.targets()
        keys = [(x['구매건_id'], x['종류'], x['번호'], x['차수'], x['링크']) for x in rows]
        self.assertEqual(len(set(keys)), len(rows))
        self.assertIn('R25BD00146966', {x['번호'] for x in rows})

    def test_purchase_evidence_from_real_lines(self):
        for line in ('1 체성분분석기 InBody970 1 (주) 인바디', '3-1) 체성분분석기', '2인바디 Inbody380 대 1',
                     '체지방 측정기 (의료기기 인증제품)'):
            self.assertEqual(g2b_attach.purchase_evidence(line), line)
        for line in ('기 사용중인 체성분 측정관리프로그램과 호환', 'Main body', 'Raspbian',
                     '체성분분석기 (동물용)', '체성분분석기 (DXA)', '체성분분석기 (가정용 체중계)',
                     '4. 체성분분석기와 연동 가능하여 체성분 검사 시 더욱 정확하고 편리하게 사용하는데 도움을 줌',
                     '◻ 체성분측정방법 : BIA(생체전기저항)방식, 전자극내부탑재'):
            self.assertIsNone(g2b_attach.purchase_evidence(line))

    def test_build_is_repeatable(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            names = ('g2b-purchases.json', 'g2b-records.json', 'g2b-attachments.json', 'g2b-attachments-ai.json')
            for name in names:
                shutil.copyfile(g2b_attach.OUTPUT.parent / name, output / name)
            with patch.object(g2b_attach, 'LOCAL', output / 'no-cached-text'):
                g2b_attach.build(output)
                first = [(output / name).read_bytes() for name in names]
                g2b_attach.build(output)
            self.assertEqual(first, [(output / name).read_bytes() for name in names])

    def test_reference_evidence_from_cached_files(self):
        cases = {
            '사전규격-R25BD00146966': '있음', '사전규격-R26BD00214831': '있음',
            '사전규격-R26BD00229583': '있음', '입찰공고-R26BK01825395-000': '있음',
            '발주계획-R26DD20896988': '없음', '사전규격-R26BD00316323': '없음',
            '사전규격-1443170': '없음', '사전규격-1531952': '없음',
            '사전규격-1396559': '확인 불가', '사전규격-1458391': '확인 불가',
        }
        rows = [r for r in g2b_attach.targets() if r['구매건_id'] in cases]
        if not rows or not all((g2b_attach.LOCAL / (g2b_attach.key(r['링크']) + '.json')).exists() for r in rows):
            self.skipTest('참고 첨부 캐시 없음')
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            for name in ('g2b-purchases.json', 'g2b-records.json'):
                shutil.copyfile(g2b_attach.OUTPUT.parent / name, output / name)
            g2b_attach.build(output)
            purchases = json.loads((output / 'g2b-purchases.json').read_bytes())['자료']
            by_id = {p['구매건_id']: p for p in purchases}
            for purchase_id, status in cases.items():
                with self.subTest(purchase_id=purchase_id):
                    check = by_id[purchase_id]['첨부_확인']
                    self.assertEqual(check['상태'], status)
                    if status == '있음':
                        self.assertTrue(any(e['번호'] == purchase_id.split('-')[1] and e['문장']
                                            and e['파일이름'] for e in check['근거']))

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
