"""나라장터 첨부를 메모리에서 읽고 개인정보를 가린 글만 저장한다."""
import hashlib
import io
import json
import logging
from pathlib import Path
import re
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
import zlib

import olefile
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / 'data/local/g2b-attach/redacted'
OUTPUT = ROOT / 'data/processed/g2b-attachments.json'
MAX_SIZE = 20 * 1024 * 1024
PHONE = re.compile(r'(?<!\d)(?:0\d{1,2}[-. )]*\d{3,4}[-. ]*\d{4}|1[568]\d\d[-. ]*\d{4})(?!\d)')
EMAIL = re.compile(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}')


def redact(text):
    text = re.sub(r'([가-힣]{2,4})\s*(?=(?:전화|휴대|핸드폰|TEL|Tel|tel|이메일|e-mail|E-mail)\s*[:：]?)', '[가림] ', text)
    text = re.sub(r'(담당자|담당|작성자|연락처|문의|검수자)\s*[:：]?\s*[가-힣]{2,4}(?![가-힣])', r'\1 [가림]', text)
    text = re.sub(r'[가-힣]{2,4}\s*[(（]?\s*(?=(?:0\d{1,2}[-. )]*\d{3,4}[-. ]*\d{4}|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}))', '[가림] ', text)
    return EMAIL.sub('[가림]', PHONE.sub('[가림]', text))


def extract(data, depth=0):
    if data.startswith(b'%PDF'):
        logging.getLogger('pypdf').setLevel(logging.CRITICAL)
        return 'PDF', '\n'.join(page.extract_text() or '' for page in PdfReader(io.BytesIO(data)).pages)
    if data.startswith(bytes.fromhex('d0cf11e0a1b11ae1')):
        with olefile.OleFileIO(io.BytesIO(data)) as ole:
            header = ole.openstream('FileHeader').read()
            compressed = bool(header[36] & 1)
            sections = sorted((p for p in ole.listdir() if len(p) == 2 and p[0] == 'BodyText' and p[1].startswith('Section')), key=lambda p: int(p[1][7:]))
            lines = []
            for section in sections:
                raw = ole.openstream(section).read()
                if compressed:
                    unpacker = zlib.decompressobj(-15)
                    raw = unpacker.decompress(raw, MAX_SIZE + 1)
                    if len(raw) > MAX_SIZE or not unpacker.eof:
                        raise ValueError('압축 해제 크기 초과 또는 손상')
                pos = 0
                while pos + 4 <= len(raw):
                    head = struct.unpack_from('<I', raw, pos)[0]
                    pos += 4
                    size = head >> 20
                    if size == 4095:
                        size = struct.unpack_from('<I', raw, pos)[0]
                        pos += 4
                    if size > len(raw) - pos:
                        raise ValueError('HWP 레코드 손상')
                    if head & 1023 == 67:
                        lines.append(raw[pos:pos + size].decode('utf-16le', errors='ignore'))
                    pos += size
            return 'HWP', '\n'.join(lines)
    if data.startswith(b'PK\x03\x04'):
        with zipfile.ZipFile(io.BytesIO(data), metadata_encoding='cp949') as archive:
            entries = archive.infolist()
            if sum(x.file_size for x in entries) > MAX_SIZE:
                raise ValueError('압축 해제 크기 초과')
            names = [x.filename for x in entries]
            is_hwpx = any(n.startswith('Contents/section') and n.endswith('.xml') for n in names)
            is_xlsx = '[Content_Types].xml' in names and any(n.startswith('xl/') for n in names)
            if is_hwpx or is_xlsx:
                selected = [x for x in entries if (is_hwpx and x.filename.startswith('Contents/section') and x.filename.endswith('.xml')) or (is_xlsx and (x.filename == 'xl/sharedStrings.xml' or x.filename.startswith('xl/worksheets/sheet')) and x.filename.endswith('.xml'))]
                lines = []
                shared = []
                if is_xlsx and 'xl/sharedStrings.xml' in names:
                    root = ET.fromstring(archive.read('xl/sharedStrings.xml'))
                    shared = [''.join(element.itertext()) for element in root if element.tag.rsplit('}', 1)[-1] == 'si']
                for item in selected:
                    if item.filename == 'xl/sharedStrings.xml':
                        continue
                    root = ET.fromstring(archive.read(item))
                    for element in root.iter():
                        if is_xlsx and element.tag.rsplit('}', 1)[-1] == 'row':
                            cells = []
                            for cell in element:
                                value = ''.join(cell.itertext()).strip()
                                if cell.get('t') == 's' and value.isdigit() and int(value) < len(shared):
                                    value = shared[int(value)]
                                cells.append(value)
                            lines.append(' '.join(cells))
                        elif is_hwpx and element.tag.rsplit('}', 1)[-1] == 'p':
                            text = ' '.join(t.strip() for t in element.itertext() if t.strip())
                            if text:
                                lines.append(text)
                return ('HWPX' if is_hwpx else 'XLSX'), '\n'.join(lines)
            if depth:
                raise ValueError('중첩 압축은 읽지 않음')
            texts = []
            for entry in entries:
                if entry.is_dir():
                    continue
                try:
                    _, body = extract(archive.read(entry), depth + 1)
                    if body.strip():
                        texts.append(body)
                except (ValueError, KeyError, OSError, zipfile.BadZipFile, zlib.error):
                    continue
            return 'ZIP', '\n'.join(texts)
    raise ValueError('지원하지 않는 형식')


