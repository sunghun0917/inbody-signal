"""나라장터 첨부를 메모리에서 읽고 개인정보를 가린 글만 저장한다."""
import hashlib
import io
import json
import logging
from datetime import date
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

if __package__:
    from . import g2b_merge
else:
    import g2b_merge

ROOT = g2b_merge.ROOT
LOCAL = ROOT / 'data/local/g2b-attach/redacted'
OUTPUT = ROOT / 'data/processed' / g2b_merge.ATTACHMENTS
MAX_SIZE = 20 * 1024 * 1024
PHONE = re.compile(r'(?<!\d)(?:0\d{1,2}[-. )]*\d{3,4}[-. ]*\d{4}|1[568]\d\d[-. ]*\d{4})(?!\d)')
EMAIL = re.compile(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}')


def redact(text):
    text = re.sub(r'([가-힣]{2,4})\s*(?=(?:전화|휴대|핸드폰|TEL|Tel|tel|이메일|e-mail|E-mail)\s*[:：]?)', '[가림] ', text)
    text = re.sub(r'(담당자|담당|작성자|연락처|문의|검수자)\s*[:：]?\s*[가-힣]{2,4}(?![가-힣])', r'\1 [가림]', text)
    text = re.sub(r'[가-힣]{2,4}\s*[(（]?\s*(?=(?:0\d{1,2}[-. )]*\d{3,4}[-. ]*\d{4}|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}))', '[가림] ', text)
    return EMAIL.sub('[가림]', PHONE.sub('[가림]', text))


def extract(data, depth=0, unread=None):
    if data.startswith(b'%PDF'):
        logging.getLogger('pypdf').setLevel(logging.CRITICAL)
        return 'PDF', '\n'.join(page.extract_text() or '' for page in PdfReader(io.BytesIO(data)).pages)
    if data.startswith(bytes.fromhex('d0cf11e0a1b11ae1')):
        with olefile.OleFileIO(io.BytesIO(data)) as ole:
            if ole.exists('Workbook') or ole.exists('Book'):
                import xlrd

                try:
                    with xlrd.open_workbook(file_contents=data, logfile=io.StringIO(), ragged_rows=True) as book:
                        return 'XLS', '\n'.join(
                            ' '.join(' '.join(str(int(value) if isinstance(value, float) and value.is_integer()
                                                 else value).split()) for value in sheet.row_values(index))
                            for sheet in book.sheets() for index in range(sheet.nrows)
                        )
                except xlrd.XLRDError:
                    raise ValueError('XLS 읽기 실패') from None
            if not ole.exists('FileHeader'):
                raise ValueError('지원하지 않는 형식')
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
                    _, body = extract(archive.read(entry), depth + 1, unread)
                    if body.strip():
                        texts.append(body)
                    elif unread is not None:
                        unread.append(True)
                except (ValueError, KeyError, OSError, zipfile.BadZipFile, zlib.error):
                    if unread is not None:
                        unread.append(True)
            return 'ZIP', '\n'.join(texts)
    raise ValueError('지원하지 않는 형식')


def targets(purchases=None, records=None):
    if purchases is None:
        purchases = g2b_merge.read_json(OUTPUT.parent / g2b_merge.PURCHASES)['자료']
        records = g2b_merge.read_json(OUTPUT.parent / g2b_merge.RECORDS)['자료']
    index = {(r['종류'], r['번호'], r['차수']): r for r in records}
    rows = {}
    for purchase in purchases:
        if purchase['구분'] == '제외':
            continue
        for stage in purchase['단계']:
            if stage['종류'] not in g2b_merge.ATTACHMENT_KINDS:
                continue
            record = index.get((stage['종류'], stage['번호'], stage['차수']))
            if not record:
                continue
            for item in record.get('첨부', []):
                link = item.get('링크')
                if link:
                    identity = (purchase['구매건_id'], stage['종류'], stage['번호'], stage['차수'], link)
                    rows[identity] = {'구매건_id': purchase['구매건_id'], '종류': stage['종류'], '번호': stage['번호'], '차수': stage['차수'], '파일이름': redact(item.get('이름') or ''), '링크': link}
    return list(rows.values())


def key(link):
    return hashlib.sha256(link.encode()).hexdigest()


def allowed(link):
    u = urllib.parse.urlsplit(link)
    return u.scheme == 'https' and (u.hostname == 'g2b.go.kr' or (u.hostname or '').endswith('.g2b.go.kr')) and u.username is None and u.password is None


