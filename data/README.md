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
| `g2b-purchases.json` | 같은 구매끼리 묶은 목록 | `scripts/g2b_merge.py` |
| `g2b-records.json` | 중복을 지운 발주계획·사전규격·공고·낙찰·계약 | `scripts/g2b_merge.py` |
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
