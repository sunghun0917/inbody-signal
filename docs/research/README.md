# 자료조사

조사한 자료와 출처를 모은 목록이다. 문서와 발표에서 근거를 댈 때는 자료 번호(R-00)로 가리킨다.

서비스가 수집하는 시그널 원본은 여기가 아니라 수집 데이터 저장소에 둔다.

## 수집 출처별 안내

| 수집 출처 | 폴더 | 주요 자료 |
|---|---|---|
| 공공데이터 API | [public-data-api/](public-data-api/) | [수집·통합 결과](../report/2026-12-18-public-data.md), [수집 정의 JSON](public-data-api/data-sources.json), [민간 병원 데이터](public-data-api/private-hospital-data.md), [API 명세·Swagger](public-data-api/specs/), [구매 단계 연결](public-data-api/purchase-events.md) |
| Perplexity | [perplexity/](perplexity/) | [구매·협약 사례](perplexity/agreement-cases.md), [구매 전 소식](perplexity/purchase-lead-news.md), [검색 API 비교](perplexity/search-api-comparison.md) |
| 인바디 사이트 | [inbody-site/](inbody-site/) | [도입 사례·질환별 활용](inbody-site/usage-evidence.md) |

구매 단계 연결은 나라장터 자료와 검색으로 찾은 사례를 함께 쓴다. 구매 전 소식은 나라장터 계약을 기준으로 Perplexity에서 이전 소식을 찾았고, 구매·협약 사례의 헤링스(C-66)는 인바디 뉴스룸에서 직접 확인했다. 수집 정의 JSON에는 공공데이터 API와 Perplexity 설정이 함께 있다.

국내안 v0.7을 원문과 대조한 결과는 [근거 확인](kr-v0.7-source-check.md)에 있다. 원문 근거 번호(R-00)는 아래 자료 목록에서, 원본과 가공 JSON은 [데이터 폴더](../../data/README.md)에서 찾을 수 있다.

## 확인 수준

- **분석:** 파일이나 응답을 받아 직접 집계했다.
- **원문:** 해당 페이지나 명세를 읽었다.
- **검색:** 검색 결과에서만 봤다. 근거로 쓰기 전에 원문을 확인해야 한다.
- **실패:** 접근했지만 내용을 얻지 못했다.

## 자료 목록

확인일은 따로 적지 않으면 2026-12-16이다.