def response_filename(headers):
    name = headers.get_filename() or ''
    if not name:
        return ''
    name = urllib.parse.unquote(name)
    try:
        name = name.encode('latin-1').decode('utf-8')
    except UnicodeError:
        pass
    return redact(name.replace('\\', '/').rsplit('/', 1)[-1])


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


def fetch(refresh=False, *, local=LOCAL, rows=None):
    local.mkdir(parents=True, exist_ok=True)
    opener = urllib.request.build_opener(Redirect())
    legacy_zip = set()
    if refresh:
        purchases = g2b_merge.read_json(OUTPUT.parent / g2b_merge.PURCHASES)['자료']
        legacy_zip = {p['구매건_id'] for p in purchases if p['구분'] == '참고'
                      and '기존 압축 추출의 내부 파일 읽기 결과 없음' in p.get('첨부_확인', {}).get('이유', [])}
    known = {}
    for path in local.glob('*.json'):
        meta = json.loads(path.read_text(encoding='utf-8'))
        stale = ((meta.get('형식') == 'XLSX' and not meta.get('추출버전'))
                 or (meta.get('형식') == 'ZIP' and meta.get('추출버전', 0) < 2))
        if not stale and meta.get('sha256') and meta.get('상태') == '읽음' and path.with_suffix('.txt').exists():
            known[meta['sha256']] = path
    for row in targets() if rows is None else rows:
        ident = key(row['링크'])
        meta_path = local / (ident + '.json')
        if refresh:
            if not meta_path.exists():
                continue
            old = g2b_merge.read_json(meta_path)
            old_zip = (row['구매건_id'] in legacy_zip and old.get('형식') == 'ZIP' and old.get('추출버전') == 1)
            ole_error = old['상태'] == '읽기 실패: OSError' and old.get('sha256') and not old.get('추출버전')
            if not (old_zip or ole_error):
                continue
        elif meta_path.exists():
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
                        name = response_filename(response.headers)
                    if len(data) > MAX_SIZE:
                        meta = {'상태': '파일 크기 초과'}
                        break
                    meta = {'sha256': hashlib.sha256(data).hexdigest(), '바이트': len(data)}
                    if not refresh and meta['sha256'] in known:
                        previous = known[meta['sha256']]
                        meta = json.loads(previous.read_text(encoding='utf-8'))
                        meta.pop('응답_파일이름', None)
                        if name:
                            meta['응답_파일이름'] = name
                        (local / (ident + '.txt')).write_text(previous.with_suffix('.txt').read_text(encoding='utf-8'), encoding='utf-8')
                        break
                    if data.lstrip().lower().startswith((b'<!doctype html', b'<html')):
                        meta['상태'] = '접근 차단 또는 로그인 페이지'
                        meta['형식'] = 'HTML'
                        break
                    unread = []
                    meta['추출버전'] = 2
                    kind, body = extract(data, unread=unread)
                    meta['형식'] = kind
                    if name:
                        meta['응답_파일이름'] = name
                    if unread:
                        meta['일부_읽기_실패'] = True
                    if not body.strip():
                        meta['상태'] = '글자 추출 불가(스캔)' if kind == 'PDF' else '글자 추출 불가(압축파일)' if kind == 'ZIP' else '글자 추출 불가'
                    else:
                        (local / (ident + '.txt')).write_text(redact(body), encoding='utf-8')
                        meta['상태'] = '읽음'
                    break
                except urllib.error.HTTPError as error:
                    meta['상태'] = '접근 차단 또는 로그인' if error.code in (401, 403) else 'HTTP 오류 ' + str(error.code)
                    if error.code in (401, 403):
                        break
                except ValueError as error:
                    reason = str(error)
                    allowed_reasons = ('지원하지 않는 형식', 'XLS 읽기 실패', '압축 해제 크기 초과', '압축 해제 크기 초과 또는 손상', 'HWP 레코드 손상', '중첩 압축은 읽지 않음', '허용되지 않은 이동 주소')
                    meta['상태'] = reason if reason in allowed_reasons else '읽기 실패: ValueError'
                    break
                except Exception as error:
                    meta['상태'] = '읽기 실패: ' + type(error).__name__
                    if not isinstance(error, (urllib.error.URLError, TimeoutError)):
                        break
            # 실패를 기록해 반복 실행에서 같은 요청을 무한히 재시도하지 않는다.
        g2b_merge.write_json(meta_path, meta)
        if meta.get('sha256') and meta['상태'] == '읽음':
            known[meta['sha256']] = meta_path


