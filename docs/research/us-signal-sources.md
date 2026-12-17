# 시그널별 미국 데이터 출처 조사

확인일: 2026-12-17. 모두 키 없이 호출했다. 기준은 "특정 기관을 짚을 수 있는가", "날짜가 있는가", "다시 실행해 새 자료를 찾을 수 있는가"다. 공공조달(SAM.gov, USAspending)은 [PoC 결과](us-federal-poc.md)에 있다.

## 쓸 수 있는 출처

| 출처 | 시그널 | 기관 식별 | 확인 결과 |
|---|---|---|---|
| [ClinicalTrials.gov API](https://clinicaltrials.gov/data-api/api) | 병원·대학의 체성분 측정 연구 시작 | 기관명, 주, 시작 예정일 | 2026년 6월 이후 미국에서 등록된 연구: `bioelectrical impedance` 25건, `body composition` + GLP-1 계열 16건. 검색 건수이며 실제 측정 방법은 아래 표본에서 확인 |
| [NPPES 주간 파일](https://download.cms.gov/nppes/NPI_Files.html) | 비만·체중관리 기관의 신규 등록 | 기관명, 도시, 주 | 12월 7~13일 파일의 신규 기관 2,579곳 중 이름이나 분류가 비만·대사 관련인 곳 3곳 |
| [Federal Register API](https://www.federalregister.gov/developers/documentation/api/v1) | 연방 규칙·정책 | 적용 대상만 | 2026년 6월 이후 `body composition` 2건, `weight management` 3건. 대부분 직접 관련이 없음 |
| [CMS 보도자료 RSS](https://www.cms.gov/newsroom/rss-feeds) | 보험 정책 | 적용 대상만 | 최근 10건만 제공 |
| 군·VA 공식 RSS | 군 프로그램·시설 | 기사에 나온 기지 | 공군·해군은 약 3개월 치 100건까지 받음. 이번 검색어로는 관련 기사를 찾지 못함 |

## 보강용 출처

| 출처 | 쓰임 | 한계 |
|---|---|---|
| [Medicare 의료진별 청구](https://data.cms.gov/provider-summary-by-type-of-service/medicare-physician-other-practitioners/medicare-physician-other-practitioners-by-provider-and-service) | 체성분 측정 코드 `0358T`를 청구한 곳. 2024년 52명(전년 43명), 전국 합계 212명 6,673회 | 연 1회 공개되는 과거 자료. 기기 종류는 알 수 없음. 개인 이름이 있어 지역·전문과만 사용 |
| [CMS 병원 목록](https://data.cms.gov/provider-data/dataset/xubh-q36u) | 병원 이름, 위치, 소유 형태 | 시그널 아님 |
| [Medicare 당뇨예방 프로그램 기관](https://data.cms.gov/) | 체중관리 프로그램 운영 기관 1,037곳 | 시그널 아님 |
| [openFDA 510(k)](https://open.fda.gov/apis/device/510k/) | 경쟁 체성분분석기 허가(제품 코드 MNW) | 최근 건이 2024년. 신호가 드묾 |

## 확인한 병원 사례

- [UC Davis Health 비만 클리닉 개소](https://health.ucdavis.edu/cht/news/headlines/uc-davis-health-opens-obesity-clinic-/2026/03)(2026-03-10): 원문 확인. 영양 상담, 물리치료 등을 제공. 체성분 측정 언급은 찾지 못함.
- [Orlando Health 체중감량·비만수술 센터 착공](https://www.orlandohealth.com/content-hub/orlando-health-breaks-ground-on-new-weight-loss-and-bariatric-surgery-institute)(2026년 2월, 2027년 봄 개소 예정): 검색 요약만 확인. 사이트가 자동 접근을 제한함(429).

## 병원 연구 표본

2026년 6월 이후 등록된 미국의 모집 전 연구 중 `bioelectrical impedance`, `body composition`, `InBody`로 찾은 25건의 원문을 확인했다.

| 원문의 측정 방법 | 건수 |
|---|---|
| BIA, 장비 이름 없음 | 6 |
| BIA, InBody 명시 | 2 |
| BIA, seca 명시 | 2 |
| DXA만 언급 | 8 |
| 방법이 불분명 | 7 |

`추가 확인` 후보는 장비 이름이 없는 6건이다.

| 연구 | 기관 | 시작 예정 | 규모 |
|---|---|---|---|
| [NCT07923630](https://clinicaltrials.gov/study/NCT07923630) | 텍사스대 샌안토니오 보건과학센터(참여 기관 5곳, South Texas Veterans Health Care System 포함) | 2027-01 | 1,200명 |
| [NCT07785947](https://clinicaltrials.gov/study/NCT07785947) | 메릴랜드대 볼티모어 | 2026-11-01(예정일 지남) | 344명 |
| [NCT07987824](https://clinicaltrials.gov/study/NCT07987824) | 위스콘신대 매디슨(DXA도 사용) | 2027-02 | 100명 |
| [NCT07980596](https://clinicaltrials.gov/study/NCT07980596) | 샘휴스턴 주립대(DXA도 사용) | 2027-03-01 | 44명 |
| [NCT07838090](https://clinicaltrials.gov/study/NCT07838090) | 사우스캐롤라이나 의과대학 | 2027-01-15 | 30명 |
| [NCT07819981](https://clinicaltrials.gov/study/NCT07819981) | 시티오브호프 암센터 | 2027-02-24 | 20명 |

### 연구가 실제 구매로 이어졌는가

국립보건원 계약 [75N95023P00409](https://www.usaspending.gov/award/CONT_AWD_75N95023P00409_7529_-NONE-_-NONE-)(2023-08-14, 16,152.50달러)는 InBody 770을 사는 이유를 "TO HARMONIZE CLINICAL BODY COMPOSITION PARAMETERS TO ENSURE SAFETY IN THE SEMAGLUTIDE PROTOCOL"이라고 적었다. 계약 기관은 국립약물남용연구소(NIDA)다.

NIDA의 세마글루타이드 연구 [NCT06015893](https://clinicaltrials.gov/study/NCT06015893)은 8월 29일 공개되고 10월 17일 시작했다. 같은 연구로 보이지만 계약에 연구 번호가 없어 확정할 수 없고, 등록 내용에도 체성분 측정은 나오지 않는다. 같은 연구라면 **구매가 공개보다 15일 빨랐다.** 연구 등록을 구매 전 신호라고 단정할 수 없다.

## 접근할 수 있는 병원 뉴스룸

의료기관 40곳의 RSS 주소를 시험해 11곳에서 글을 받았다. 11곳 모두 robots.txt가 해당 주소를 막지 않는다. Intermountain과 Keck은 5초, Penn State는 10초 간격을 요구한다. 나머지 29곳은 시험한 주소에서 받지 못한 것이며, RSS가 없다는 뜻은 아니다.

| 기관 | 주소 | 받은 글 |
|---|---|---|
| UC Davis Health | [RSS](https://health.ucdavis.edu/news/rss) | 30건 |
| UAB | [RSS](https://www.uab.edu/news/health?format=feed&type=rss) | 30건 |
| Vanderbilt | [RSS](https://news.vumc.org/feed/) | 20건 |
| Intermountain | [RSS](https://news.intermountainhealth.org/feed/) | 25건 |
| Sanford Health | [RSS](https://news.sanfordhealth.org/feed/) | 5건 |
| University of Nebraska Medical Center | [RSS](https://www.unmc.edu/newsroom/feed/) | 10건 |
| Rush | [RSS](https://www.rush.edu/rss.xml) | 10건 |
| OHSU | [RSS](https://news.ohsu.edu/rss.xml) | 20건 |
| Keck | [RSS](https://news.keckmedicine.org/feed/) | 25건 |
| Cedars-Sinai | [RSS](https://www.cedars-sinai.org/newsroom/feed/) | 25건 |
| Penn State Health | [RSS](https://pennstatehealthnews.org/feed/) | 25건 |

현재 받은 글에는 비만·체중관리 클리닉 개소 소식이 없다. 가장 가까운 것은 [Intermountain Health 스포츠 퍼포먼스 센터 착공](https://news.intermountainhealth.org/from-game-day-excellence-to-everyday-health-gains-intermountain-health-and-smith-entertainment-group-break-ground-on-innovative-sports-performance-center/)(2026-12-03, 2028년 개소 예정)이다. 스포츠의학·재활을 제공하지만 체성분 측정은 언급하지 않아 `참고`다.

## 크롤링으로 추가한 출처

사이트맵(사이트가 공개한 전체 주소 목록)을 받아 주소의 단어로 후보를 고르고 본문을 읽는 방식이다. 병원·클리닉·군·VA 등 61곳을 시험했다.

### 병원 30곳

사이트맵 사용 22곳. 일부 사이트는 사이트맵을 14개까지만 읽어 실제 주소는 더 많을 수 있다.

| 기관 | 사이트 | 소식·블로그 주소 수 |
|---|---|---|
| UCLA Health | [www.uclahealth.org](https://www.uclahealth.org/) | 10,410 |
| UC San Diego | [today.ucsd.edu](https://today.ucsd.edu/) | 1,500 |
| Duke Health | [corporate.dukehealth.org](https://corporate.dukehealth.org/) | 7,283 |
| Mass General Brigham | [www.massgeneralbrigham.org](https://www.massgeneralbrigham.org/) | 1,455 |
| Houston Methodist | [www.houstonmethodist.org](https://www.houstonmethodist.org/) | 26,008 |
| Ohio State Wexner | [wexnermedical.osu.edu](https://wexnermedical.osu.edu/) | 1,398 |
| Utah Health | [healthcare.utah.edu](https://healthcare.utah.edu/) | 6,999 |
| Geisinger | [www.geisinger.org](https://www.geisinger.org/) | 1,315 |
| Emory | [news.emory.edu](https://news.emory.edu/) | 12,693 |
| Atrium/Wake Forest | [newsroom.wakehealth.edu](https://newsroom.wakehealth.edu/) | 3,733 |
| Baptist Health SF | [baptisthealth.net](https://baptisthealth.net/) | 7,583 |
| UChicago Medicine | [www.uchicagomedicine.org](https://www.uchicagomedicine.org/) | 3,476 |
| Corewell | [corewellhealth.org](https://corewellhealth.org/) | 51 |
| Henry Ford | [www.henryford.com](https://www.henryford.com/) | 4,878 |
| Hackensack Meridian | [www.hackensackmeridianhealth.org](https://www.hackensackmeridianhealth.org/) | 3,268 |
| Ochsner | [news.ochsner.org](https://news.ochsner.org/) | 264 |
| Banner | [www.bannerhealth.com](https://www.bannerhealth.com/) | 4,772 |
| HonorHealth | [www.honorhealth.com](https://www.honorhealth.com/) | 97 |
| OrthoCarolina | [www.orthocarolina.com](https://www.orthocarolina.com/) | 1,037 |
| UC Davis Health | [health.ucdavis.edu](https://health.ucdavis.edu/) | 6,639 |
| Intermountain | [news.intermountainhealth.org](https://news.intermountainhealth.org/) | 214 |
| Sanford | [news.sanfordhealth.org](https://news.sanfordhealth.org/) | 2,163 |

RSS만 사용 8곳: Cedars-Sinai, Keck, Nebraska Medicine, OHSU, Penn State Health, Rush, UAB, Vanderbilt

### 그 밖의 출처

| 출처 | 확인 결과 |
|---|---|
| [DVIDS](https://www.dvidshub.net/) | 일부 사이트맵만 읽어도 기사 주소 약 40만 개. robots.txt가 `/search/`, `/tags/`, `/download/`를 금지하므로 사이트맵과 기사 본문만 사용 |
| [Medi-Weightloss](https://mediweightloss.com/) | 2025년 9 ~ 11월 신규 지점 보도자료 확인. 지점명과 도시가 나오지만 체성분 측정 언급은 없음 |
| [VA 의료기관 사이트](https://www.va.gov/) | 병원별 소식 주소를 받음. 비만수술·체중감량 시술 소식 일부 |
| [LA 카운티 입찰 CSV](https://camisvr.co.la.ca.us/LACoBids/Download/Rpt_Listing/OpenBidList.csv), [뉴욕시 공고 API](https://data.cityofnewyork.us/resource/dg92-zbpx.json), [쿡 카운티 2026년 구매 계획](https://datacatalog.cookcountyil.gov/resource/cbhc-xvrm.json) | 받을 수 있으나 체성분 관련 건은 0건 |

### 새로 찾은 시그널

| 발표일 | 시그널 | 원문에서 확인한 내용 | 남은 확인 |
|---|---|---|---|
| 2026-11-16 | [해군 HPO 프로그램 확대](https://www.dvidshub.net/news/579441/navy-to-expand-human-performance-optimization-program-across-installations) | 2027년 초 시작, 12개월 동안 10개 기지 계획. 시범 운영에서 골격근량 증가와 체지방 감소를 측정 | 사용 장비, 구매 계획. 기존 기사(R-25)는 기지 9곳을 적어 수가 다름 |
| 2026-03-23 | [포트폴크 군 웰니스센터 개소](https://www.dvidshub.net/news/561140/building-a-culture-of-health-bjach-opens-armed-forces-wellness-center-at-fort-polk) | 서비스에 체성분 분석 포함 | 사용 장비. 이미 개소해 장비를 갖췄을 가능성 |
| 2026-06-30 | [포트레번워스 군 웰니스센터 이전 개소](https://www.dvidshub.net/news/569078/fort-leavenworth-armed-forces-wellness-center-reopens-in-new-munson-location) | 체성분 분석에 **Bod Pod** 사용 | 경쟁 방식 사용 중 |
| 2026-04-28 | [데이비스-몬산 공군기지 HPO 시설 착공](https://www.dvidshub.net/news/563811/new-human-performance-optimization-facility-to-enhance-readiness-at-dmafb) | 약 8,000제곱피트 신축 | 완공 시기, 체성분 측정 여부 |
| 2026-09-01 | [해컨색 메리디언 프리홀드 건강·웰니스센터 개소](https://www.hackensackmeridianhealth.org/en/news/2026/09/01/new-hackensack-meridian-health-wellness-center-at-freehold) | 이 병원 그룹의 일곱 번째 센터 | 체성분 측정 언급 없음 |

### 접근하지 않는 곳

- 403·429: UCSF, Michigan Medicine, Johns Hopkins(사이트맵), Northwell, Yale New Haven, Mount Sinai, RWJBarnabas, St Luke's, Novant, Sutter, MetroHealth, MedStar, LifeBridge, Wray, Army.mil, 캘리포니아 조달, Harris Health
- robots.txt 금지: Providence, 텍사스·오하이오 조달 사이트
- 봇 확인 화면: NYC Health + Hospitals 자체 사이트(뉴욕시 공고 API로 대신함)

## 쓰기 어려운 출처

| 출처 | 결과 |
|---|---|
| GlobeNewswire RSS, Mayo Clinic·Cleveland Clinic 뉴스룸 | 403으로 차단 |
| GDELT 뉴스 검색 | 12초 간격으로 호출해도 429. 성공한 1건은 결과 0건 |
| PR Newswire RSS | 받을 수 있으나 최근 20건뿐이고 관련 글 0건 |
| SEC 공시 전문 검색 | 동작하지만 제약사·펀드 공시가 대부분 |
| NIH RePORTER, Grants.gov | 동작하지만 기초 연구가 많고 검색 정확도가 낮음 |
| 주·지방 공립병원 조달 | 전국을 한 번에 조회할 무료 출처를 찾지 못함. 일부 지역은 위 목록으로 수집 |

## 결론

- 공공의료·군의 구매 시그널은 자동 수집이 가능하다.
- 병원의 기관별 시그널은 임상연구 등록이 가장 구체적이다. 다만 구매보다 늦을 수 있다. 원문에 InBody가 적힌 기관은 이미 장비가 있을 가능성이 크므로, 장비가 정해지지 않은 모집 전 연구를 우선 본다(해석).
- 병원 프로그램 출시와 센터 건립은 시그널로서 가치가 크지만 한 번에 모을 무료 출처를 찾지 못했다. 병원 30곳을 개별 등록해 수집한다.