| 번호 | 자료 | 발행 | 확인 수준 | 쓰인 곳 | 정리 |
|---|---|---|---|---|---|
| R-01 | [인바디 중국, 글로벌 빅파마와 손잡고 中 GLP-1 시장 공략](https://www.kpanews.co.kr/news/articleView.html?idxno=536446) | 약사공론, 2026-06-10 | 원문 | ADR-0001, 0005 | 사례 |
| R-02 | AX 기획 및 개발 면접 사전과제 안내문 (루트의 PDF) | 인바디 | 원문 | 요구사항 전체 | 공개 저장소에 올리지 않는다 |
| R-03 | [의료장비 상세 현황](https://www.data.go.kr/data/15051055/fileData.do) | 건강보험심사평가원, 2026-02-23 | 분석 | ADR-0002 | [민간 병원](public-data-api/private-hospital-data.md), [명세](public-data-api/specs/hira-equipment.md) |
| R-04 | [건강_의원 조회서비스](https://www.data.go.kr/data/15154874/openapi.do) | 행정안전부, 2026-12-14 수정 | 원문 | ADR-0001, 0007 | [민간 병원](public-data-api/private-hospital-data.md), [명세](public-data-api/specs/clinic-license.md) |
| R-05 | [건강_병원 조회서비스](https://www.data.go.kr/data/15154458/openapi.do) | 행정안전부, 2026-12-09 수정 | 원문 | ADR-0001, 0007 | [민간 병원](public-data-api/private-hospital-data.md), [명세](public-data-api/specs/hospital-license.md) |
| R-06 | [국가건강검진기관정보 코드 조회서비스](https://data.go.kr/catalog/15154423/openapi.json) | 국민건강보험공단 | 검색 | 쓰지 않음 | [민간 병원](public-data-api/private-hospital-data.md) |
| R-07 | [나라장터 발주계획현황서비스](https://www.data.go.kr/data/15129462/openapi.do) | 조달청, 2026-11-20 수정 | 원문 | ADR-0007 | [수집 출처](../report/2026-12-18-public-data.md), [명세](public-data-api/specs/g2b-order-plan.md) |
| R-08 | [나라장터 사전규격정보서비스](https://www.data.go.kr/data/15129437/openapi.do) | 조달청, 2026-08-10 수정 | 원문 | ADR-0007 | [수집 출처](../report/2026-12-18-public-data.md), [명세](public-data-api/specs/g2b-pre-spec.md) |
| R-09 | [나라장터 입찰공고정보서비스](https://www.data.go.kr/data/15129394/openapi.do) | 조달청, 2026-11-10 수정 | 원문 | ADR-0007 | [수집 출처](../report/2026-12-18-public-data.md), [명세](public-data-api/specs/g2b-bid-notice.md) |
| R-10 | [지방정부 공공문서 통합정보](https://www.data.go.kr/data/15179326/openapi.do) | 한국지역정보개발원, 2026-12-07 수정 | 원문 | ADR-0007 | [수집 출처](../report/2026-12-18-public-data.md), [명세](public-data-api/specs/local-gov-documents.md) |
| R-11 | [정책브리핑 정책뉴스 API](https://www.data.go.kr/data/15095335/openapi.do) | 문화체육관광부, 2026-11-10 수정 | 원문 | ADR-0007 | [수집 출처](../report/2026-12-18-public-data.md), [명세](public-data-api/specs/policy-news.md) |
| R-12 | [네이버 뉴스 검색 API](https://api.ncloud-docs.com/docs/naver-api-hub-search-news) | 네이버클라우드, 2026-11-24 수정 | 원문 | ADR-0007 | [수집 출처](../report/2026-12-18-public-data.md) |
| R-13 | 정책브리핑 RSS (`korea.kr/rss/`의 주소 3개) | 문화체육관광부 | 실패 | ADR-0007 | 모두 404. 현재 RSS 주소는 확인하지 않음 |
| R-14 | [과제 제출 안내](https://inbodychat.kr/ai-task) | 인바디 | 실패 | 요구사항 미결 사항 | 본문이 보이지 않음. 브라우저로 확인 필요 |
| R-15 | [체성분분석기 입찰 사례: 평택 송탄보건소](https://www.sankun.com/bid-info/dXU_eZCw_gL9kofx6VZJ-qCusG7UWd6vK-IcGiG-Wwg) 외 세종시 보건소·경남대·안동의료원 | 산군(민간 입찰정보) | 검색 | ADR-0010 | 2026-12-16 검색 요약만 확인. 원문 페이지는 자동 접근에 빈 응답. 나라장터 API로 재확인 필요 (송탄 공고번호 R26BK01526152-000) |
| R-16 | [구로구보건소 대사증후군 검사](https://www.guro.go.kr/health/contents.do?key=1392) | 구로구 | 원문 | ADR-0011 | 검사 항목에 체성분 측정 포함. 2026-12-17 확인 |
| R-17 | [금천구보건소 프로그램 안내](https://www.geumcheon.go.kr/health/contents.do?key=4860) | 금천구 | 원문 | ADR-0011 | 대사증후군 검진과 체력측정에 체성분검사 포함. 2026-12-17 확인 |
| R-18 | [근감소증 진단 관련 기사](https://mobile.newsis.com/view/NISX20260225_0003526328) | 뉴시스, 2026-02-25 | 원문 | ADR-0011 | 근력·신체 기능·근육량으로 진단, 근육량은 DXA나 BIA로 확인. 학회 지침 원문은 미확인. 2026-12-17 확인 |
| R-19 | [복지부 "위고비 급여심사 착수"](https://dailypharm.com/user/news/344224) | 데일리팜, 2026-11-05 | 원문 | ADR-0011 | 급여 적정성 검토 착수, 관리급여 검토 예정. 체성분 측정 언급은 없음. 2026-12-17 확인 |
| R-20 | [건강체력교실 운영 자료](https://www.goe.go.kr/resource/goe/na/bbs_2455/2025/06/b4d38f14-4163-4af1-9ab4-a5f883621c3d.pdf) | 경기도교육청, 2025 | 검색 | ADR-0011 | 비만 평가가 체질량지수 기준이라는 요약. 현행 학교건강검사규칙 확인 필요. 2026-12-17 확인 |
| R-21 | [SAM.gov 공고 공개 파일](https://sam.gov/data-services/Contract%20Opportunities) | 미국 GSA | 분석 | ADR-0013, 0014 | PoC. 2026-12-17 확인 |
| R-22 | [USAspending API](https://api.usaspending.gov/docs/endpoints) | 미국 재무부 | 분석 | ADR-0013, 0014 | PoC. 2026-12-17 확인 |
| R-23 | [공군 주방위군 InBody 770S 단독 구매 사유](https://sam.gov/workspace/contract/opp/17188611c6c84b3eb4a13fdcfe8fcd5a/view) | 미 공군 주방위군, 2026-07-14 | 분석 | ADR-0014 | 공개 파일의 본문에서 규정 인용 확인. 규정 원문은 미확인. 2026-12-17 확인 |
| R-24 | [공군 주방위군 계약 W50S6S26FA009](https://www.usaspending.gov/award/CONT_AWD_W50S6S26FA009_9700_36F79722D0074_3600) | USAspending, 2026-07-08 | 분석 | ADR-0014 | 계약 설명에 2026년 3월 규정 개정이 구매 이유로 적힘. 2026-12-17 확인 |
| R-25 | [해군 HPO 프로그램 9개 기지 확대](https://www.stripes.com/branches/navy/2026-11-16/navy-expansion-human-performance-program-23485631.html) | Stars and Stripes, 2026-11-16 | 원문 | ADR-0014 | 2026-12-17 확인 |
| R-26 | [육군 체성분 정책과 웰니스센터](https://www.stripes.com/branches/army/2026-08-04/army-body-composition-wellness-centers-22459245.html) | Stars and Stripes, 2026-08-05 | 원문 | ADR-0014 | 육군 지침 원문은 자동 접근이 막혀 미확인. 2026-12-17 확인 |
| R-27 | [VA 보도자료 RSS](https://news.va.gov/press-room/feed/), 공군·해군·DVIDS RSS | 각 기관 | 원문 | ADR-0013, 0014 | VA는 2025년 5월 이후 글 확인, 나머지는 응답만 확인. 2026-12-17 확인 |
| R-28 | [SAM.gov 공고 API 문서](https://open.gsa.gov/api/get-opportunities-public-api/) | 미국 GSA | 원문 | ADR-0013 | 키 필요, 조회 기간 최대 1년. 호출 한도 수치는 확인 못 함. 2026-12-17 확인 |
| R-29 | [인바디 지역별 매출 기사](https://dailypharm.com/user/news/336149) | 데일리팜 | 원문 | 발표 | 2025년 미국 비중 39%, 국내 17%라고 보도. 공시 원문은 미확인. 2026-12-17 확인 |
| R-30 | [ClinicalTrials.gov API](https://clinicaltrials.gov/data-api/api) | 미국 국립의학도서관 | 분석 | 요구사항 v0.5, ADR-0015 | 시그널 출처. 2026-12-17 확인 |
| R-31 | [NPPES 기관 등록 파일](https://download.cms.gov/nppes/NPI_Files.html) | 미국 CMS | 분석 | 요구사항 v0.5, ADR-0015 | 시그널 출처. 2026-12-17 확인 |
| R-32 | [Medicare 의료진별 청구 자료](https://data.cms.gov/provider-summary-by-type-of-service/medicare-physician-other-practitioners/medicare-physician-other-practitioners-by-provider-and-service) | 미국 CMS | 분석 | 미정 | 체성분 측정 코드 0358T. 2026-12-17 확인 |
| R-33 | [메디케어 GLP-1 한시 보장](https://www.kff.org/medicare/what-to-know-about-the-balance-model-for-glp-1s-in-medicare-and-medicaid/) | KFF, 2026-05-11 | 원문 | 요구사항 v0.5 | 2026년 7월 ~ 2027년 말. 체성분 측정 조건은 확인되지 않음. 2026-12-17 확인 |
| R-34 | [UC Davis Health 비만 클리닉 개소](https://health.ucdavis.edu/cht/news/headlines/uc-davis-health-opens-obesity-clinic-/2026/03) | UC Davis Health, 2026-03-10 | 원문 | 미정 | 2026-12-17 확인 |
| R-35 | [Orlando Health 비만수술 센터 착공](https://www.orlandohealth.com/content-hub/orlando-health-breaks-ground-on-new-weight-loss-and-bariatric-surgery-institute) | Orlando Health, 2026-02 | 검색 | 미정 | 자동 접근 제한으로 원문 미확인. 2026-12-17 확인 |
| R-36 | [국립보건원 InBody 770 계약 75N95023P00409](https://www.usaspending.gov/award/CONT_AWD_75N95023P00409_7529_-NONE-_-NONE-), [NIDA 연구 NCT06015893](https://clinicaltrials.gov/study/NCT06015893) | 미국 NIH | 원문 | 요구사항 v0.5, ADR-0015 | 세마글루타이드 연구가 구매 이유. 두 자료가 같은 연구인지는 확정 불가. 2026-12-17 확인 |
| R-37 | [노화 연구 NCT07923630](https://clinicaltrials.gov/study/NCT07923630) | 텍사스대 샌안토니오, 2026-11-06 | 원문 | 요구사항 v0.5 | `추가 확인` 시연 사례. 2026-12-17 확인 |
| R-38 | 병원 소식 30곳(사이트맵 22곳, RSS 8곳) | 각 병원 | 분석 | 요구사항 v0.6 | 목록. 이용 조건은 미확인. 2026-12-17 확인 |
| R-39 | [해군 HPO 확대 원문](https://www.dvidshub.net/news/579441/navy-to-expand-human-performance-optimization-program-across-installations) | 미 해군(DVIDS), 2026-11-16 | 원문 | 요구사항 v0.6 | 10개 기지 계획. R-25 기사의 9곳과 수가 다름. 2026-12-17 확인 |
| R-40 | [포트폴크 군 웰니스센터 개소](https://www.dvidshub.net/news/561140/building-a-culture-of-health-bjach-opens-armed-forces-wellness-center-at-fort-polk) | 미 육군(DVIDS), 2026-03-23 | 원문 | 요구사항 v0.6 | 체성분 분석 제공. 장비는 미확인. 2026-12-17 확인 |
| R-41 | 지방정부 조달 자료(LA 카운티, 뉴욕시, 쿡 카운티) | 각 지방정부 | 분석 | 요구사항 v0.6 | 시그널 출처. 체성분 관련 0건. 2026-12-17 확인 |
| R-42 | [OECD 인구 전망(Health at a Glance 2025)](https://www.oecd.org/en/publications/2025/11/health-at-a-glance-2025_a894f72e/full-report/demographic-trends_257a22c9.html) | OECD, 2025 | 검색 | 국내안 v0.7 | 원문 페이지는 403. [근거 확인](kr-v0.7-source-check.md). 2026-12-17 확인 |
| R-43 | [돌봄통합지원법](https://www.law.go.kr/LSW/lsInfoP.do?efYd=20260327&lsiSeq=265469) | 국가법령정보센터 | 원문 | 국내안 v0.7 | 시행일만 확인. [근거 확인](kr-v0.7-source-check.md). 2026-12-17 확인 |
| R-44 | [노쇠예방관리 시범사업 선정](https://e-health.go.kr/gh/heNws/selectBbsDtlViewInfo.do?bbsId=U00190&bbsNo=420943&menuId=200049) | 보건복지부, 2026-05-28 | 원문 | 국내안 v0.7 | [근거 확인](kr-v0.7-source-check.md). 2026-12-17 확인 |
| R-45 | [춘천시 시범사업 선정](https://www.chuncheon.go.kr/mayor/newsroom/press-release/?flag=view&nttId=520444) | 춘천시, 2026-05-29 | 원문 | 국내안 v0.7 | 체성분 사전·사후 평가. [근거 확인](kr-v0.7-source-check.md). 2026-12-17 확인 |
| R-46 | [서울시 비만 예방 보도자료](https://www.seoul.go.kr/news/news_report.do?bbsNo=158&nttNo=462805) | 서울시, 2026-07-28 | 원문 | 국내안 v0.7 | 자동 수집 금지. [근거 확인](kr-v0.7-source-check.md). 2026-12-17 확인 |
| R-47 | [계룡시보건소 구매 공고문 R26BK01454794](https://www.g2b.go.kr/pn/pnp/pnpe/UntyAtchFile/downloadFile.do?bidPbancNo=R26BK01454794&bidPbancOrd=000&fileSeq=2&fileType=&prcmBsneSeCd=01) | 계룡시보건소, 2026-04-09 | 원문 | 국내안 v0.7 | [근거 확인](kr-v0.7-source-check.md). 2026-12-17 확인 |
| R-48 | [계룡시 계약](https://gyeryong.go.kr/gyeyak/prog/ctrt02/contract/sub04_04/3/202600310533/view.do?pageIndex=1), [지출](https://gyeryong.go.kr/gyeyak/prog/lfApp/sub01_1105.do?dbiz_cd=5580000200830112&dept_cd=1105021&fis_year=2026) | 계룡시, 2026-04-17 / 05-06 | 원문 | 국내안 v0.7 | 자동 수집 금지. [근거 확인](kr-v0.7-source-check.md). 2026-12-17 확인 |
| R-49 | 인바디 제31기 3분기 보고서([DART](https://dart.fss.or.kr/)) | 인바디, 2026-11-16 | 원문 | 국내안 v0.7 | 국내 12%, 해외 88%, 미국 36%. R-29보다 최신. [근거 확인](kr-v0.7-source-check.md). 2026-12-17 확인 |
| R-50 | [국립암센터 체성분분석기 구매](https://ncc.re.kr/boardView.ncc?ntcId=8944&pageNum=1&uri=notice04)(사전규격·입찰·재공고) | 국립암센터, 2026-11-09 ~ 26 | 원문 | 국내안 v0.7 | 첨부 미확인. [근거 확인](kr-v0.7-source-check.md). 2026-12-17 확인 |
| R-51 | [나라장터 계약과정통합공개서비스](https://www.data.go.kr/data/15129459/openapi.do) | 조달청, 2026-05-15 수정 | 원문 | 국내안 v0.7 | 자동승인, 개발계정 1,000건. [근거 확인](kr-v0.7-source-check.md). 2026-12-17 확인 |
| R-52 | [인바디 전문가용 제품](https://inbody.com/kr/ko/products/category/body-composition) | 인바디 | 원문 | 국내안 v0.7 | [근거 확인](kr-v0.7-source-check.md). 2026-12-17 확인 |
| R-53 | Tavily [요금](https://docs.tavily.com/documentation/api-credits.md), [검색 API](https://docs.tavily.com/documentation/api-reference/endpoint/search.md), [약관](https://www.tavily.com/terms) | Tavily | 원문 | 검색 API 선택 | 월 1,000크레딧 무료, 기본 검색 1크레딧. 발표일은 베타이며 없을 수 있음. 약관을 검색어로 훑었을 때 결과 저장 금지 조항은 찾지 못함. 2026-12-17 확인 |
| R-54 | Exa [요금](https://exa.ai/pricing), [약관](https://exa.ai/assets/Exa_Labs_Terms_of_Service.pdf) | Exa | 원문 | 검색 API 선택 | 월 10달러 크레딧 무료. 서비스에서 얻은 정보의 2차 저작 등을 제한하는 조항 있음. 2026-12-17 확인 |
| R-55 | Brave [요금](https://brave.com/search/api/), [약관](https://api-dashboard.search.brave.com/terms-of-service) | Brave | 원문 | 검색 API 선택 | 월 5달러 크레딧(약 1,000건). 일시 보관 외 결과 저장 금지. 2026-12-17 확인 |
| R-56 | [네이버 오픈API 약관](https://developers.naver.com/products/terms/) | 네이버 | 원문 | 검색 API 선택 | 검색 결과의 AI 입력 금지. 서버 보관은 이력 조회 목적으로 최대 21일. NAVER API HUB 약관은 미확인. 2026-12-17 확인 |
| R-57 | [Firecrawl 요금](https://www.firecrawl.dev/pricing), [Serper](https://serper.dev/) | 각 회사 | 원문 | 검색 API 선택 | Firecrawl 월 1,000크레딧(검색 500회), Serper 2,500건 무료. 약관 미확인. 2026-12-17 확인 |
| R-58 | [인바디 뉴스룸](https://inbody.com/kr/ko/company/pr-center/newsroom), [정부·공공기관 활용 사례](https://inbody.com/kr/ko/application/fields/public-institution) | 인바디 | 분석 | ADR-0018 | 뉴스룸 115건의 제목과 공공기관 관련 단어를 확인. 특정 보건소·지자체의 구매 기사는 찾지 못함. 활용 사례는 기관명이 익명이고 날짜 없음. robots.txt는 일반 수집 허용, 이용약관 미확인. 2026-12-17 확인 |
| R-59 | [LightRAG README](https://github.com/HKUDS/LightRAG), [Core API 문서](https://github.com/HKUDS/LightRAG/blob/main/docs/ProgramingWithCore.md) | HKUDS, v1.5.8 | 원문 | ADR-0018 | MIT, Python 3.11 이상. 기본 저장소는 로컬 파일이며 소규모 시험용. 직접 실행해 보지는 않음. 2026-12-17 확인 |
| R-60 | [OpenAI API 요금](https://developers.openai.com/api/docs/pricing) | OpenAI | 원문 | ADR-0018 | 표준 요금 `gpt-6-luna` 0.10 / 0.50달러, `gpt-6.2-sol` 2.00 / 10.00달러(100만 토큰당 입력 / 출력). 임베딩은 `text-embedding-3-large` 0.13달러, `text-embedding-3-small` 0.02달러. `gpt-6.1-terra` 1.00 / 5.00달러, `gpt-6.3-astra` 8.00 / 40.00달러. 2026-12-19 확인 |
| R-61 | Perplexity [Search API](https://docs.perplexity.ai/docs/search/overview.md), [요금](https://docs.perplexity.ai/docs/getting-started/pricing.md), [Time Machine](https://docs.perplexity.ai/docs/search/time-machine.md), [검색 약관](https://www.perplexity.ai/hub/legal/perplexity-api-terms-of-service-search) | Perplexity | 원문(약관은 검색) | 검색 API 선택 | 1,000건당 5달러, Fast Search 1달러. 무료 한도는 찾지 못함. 국가·언어·날짜 필터 있음. 과거 시점 검색은 365일 이내, 일반 등급은 총 50회. 약관 페이지는 자동 접근이 막혀(403) 저장 조건 미확인. 2026-12-17 확인 |
| R-62 | Tavily·Perplexity 검색 성능: [monologg 후기](https://monologg.kr/posts/2026/11/18/2026-11-18-claude-code-ops-search-mcp/), [cloro 벤치마크](https://github.com/cloro-dev/web-search-api-benchmark), [AIMultiple](https://aimultiple.com/agentic-search), [Vicaro](https://vicaro.com/blog/exa-vs-tavily-vs-parallel-search-api-benchmark) | 개인 블로그·각 회사, 2026 | 원문 | 검색 API 선택 | 네 자료 중 둘을 직접 비교한 셋 모두 Perplexity가 높음. 한국어는 monologg 한 편(질문 50개, AI 채점). cloro는 검색 API 판매사. 우리 검색어로는 시험하지 않음. 2026-12-17 확인 |
| R-63 | [Tavily·Perplexity 직접 비교](perplexity/search-api-comparison.md) | 직접 실행, 2026-12-17 | 분석 | 검색 API 선택 | 검색어 20개. 2점 사건 Tavily 10, Perplexity 27. AI가 채점했고 사람의 표본 채점은 아직 |
| R-64 | 나라장터·지방정부 공공문서 API 실제 조회([2026-12-17](../../data/raw/2026-12-17/)) | 조달청·한국지역정보개발원 | 분석 | 수집, 시연 사례 | 2026년 체성분 관련 발주계획 31건, 사전규격 22건, 입찰공고 46건(차수 포함 51건). 국립암센터와 계룡시의 단계가 공식 번호로 이어짐. 조회 기간 제한 확인 |
| R-65 | 나라장터 계약 결과와 건강 측정 장비 공고([2026-12-18](../../data/raw/2026-12-18/)) | 조달청 | 분석 | 과거 사례 | 체성분 공고 46건 중 24건에서 계약 확인. 자동전자혈압계·신장체중계·종합체력진단장비로 100건을 더 찾음(겹침 9건). 악력계 등 다른 품목은 조회하지 않음 |
| R-66 | [구매 전 소식 확인](perplexity/purchase-lead-news.md) | 직접 실행, 2026-12-18 | 분석 | 과거 사례, 12개월 기준 | 계약한 기관 10곳 중 7곳에서 공고 전 소식 확인. 무작위 표본이 아님 |
| R-67 | 인바디 제품 품목·키워드로 조회한 2026년 자료([2026-12-18](../../data/raw/2026-12-18/), [보고서](../report/2026-12-18-public-data.md)) | 조달청·한국지역정보개발원 | 분석 | 과거 사례 | 입찰공고 197건 중 체성분 46, 다른 건강 측정 장비 85, 제외 66. 발주계획 키워드 조회 71회는 호출 한도로 실패. 분류는 AI가 규칙으로 했고 사람이 확인하지 않음 |
| R-68 | [체성분 장비 구매·협약 사례 65건](perplexity/agreement-cases.md) | 언론, 지자체, 구의회 회의록, 문체부 보도자료 등 | 원문 | 과거 사례, 판단 근거 | 구매 확인 14, 구매 계획 9, 설치만 확인 20, 기증 8, 협약 11, 연구 3. 협약보다 예산 심사와 주민참여예산이 구매를 먼저 알려 줌. 무작위 표본이 아니며 사지 않은 기관은 없음 |
| R-69 | [구매 건 연결 결과](public-data-api/purchase-events.md) | R-68 자료, 나라장터 API, 구의회 회의록 | 원문 | 과거 사례, 예산과 구매 연결 | 예산 심사부터 구매까지 원문으로 확인된 곳은 없음(5곳은 후보, 2026-12-19 다시 확인). 나라장터 발주계획·사전규격은 계약 3~35일 전(14건). 시험판 |
| R-70 | [인바디 홈페이지 분야별·질환별 활용 자료](inbody-site/usage-evidence.md) | 인바디 | 원문(2026-12-18 확인) | 활용 근거 | 분야별 도입 사례 17건, 질환별 활용 9건. 제조사 자료이며 도입 기관은 대부분 익명이고 발표일·구매 수량·금액이 공개되지 않음 |
| R-71 | [지방의정포털 Open API 명세](https://clik.nanet.go.kr/potal/guide/resourceCenter.do), [이용 안내](https://clik.nanet.go.kr/potal/guide/openApi.do) | 국회도서관 | 원문(2026-12-19 확인) | 수집 출처 후보 | 광역 17개와 기초 175개 의회의 회의록을 본문 키워드로 검색. 회의일, 회의록 본문, 원본 파일 주소 제공. 인증키당 하루 1,000회, 한 번에 100건. 실제 호출과 이용약관은 확인하지 않음 |
| R-72 | 지방재정365 세부사업별 세출현황 API([활용 사례](https://github.com/seansble/jeonbuk-budget-dashboard)) | 행정안전부 | 검색(2026-12-19) | 수집 출처 후보 | 세부사업명, 예산현액, 집행일자를 매일 제공한다고 함. 공식 명세를 찾지 못해 근거로 쓰지 않음 |
| R-73 | [EC2 프리티어 안내](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-free-tier-usage.html) | AWS | 검색 결과 | ADR-0028 | 2025-07-15 이후 만든 계정은 6개월 또는 크레딧(가입 100달러, 추가 최대 100달러)을 다 쓸 때까지. 대상에 `t3.small`, `c7i-flex.large`, `m7i-flex.large` 포함. 그 전에 만든 계정은 `t2.micro`, `t3.micro`만 12개월. 2026-12-19 검색, 원문은 아직 열어 보지 않음 |
| R-74 | [서울 리전 EC2 요금](https://www.devzero.io/instances/aws/regions/ap-northeast-2) | DevZero | 검색 결과 | ADR-0028 | `m7i-flex.large`(2 vCPU, 8GB) 시간당 약 0.118달러. AWS 공식 요금표가 아니고 2026-12-19에 검색 결과로만 봄 |

## 수집 데이터 정의

- [`data-sources.json`](public-data-api/data-sources.json): 현재 기준(국내, 요구사항 v0.7). 출처, 필드, 검색어, 미확인 항목
- R-01과 R-21 ~ R-41은 중국·미국 시장 조사의 출처다. 대상 시장을 국내로 바꾼 뒤(ADR-0016) 정리 파일은 지웠고, Git `3c2afe1`의 `docs/research/`에 남아 있다.