def document_type(name):
    for word, label in [('규격', '규격서'), ('과업', '과업지시서'), ('공고', '공고문'), ('제안요청', '제안요청서'), ('서식', '서식·각서'), ('각서', '서식·각서')]:
        if word in name:
            return label
    return '그 밖'


def normalize(text):
    return re.sub(r'\s+', '', text)


DEVICE = (
    r'(?:[체채]\s*성\s*분|체\s*지\s*방|체\s*수\s*분|(?:생체\s*전기\s*)?임피던스)\s*'
    r'(?:(?:측정|분석|검사)\s*(?:기(?:기|계)?|계|장비|장치)|계)(?!능|록|법|준|술|관)'
    r'|body\s*(?:composition|fat)\s*(?:analy[sz]er|monitor)'
)
ITEM = re.compile(
    r'^\s*(?:(?:[\d.\-]+\s*[.)-]?|[가-힣][.)]|[○●□■▪•*·▶※\-]+|\|)\s+)*'
    r'(?:(?:물품명|품명|품목|장비명|기자재명|제품명|세부품명|(?:구입\s*|구매\s*)?물품|구입\s*품목)\s*[:：|]\s*)?'
    r'(?P<device>' + DEVICE + r')(?=\s*(?:$|[\d\s([<:：|/.,-]|InBody))', re.I
)
MODEL_ROW = re.compile(
    r'(?<!\w)\d+\s*(?:' + DEVICE + r'|인바디)\s+(?:InBody|BWA)[ -]?\d+[A-Za-z]*\s+'
    r'(?:(?:대|식|개|EA)\s+\d+|\d+(?:\s*(?:대|식|개|EA)(?=\s|$))?)'
    r'(?:\s+\(주\)\s*인바디)?', re.I
)
MEDICAL_ITEM = re.compile(r'(?:' + DEVICE + r')\s*\(\s*의료기기\s*인증제품\s*\)', re.I)
SEGMENTAL_SPEC = re.compile(r'(?<![A-Za-z0-9])DSM[- ]?BIA(?![A-Za-z0-9])', re.I)
ITEM_SIZE = re.compile(
    r'(?:\d+(?:\.\d+)?\s*(?:\([WLDH]\)\s*)?[×x*]\s*)*'
    r'\d+(?:\.\d+)?\s*(?:\([WLDH]\)\s*)?(?:mm|cm|㎜|㎝)(?=\s|$|[,.)])', re.I
)
ITEM_QUANTITY = re.compile(r'\d+\s*(?:대|세트|식|EA)$', re.I)
NOT_ITEM = re.compile(
    r'기\s*사용|사용\s*중|기\s*보유|보유\s*(?:중|장비)|기\s*설치|기존|호환|연동|연계|납품\s*실적'
    r'|동물\s*용|실험\s*동물|가정\s*용|골밀도|\bDE?XA\b|A/S|소모품|결과지\s*(?:구입|구매)'
    r'|지원\s*(?:여부|가능)|과\s*같은|에서\s*사용|구매\s*(?:제외|대상\s*아님)|보유\s*현황', re.I
)


def purchase_evidence(body, title=''):
    # 한글 파일의 제어문자와 PDF 줄바꿈이 품목명 앞에 남을 수 있다.
    body = re.sub(r'[\x00-\x09\x0b\x0c\x0e-\x1f][^\n]\x00[^\n]\x00{3,}', ' ', body)
    lines = [' '.join(line.split()) for line in re.sub(r'[\x00-\x08\x0e-\x1f]+', ' ', body).splitlines()]
    lines = [line for line in lines if line]
    candidates = []
    home_project = g2b_merge.HOME.search(title) or re.search(r'가정\s*용\s*체중계', title)
    for index, line in enumerate(lines):
        if NOT_ITEM.search(line):
            continue
        strong = MODEL_ROW.search(line) or MEDICAL_ITEM.search(line)
        if strong:
            candidates.append((4, strong[0]))
        if len(line) > 200:
            continue
        item = ITEM.match(line)
        if item and not home_project:
            score = 3 if re.search(r'\binbody\s*\d|\d\s*(?:대|세트|식)\b', line, re.I) else 2
            if item.end() == len(line) and index + 1 < len(lines):
                detail = lines[index + 1]
                size = ITEM_SIZE.match(detail) or re.match(r'규격\s*[:：]\s*\S', detail)
                quantity = ITEM_QUANTITY.fullmatch(detail) or re.match(r'수량\s*[:：]\s*\d', detail)
                if (size or quantity) and not NOT_ITEM.search(detail) and len(line) + len(detail) < 200:
                    line += ' ' + detail
                    if (size and index + 2 < len(lines) and re.fullmatch(r'\d+', lines[index + 2])
                            and len(line) + len(lines[index + 2]) < 200):
                        line += ' ' + lines[index + 2]
            candidates.append((score, line))
        elif SEGMENTAL_SPEC.search(line) and re.search(r'인체|부위별|체성분|위상각', line):
            candidates.append((1, line))
    return max(candidates, key=lambda item: item[0])[1] if candidates else None


