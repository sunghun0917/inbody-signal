# 데이터 폴더 안내

처음이라면 `processed/g2b-purchases.json`(나라장터 구매)과 `processed/agreement-cases.json`(웹 사례)부터 본다.

| 폴더 | 내용 | 직접 고치나 |
|---|---|---|
| `raw/` | 공공 API에서 받은 원본. 받은 날짜별로 나눔 | 고치지 않음 |
| `processed/` | 원본을 정리한 결과 | 아래 표 참고 |
| `reference/` | 인바디 제품 목록, 분류에 쓰는 단어 목록 | 필요할 때 |
| `local/` | 웹 원문 전체와 나라장터 수집 스크립트. Git에 올리지 않음 | 고치지 않음 |

## processed

| 파일 | 내용 | 만든 방법 |
|---|---|---|
| **나라장터** | | |
| `g2b-purchases.json` | 같은 구매끼리 묶은 목록. 참고 구매의 첨부 판정과 근거 포함 | `scripts/g2b_merge.py`, `scripts/g2b_attach.py build` |
| `g2b-records.json` | 중복을 지운 발주계획·사전규격·공고·낙찰·계약 | `scripts/g2b_merge.py` |
| `g2b-attachments.json` | 직접·참고 구매의 사전규격·입찰공고 첨부별 읽기 상태와 근거 | `scripts/g2b_attach.py build` |
| `csv/` | DB에 넣을 자료를 모은 통합표(0), API 원본(1~6), 웹 검색 사례(7)를 사람이 읽도록 만든 표. 0번은 나라장터·첨부 정보·웹 사례·활용 사례·지자체 소식을 담고 `DB 저장` 열로 넣을지를 표시 | `scripts/raw_csv.py` |
| **웹** | | |
| `agreement-cases.json` | 구매·설치·기증·협약 사례 | 웹 검색 후 원문을 확인해 정리 |
| `usage-evidence.json` | 인바디 홈페이지의 활용 사례. 구매 근거가 아님 | 홈페이지를 보고 정리 |
| `web-sources.json` | 위 자료의 원문 링크와 근거 문장 확인 결과 | `scripts/web_fetch.py` |
| **둘을 합친 것** | | |
| `purchase-events.json` | 웹 사례와 나라장터 기록을 구매 단계로 이은 시험판(ADR-0020, 묶는 기준은 ADR-0025) | 원문을 보고 정리 |
| `features.json` | 사례마다 붙인 꼬리표(기관 유형, 변화, 대상, 목적, 장소 등) | `scripts/features.py` |
| `features-web-ai.json` | 웹 사례의 꼬리표. `features.json`의 입력 | AI가 본문을 읽고 작성 |
| `organizations.json` | 기관 목록 | `scripts/features.py` |

### 나라장터 첨부 반영

1. `python scripts/g2b_merge.py --기준일 2026-12-18`로 구매와 자료 목록을 만든다.
2. 새 첨부가 있으면 `uv run --no-project --with pypdf --with olefile --with xlrd python scripts/g2b_attach.py fetch`로 받아 개인정보를 가린 글을 `data/local/g2b-attach/redacted/`에 저장한다. 기존 참고 첨부의 ZIP 추출버전 1과 기존 OLE 읽기 오류를 다시 확인할 때는 같은 명령에서 `fetch` 대신 `refresh`를 실행한다.
3. `uv run --no-project --with pypdf --with olefile --with xlrd python scripts/g2b_attach.py build`로 캐시를 읽어 첨부 결과와 구매 판정을 갱신한다. 체크아웃에 캐시가 없으면 저장된 첨부 결과로 재생할 수 있다.
4. `python scripts/raw_csv.py`로 CSV를 다시 만든다.

참고 구매의 `첨부_확인`에 `있음`, `없음`, `확인 불가`를 기록한다. 체성분 장비 구매를 확인한 경우 `직접`으로 분류하고, 근거 문장·파일·링크·상위 문서 번호·차수·공개일을 함께 남긴다. 통합 시 기준일까지 공개된 첨부만 구매 판정에 쓴다.