def targets():
    purchases = json.loads((ROOT / 'data/processed/g2b-purchases.json').read_text(encoding='utf-8'))['자료']
    records = json.loads((ROOT / 'data/processed/g2b-records.json').read_text(encoding='utf-8'))['자료']
    index = {(r['종류'], r['번호'], r['차수']): r for r in records}
    rows = {}
    for purchase in purchases:
        if purchase['구분'] != '직접':
            continue
        for stage in purchase['단계']:
            if stage['종류'] not in ('사전규격', '입찰공고'):
                continue
            record = index.get((stage['종류'], stage['번호'], stage['차수']))
            if not record:
                continue
            for item in record.get('첨부', []):
                link = item.get('링크')
                if link and link not in rows:
                    rows[link] = {'구매건_id': purchase['구매건_id'], '종류': stage['종류'], '번호': stage['번호'], '차수': stage['차수'], '파일이름': redact(item.get('이름') or ''), '링크': link}
    return list(rows.values())


def key(link):
    return hashlib.sha256(link.encode()).hexdigest()


def allowed(link):
    u = urllib.parse.urlsplit(link)
    return u.scheme == 'https' and (u.hostname == 'g2b.go.kr' or (u.hostname or '').endswith('.g2b.go.kr')) and u.username is None and u.password is None