def build(output_dir=None, *, local=LOCAL):
    output_dir = output_dir or OUTPUT.parent
    attachment_path = output_dir / g2b_merge.ATTACHMENTS
    purchase_path = output_dir / g2b_merge.PURCHASES
    purchases = g2b_merge.read_json(purchase_path)
    records = g2b_merge.read_json(output_dir / g2b_merge.RECORDS)['자료']
    rows = targets(purchases['자료'], records)
    ai_path = output_dir / 'g2b-attachments-ai.json'
    additions = json.loads(ai_path.read_text(encoding='utf-8'))['자료'] if ai_path.exists() else []
    previous = {}
    if attachment_path.exists():
        previous = {attachment_id(row): row for row in g2b_merge.read_json(attachment_path)['자료']}
    reference = {p['구매건_id']: p['제목'] or '' for p in purchases['자료']
                 if p['구분'] == '참고' or p.get('첨부_확인')}
    by_link = {}
    for item in additions:
        by_link.setdefault(attachment_id(item), []).append(item)
    if set(by_link) - {attachment_id(row) for row in rows}:
        raise ValueError('확인할 수 없는 첨부 링크')
    for row in rows:
        ident = key(row['링크'])
        meta_path, text_path = local / (ident + '.json'), local / (ident + '.txt')
        old = previous.get(attachment_id(row))
        extra = [{field: item[field] for field in ('항목', '값', '근거', '구분', '주의')}
                 for item in by_link.get(attachment_id(row), [])]
        if not meta_path.exists() and old and old['상태'] != '미수집' and old['정보'] == extra:
            # Git의 추출 결과는 원문 캐시 없이도 재생할 수 있다.
            row.update(old)
            continue
        meta = json.loads(meta_path.read_text(encoding='utf-8')) if meta_path.exists() else {'상태': '미수집'}
        row.update(meta)
        if not row['파일이름']:
            row['파일이름'] = row.pop('응답_파일이름', '')
        else:
            row.pop('응답_파일이름', None)
        row['문서종류'] = document_type(row['파일이름'])
        body = text_path.read_text(encoding='utf-8') if text_path.exists() and meta['상태'] == '읽음' else ''
        if not body and row['상태'] == '읽음':
            row['상태'] = '추출 글 없음'
        row['글자수'] = len(body)
        if row['구매건_id'] in reference:
            row['체성분_근거'] = purchase_evidence(body, reference[row['구매건_id']])
            if row['체성분_근거'] and not row['파일이름']:
                sequence = urllib.parse.parse_qs(urllib.parse.urlsplit(row['링크']).query).get('fileSeq', [''])[0]
                suffix = sequence if re.fullmatch(r'[0-9]{1,4}', sequence) else ident[:12]
                row['파일이름'] = f"{row['번호']}-첨부{suffix}.{row['형식'].lower()}"
                row['파일이름_출처'] = '표시용 이름'
            if row.get('형식') == 'ZIP' and row.get('추출버전', 0) < 2:
                row['압축_내부_미확인'] = True
        for item in extra:
            if not item.get('근거') or normalize(item['근거']) not in normalize(body):
                raise ValueError('직접 입력 정보의 근거를 확인하세요')
        row['정보'] = extra
    g2b_merge.apply_attachment_results(purchases['자료'], records, rows, date.fromisoformat(purchases['기준일']))
    g2b_merge.write_json(attachment_path, {'건수': len(rows), '자료': rows})
    g2b_merge.write_json(purchase_path, purchases)


def attachment_id(row):
    return tuple(row[field] for field in ('구매건_id', '종류', '번호', '차수', '링크'))


if __name__ == '__main__':
    if len(sys.argv) != 2 or sys.argv[1] not in ('fetch', 'refresh', 'build'):
        raise SystemExit('사용법: python scripts/g2b_attach.py fetch|refresh|build')
    if sys.argv[1] == 'build':
        build()
    else:
        fetch(refresh=sys.argv[1] == 'refresh')