class Redirect(urllib.request.HTTPRedirectHandler):
    def __init__(self):
        super().__init__()
        self.last = 0.0

    def http_request(self, request):
        time.sleep(max(0, 2 - (time.monotonic() - self.last)))
        self.last = time.monotonic()
        return request

    https_request = http_request

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed(newurl):
            raise ValueError('허용되지 않은 이동 주소')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch():
    LOCAL.mkdir(parents=True, exist_ok=True)
    opener = urllib.request.build_opener(Redirect())
    known = {}
    for path in LOCAL.glob('*.json'):
        meta = json.loads(path.read_text(encoding='utf-8'))
        stale = meta.get('형식') in ('XLSX', 'ZIP') and not meta.get('추출버전')
        if not stale and meta.get('sha256') and meta.get('상태') == '읽음' and path.with_suffix('.txt').exists():
            known[meta['sha256']] = path
    for row in sorted(targets(), key=lambda row: row['번호'] not in ('R26BD00199231', 'R26BD00221650')):
        ident = key(row['링크'])
        meta_path = LOCAL / (ident + '.json')
        if meta_path.exists():
            old = json.loads(meta_path.read_text(encoding='utf-8'))
            if old.get('형식') not in ('XLSX', 'ZIP') or old.get('추출버전'):
                continue
        meta = {'상태': '받기 실패'}
        if not allowed(row['링크']):
            meta['상태'] = '허용되지 않은 주소'
        else:
            for attempt in range(2):
                try:
                    request = urllib.request.Request(row['링크'], headers={'User-Agent': 'signal-research/0.1'})
                    with opener.open(request, timeout=30) as response:
                        data = response.read(MAX_SIZE + 1)
                    if len(data) > MAX_SIZE:
                        meta = {'상태': '파일 크기 초과'}
                        break
                    meta = {'sha256': hashlib.sha256(data).hexdigest(), '바이트': len(data)}
                    if meta['sha256'] in known:
                        previous = known[meta['sha256']]
                        meta = json.loads(previous.read_text(encoding='utf-8'))
                        (LOCAL / (ident + '.txt')).write_text(previous.with_suffix('.txt').read_text(encoding='utf-8'), encoding='utf-8')
                        break
                    if data.lstrip().lower().startswith((b'<!doctype html', b'<html')):
                        meta['상태'] = '접근 차단 또는 로그인 페이지'
                        meta['형식'] = 'HTML'
                        break
                    kind, body = extract(data)
                    meta['형식'] = kind
                    meta['추출버전'] = 1
                    if not body.strip():
                        meta['상태'] = '글자 추출 불가(스캔)' if kind == 'PDF' else '글자 추출 불가(압축파일)' if kind == 'ZIP' else '글자 추출 불가'
                    else:
                        (LOCAL / (ident + '.txt')).write_text(redact(body), encoding='utf-8')
                        meta['상태'] = '읽음'
                    break
                except urllib.error.HTTPError as error:
                    meta['상태'] = '접근 차단 또는 로그인' if error.code in (401, 403) else 'HTTP 오류 ' + str(error.code)
                    if error.code in (401, 403):
                        break
                except ValueError as error:
                    reason = str(error)
                    allowed_reasons = ('지원하지 않는 형식', '압축 해제 크기 초과', '압축 해제 크기 초과 또는 손상', 'HWP 레코드 손상', '중첩 압축은 읽지 않음', '허용되지 않은 이동 주소')
                    meta['상태'] = reason if reason in allowed_reasons else '읽기 실패: ValueError'
                    break
                except Exception as error:
                    meta['상태'] = '읽기 실패: ' + type(error).__name__
                    if not isinstance(error, (urllib.error.URLError, TimeoutError)):
                        break
            # 실패를 기록해 반복 실행에서 같은 요청을 무한히 재시도하지 않는다.
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        if meta.get('sha256') and meta['상태'] == '읽음':
            known[meta['sha256']] = meta_path


def document_type(name):
    for word, label in [('규격', '규격서'), ('과업', '과업지시서'), ('공고', '공고문'), ('제안요청', '제안요청서'), ('서식', '서식·각서'), ('각서', '서식·각서')]:
        if word in name:
            return label
    return '그 밖'


def normalize(text):
    return re.sub(r'\s+', '', text)


def build():
    rows = targets()
    ai_path = ROOT / 'data/processed/g2b-attachments-ai.json'
    additions = json.loads(ai_path.read_text(encoding='utf-8'))['자료'] if ai_path.exists() else []
    by_link = {}
    for item in additions:
        by_link.setdefault(item['링크'], []).append(item)
    if set(by_link) - {row['링크'] for row in rows}:
        raise ValueError('확인할 수 없는 첨부 링크')
    for row in rows:
        ident = key(row['링크'])
        meta_path, text_path = LOCAL / (ident + '.json'), LOCAL / (ident + '.txt')
        meta = json.loads(meta_path.read_text(encoding='utf-8')) if meta_path.exists() else {'상태': '미수집'}
        row.update(meta)
        row['문서종류'] = document_type(row['파일이름'])
        body = text_path.read_text(encoding='utf-8') if text_path.exists() and meta['상태'] == '읽음' else ''
        row['글자수'] = len(body)
        extra = by_link.get(row['링크'], [])
        for item in extra:
            if not item.get('근거') or normalize(item['근거']) not in normalize(body):
                raise ValueError('직접 입력 정보의 근거를 확인하세요')
            if any(item[field] != row[field] for field in ('구매건_id', '종류', '번호', '차수')):
                raise ValueError('첨부 정보와 구매 건이 일치하지 않습니다')
        row['정보'] = [{field: item[field] for field in ('항목', '값', '근거', '구분', '주의')} for item in extra]
    OUTPUT.write_text(json.dumps({'건수': len(rows), '자료': rows}, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    if len(sys.argv) != 2 or sys.argv[1] not in ('fetch', 'build'):
        raise SystemExit('사용법: python scripts/g2b_attach.py fetch|build')
    {'fetch': fetch, 'build': build}[sys.argv[1]]()
