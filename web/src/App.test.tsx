import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import type { Evidence, PastCase, SignalDetail } from './api'
import { Original } from './ui'

const scope = { mode: '재생', as_of: '2026-11-10' }
const query = '?' + new URLSearchParams(scope)
const signal = {
  event_id: 4, result: '우선 대응', category: '구매 진행', direction: '증가', kind: '구매',
  title: '시험용 구매 시그널', org_name: '시험 기관', region: null, stage: '사전규격',
  published_at: '2026-11-09', deadline: { label: '의견 마감', at: '2026-11-14', time_known: false, urgent: true },
  budget: null, budget_bundle: false, summary: '시험 설명', source_name: '공고', source_url: 'https://example.org',
}
const second = { ...signal, event_id: 2, title: '시험용 사업 시그널', kind: '사업', result: '추가 확인', deadline: null }
const candidate = { kind: '발주계획', link_status: '후보', link_basis: '시험 연결', number: null, occurred_at: null, time_known: false, url: null }
const detail = {
  ...signal, reason: '시험 해석', next_actions: [], organizations: { buyer: null, demand: null, facility: null },
  stages: [candidate, {
    ...candidate, kind: '사전규격', link_status: '확정', number: 'TEST-1',
    link_basis: '공식 번호 R26BK01783104 (공개 2026-10-21T10:59:20+09:00)',
  }],
  evidence: [], products: [], purchase_history: [],
}
const source = { title: '시험 공고', org: signal.org_name, published_at: signal.published_at, number: 'TEST-1', url: signal.source_url }
const positive = { no: 1, sign: '＋', item: '품목', content: '확인된 품목', quote: '공고의 품목 문장', location: null, impact: null, source, fields: [] }
const unknown = { ...positive, no: 2, sign: '？', item: '자격', content: '참가 조건 확인 필요', quote: null, source: null }
const negative = { ...positive, no: 3, sign: '－', item: '납기', content: '확인된 납기 조건', quote: '공고의 납기 문장' }
const run = {
  id: 1, source: '시험 출처', from_saved: true, status: '성공',
  new_count: 2, changed_count: 3, duplicate_count: 4, failed_count: 0,
  error: null, started_at: '2026-11-09T15:00:00Z', finished_at: '2026-11-10T00:01:00+09:00',
}

let root: Root
let host: HTMLElement
let fetchMock: ReturnType<typeof vi.fn<(url: string, options?: RequestInit) => Promise<Response>>>
let lists: number

const list = (items = [signal, second]) => ({ ...scope, counts: { '우선 대응': 7, '추가 확인': 8, 참고: 0 }, items })
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })
const body = () => host.textContent ?? ''
const buttons = () => [...host.querySelectorAll('button')]
const click = (label: string) => act(async () => buttons().find(button => button.textContent?.includes(label))!.click())
const open = (path = '/') => act(async () => {
  root.render(<MemoryRouter initialEntries={[path + query]}><App /></MemoryRouter>)
})
const openEvidence = (path = '', evidence: Evidence[] = [positive, unknown, negative], changes: Partial<SignalDetail> = {}) => {
  const normalFetch = fetchMock.getMockImplementation()!
  fetchMock.mockImplementation((url, options) => url.startsWith('/api/signals/4?')
    ? Promise.resolve(json({ ...detail, evidence, ...changes }))
    : normalFetch(url, options))
  return open('/signals/4' + path)
}

beforeEach(() => {
  Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })
  host = document.createElement('div')
  document.body.append(host)
  root = createRoot(host)
  lists = 0
  fetchMock = vi.fn(async (url: string, options?: RequestInit) => {
    if (url === '/api/judgment-dates') return json({ items: [scope] })
    if (options?.method === 'POST') return json({ run_ids: [1] }, 202)
    if (url.startsWith('/api/collection-runs')) return json({ items: [run] })
    if (url.startsWith('/api/signals/4?')) return json(detail)
    lists += 1
    return json(list())
  })
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(async () => {
  await act(async () => root.unmount())
  host.remove()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('시그널', () => {
  it('서버 순서와 건수를 유지하고 판정 필터와 마감 임박을 표시한다', async () => {
    await open()
    const rows = () => [...host.querySelectorAll('tbody tr')].map(row => row.textContent)
    expect(rows()[0]).toContain(signal.title)
    expect(rows()[1]).toContain(second.title)
    expect(rows()[0]).toContain('마감 임박')
    expect(rows()[0]).toContain('D-4')
    expect(rows()[0]).toContain('시각 미확인')
    expect(host.querySelector('.focus')?.textContent).toContain(signal.org_name)
    expect(host.querySelectorAll('[aria-label="해당 없음"]')).toHaveLength(2)
    await click('추가 확인8건')
    expect(rows()).toHaveLength(1)
    expect(rows()[0]).toContain(second.title)
    expect(host.querySelector('.kpi.review')?.getAttribute('aria-pressed')).toBe('true')
    expect(host.querySelector('.kpi.priority strong')?.textContent).toBe('7건')
  })

  it('설명, 해석, 근거 순서와 단계 후보 및 빈 목록을 표시한다', async () => {
    await open('/signals/4')
    const headings = [...host.querySelectorAll('h2')].map(h => h.textContent ?? '')
    expect(headings.slice(0, 5)).toEqual(['사업 개요', '영업 해석', '다음 조치', '구매 진행 단계', '판단 근거: 원문에서 확인한 사실 0개'])
    expect(host.querySelector('.steps .maybe')?.textContent).toContain('같은 구매일 수 있음')
    expect(host.querySelector('.steps .now')?.textContent).toContain('확인된 최신 단계')
    expect(host.querySelector('.steps .now')?.textContent).toContain('TEST-1')
    expect(host.querySelector('.steps .now p')?.textContent).toBe('공식 번호 R26BK01783104 (공개 2026-10-21 10:59)')
    expect([...host.querySelectorAll('.steps .none strong')].map(item => item.textContent)).toEqual(['입찰공고', '계약'])
    expect(body()).toContain('근거 없음')
    expect(body()).toContain('수집한 자료에서 찾은 구매 이력이 없습니다')
    expect(host.querySelector('.past-cases')).toBeNull()
    expect(headings).not.toContain('비슷한 사례')
  })

  it.each([
    [null, '과거 사례를 아직 검색하지 않았습니다.'],
    [[], '수요가 없다는 뜻은 아닙니다.'],
  ] as const)('검색 안 함과 검색 결과 없음은 구분한다 (%#)', async (cases, message) => {
    await openEvidence('', [], { kind: '정책', result: '추가 확인', similar_cases: cases ? [...cases] : null })
    expect(host.querySelector('.past-cases')?.textContent).toContain(message)
  })

  it('체성분 장비 사례를 먼저 두고 나머지와 묶음 구매를 접는다', async () => {
    const base: PastCase = {
      case_id: 'P-006', org: '시험 학교', title: '학교 원문 제목', stage: '구매·계약',
      date: '2024-09-03', amount: null, amount_label: null, quote: '학교에서 구입을 완료했다.',
      url: 'https://example.org/school', summary: { 목적: '학생 비만관리', 설명: '학교에서 체성분을 잰다.' },
      equipment: { label: '산 장비', value: '체성분분석기' },
      has_composition_equipment: true, reference: false, purchase_group: null,
    }
    const bundle: PastCase = {
      ...base, case_id: 'S-001', org: null, summary: { '정책·사업': '어르신 건강관리사업' },
      equipment: { label: '산 장비', value: '혈압계, 체중계' }, has_composition_equipment: false, reference: true,
      purchase_group: { count: 1, from: base.date, through: base.date, purchases: [base] },
    }
    await openEvidence('', [], { kind: '정책', result: '추가 확인', similar_cases: [
      bundle, base, { ...base, case_id: 'P-035', org: '전국 초·중학교' },
      { ...base, case_id: 'P-043', org: '군 의무부대', stage: '설치·도입', equipment: { label: '도입한 장비', value: '체성분분석기' } },
    ] })
    const section = host.querySelector('.past-cases')!
    expect(section.querySelector('h2')?.textContent).toBe('검색된 과거 사례 4건')
    expect(section.nextElementSibling?.querySelector('h2')?.textContent).toContain('판단 근거')
    expect([...section.querySelectorAll(':scope > ul h3')].map(item => item.textContent))
      .toEqual(['시험 학교', '전국 초·중학교', '군 의무부대'])
    expect(section.querySelector('.past-case-summary small')?.textContent).toBe('원문을 줄여 쓴 내용')
    expect(section.querySelector('.past-case-original small')?.textContent).toBe('원문')
    expect(section.textContent).toContain('도입 확인')
    expect(section.textContent).not.toContain('같은 점')
    const more = section.querySelector<HTMLDetailsElement>(':scope > details')!
    expect(more.open).toBe(false)
    await act(async () => more.querySelector('summary')!.click())
    expect(more.open).toBe(true)
    expect(more.querySelector('li h3')?.textContent).toBe('어르신 건강관리사업')
    expect(more.querySelector('.badge.reference')?.textContent).toBe('참고 사례')
    const purchases = more.querySelector('details')!
    expect(purchases.open).toBe(false)
    expect(purchases.querySelector('summary')?.textContent).toBe('개별 구매 1건 보기')
  })

  it('참고 소식에는 검색 카드가 표시되지 않는다', async () => {
    await openEvidence('', [], { kind: '사업', result: '참고', similar_cases: [] })
    expect(host.querySelector('.past-cases')).toBeNull()
  })

  it('근거 표는 부호별로 묶고 확인 필요 행에는 링크를 붙이지 않는다', async () => {
    await openEvidence()
    const links = [...host.querySelectorAll<HTMLAnchorElement>('.reasons a')]
    const rows = [...host.querySelectorAll('.reasons tbody tr')]
    expect(rows.map(row => row.querySelector('td')?.textContent)).toEqual(['＋ 긍정 요인', '－ 제약 요인', '？ 확인 필요'])
    expect(rows[2].textContent).toContain(unknown.item)
    expect(rows[2].textContent).toContain('원문에서 확인되지 않음')
    expect(rows[2].querySelector('a')).toBeNull()
    expect(body()).toContain('원문에서 확인한 사실 2개')
    expect(links.map(link => new URL(link.href).pathname)).toEqual(['/signals/4/evidence/1', '/signals/4/evidence/3'])
  })

  it('상단에서는 같은 기관을 합치고 원문 근거는 별도로 유지한다', async () => {
    await openEvidence('', [
      { ...positive, item: '품목', content: '체지방측정기' },
      { ...positive, no: 4, item: '수요기관', content: '국립암센터' },
      { ...positive, no: 5, item: '발주기관', content: '국립암센터' },
      { ...unknown, no: 8, item: '수량', content: '확인 필요' },
    ], { organizations: { buyer: '국립암센터', demand: '국립암센터', facility: null } })
    const labels = [...host.querySelectorAll('.hero dt')].map(item => item.textContent)
    expect(labels).toContain('발주·수요기관')
    expect(labels).not.toContain('발주기관')
    expect(labels).not.toContain('수요기관')
    const evidence = [...host.querySelectorAll('.reasons [data-label="항목"]')].map(item => item.textContent)
    expect(evidence).toEqual(['품목', '수요기관', '발주기관', '수량'])
  })

  it('국립암센터 예산 근거에서 원문 값과 표의 원화 표기를 각각 표시한다', async () => {
    await openEvidence('/evidence/3', [{
      ...positive, no: 3, item: '예산', content: '배정예산은 2,396만 원',
      quote: 'asignBdgtAmt: 23960000', location: '나라장터 응답 · 배정예산',
      fields: [{ label: '예산', value: 23960000, highlighted: true }],
    }])
    expect(host.querySelector('.found')?.textContent).toBe('23,960,000원')
    expect(host.querySelector('blockquote')).toBeNull()
    expect(host.querySelector('details')?.open).toBe(false)
    expect(host.querySelector('details summary')?.textContent).toBe('원본 데이터 보기')
    expect(host.querySelector('details code')?.textContent).toBe('asignBdgtAmt: 23960000')
    expect(host.querySelector('.field-table td')?.textContent).toBe('23,960,000원')
  })

  it.each([
    [[positive, unknown], 2],
    [[positive, negative, unknown], 3],
  ])('영업 해석은 이유만 표시하고 근거 표에는 받은 항목을 표시한다 (%#)', async (evidence, count) => {
    await openEvidence('', evidence)
    expect(host.querySelector('.reading p')?.textContent).toBe(detail.reason)
    expect(host.querySelectorAll('.reasons tbody tr')).toHaveLength(count)
  })

  it('해석할 근거가 모두 비면 이유만 표시한다', async () => {
    await open('/signals/4')
    expect(host.querySelector('.reading p')?.textContent).toBe(detail.reason)
    expect(host.querySelector('.reasons')).toBeNull()
  })

  it.each([[1, 1, '다음 근거', 3], [3, 2, '이전 근거', 1]])(
    '근거 %i의 상세 순번과 이동 링크는 확인 필요 근거를 건너뛴다',
    async (no, position, label, destination) => {
      await openEvidence('/evidence/' + no)
      const nav = host.querySelector('.evidence-nav')
      expect(body()).toContain('근거 ' + position + '/2')
      const links = [...nav!.querySelectorAll<HTMLAnchorElement>('a')]
      expect(links.map(link => link.textContent)).toEqual([label, '근거 목록으로'])
      expect(new URL(links[0].href).pathname).toBe('/signals/4/evidence/' + destination)
    },
  )

  it('확인 필요 근거에 직접 접근하면 원문 영역 없이 이유를 안내한다', async () => {
    await openEvidence('/evidence/2')
    expect(body()).toContain('원문에서 확인되지 않은 항목')
    expect(host.querySelector('.transcript')).toBeNull()
  })

  it.each([
    [{ label: '입찰 마감', at: '2026-11-09T15:00:00Z', time_known: true, urgent: false }, 'D-DAY'],
    [{ label: '의견 마감', at: '2026-11-09', time_known: true, urgent: false }, '마감 지남'],
    [{ label: '발주 예정', at: '2026-10-01', time_known: false, urgent: false }, '예정 월 지남'],
    [{ label: '발주 예정', at: '2026-11-01', time_known: false, urgent: false }, '2026-11'],
  ])('기준일에 따라 마감과 발주 예정 월을 표시한다 (%#)', async (deadline, status) => {
    await openEvidence('', [positive], { deadline })
    const text = host.querySelector('.hero .deadline')?.textContent
    expect(text).toContain(status)
    if (deadline.label === '발주 예정') expect(text).not.toMatch(/D-|\d{4}-\d{2}-\d{2}|시각 미확인/)
    if (deadline.at === '2026-11-01') expect(text).not.toContain('예정 월 지남')
  })

  it('구매 참고의 사실 목록에는 부호가 없고 원문이 없는 항목을 표시한다', async () => {
    await openEvidence('', [positive, negative, unknown], { result: '참고' })
    expect(body()).toContain('공고에서 확인한 사실 2개')
    expect(body()).toContain('체성분 장비 구매 근거가 확인되지 않은 공고입니다.')
    expect(body()).toContain('체성분 장비 구매가 확인되지 않아 제품을 추천하지 않습니다.')
    expect(host.querySelector('.reasons')?.textContent).not.toMatch(/[＋－]/)
    expect(host.querySelector('.reasons')?.textContent).toContain('원문에서 확인되지 않음')
  })

  it('소식 상단에는 확인된 항목만 표시하고 근거가 관련 소식보다 앞선다', async () => {
    await openEvidence('', [
      { ...positive, item: '대상', content: '시범사업 참여자' },
      { ...positive, no: 4, item: '일정', content: '연중 진행' },
      { ...unknown, item: '설치장소·사용부서' },
    ], { kind: '정책', result: '참고', stages: [{ ...candidate, title: '공개 소식' }] })
    expect([...host.querySelectorAll('.hero dt')].map(item => item.textContent)).toEqual(['발표 기관', '대상', '일정', '발표일', '출처'])
    const headings = [...host.querySelectorAll('h2')].map(h => h.textContent)
    expect(headings.slice(3, 5)).toEqual(['원문에서 확인한 사실 2개', '관련 소식'])
    expect(host.querySelector('.related-news li strong')?.textContent).toBe('공개 소식')
    expect(host.querySelector('.related-news li .badge')?.textContent).toBe('같은 건일 수 있는 자료')
    expect(host.querySelector('.related-news .maybe')).toBeNull()
    expect(body()).toContain('원문에서 확인한 사실 2개')
    expect(body()).not.toContain('체성분 장비 구매 근거가 확인되지 않은 공고입니다.')
  })

  it('제품 비교에서 같은 사양의 지원과 확인 필요 및 비교 정보 없음이 구분된다', async () => {
    const product = { id: 6, name: '모델 A', category: '체성분분석기', image_url: null, url: null,
      matched: ['규격서에 적힌 기준 모델', '주파수 5·50 kHz 지원', '체수분 측정'], unknown: [] }
    await openEvidence('', [positive], { products: [
      product, { ...product, id: 5, name: '모델 B', matched: [], unknown: ['주파수 5·50 kHz'] },
    ] })
    const rows = [...host.querySelectorAll('.compare tbody tr')]
    expect(rows[0].textContent).toContain('✓ 기준 모델다른 모델')
    expect(rows[1].textContent).toContain('주파수 5·50 kHz✓ 지원확인 필요')
    expect(rows[2].querySelector('[aria-label="비교 정보 없음"]')).not.toBeNull()
  })

  it('묶음 예산을 표시하고 긴 품목 목록을 줄인다', async () => {
    const content = '로봇, 드론, 체성분분석기, 노트북, 모니터'
    const evidence = [{ ...positive, content, location: '나라장터 응답 · 품목' }]
    await openEvidence('', evidence, { budget: 149500000, budget_bundle: true })
    expect(host.querySelector('.hero .facts')?.textContent).toContain('149,500,000원묶음 전체')
    expect(host.querySelector('.reasons')?.textContent).toContain('체성분분석기 외 4종')
  })

  it('품목 근거 화면에 요약 전 내용을 표시한다', async () => {
    const content = '로봇, 드론, 체성분분석기, 노트북, 모니터'
    await openEvidence('/evidence/1', [{ ...positive, content, location: '나라장터 응답 · 품목' }])
    expect(host.querySelector('.found')?.textContent).toBe(content)
  })

  it('우선 대응 상세 요청이 실패해도 목록 값과 상세 링크는 남는다', async () => {
    const normalFetch = fetchMock.getMockImplementation()!
    fetchMock.mockImplementation((url, options) => url.startsWith('/api/signals/4?')
      ? Promise.resolve(json({ detail: '시험용 오류' }, 500))
      : normalFetch(url, options))
    await open()
    const focus = host.querySelector('.focus')
    expect(focus?.textContent).toContain(signal.title)
    expect(focus?.textContent).toContain('근거와 다음 조치 보기')
    expect(focus?.textContent).toContain('D-4')
  })

  it('첫 우선 대응 상세에서 예산 이름과 관련 제품 및 첫 조치를 가져온다', async () => {
    const normalFetch = fetchMock.getMockImplementation()!
    fetchMock.mockImplementation((url, options) => url === '/api/signals/4' + query
      ? Promise.resolve(json({
        ...detail, products: [{ name: '시험 제품' }], next_actions: ['첫 조치', '두 번째 조치'],
        evidence: [{ ...positive, item: '예산', content: '배정예산은 100만 원' }],
      }))
      : normalFetch(url, options))
    await open()
    const content = host.querySelector('.focus')?.textContent
    expect(content).toContain('배정예산')
    expect(content).toContain('시험 제품')
    expect(content).toContain('첫 조치')
    expect(content).not.toContain('두 번째 조치')
  })

  it('서버가 꺼져 있으면 오류를 표시하고 다시 시도한다', async () => {
    fetchMock.mockRejectedValueOnce(new TypeError('offline'))
    await open('/signals/4')
    const alert = host.querySelector('[role="alert"]')
    expect(alert?.textContent).toContain('서버')
    await act(async () => alert!.querySelector('button')!.click())
    expect(body()).toContain(signal.title)
  })

  it('빈 목록을 알린다', async () => {
    fetchMock.mockImplementation(async (url: string) => url.includes('judgment-dates') ? json({ items: [] }) : json(list([])))
    await open()
    expect(body()).toContain('조건에 맞는 시그널이 없습니다.')
    expect(body()).toContain('지금 우선 대응할 시그널이 없습니다.')
    expect(fetchMock.mock.calls.some(([url]) => url.startsWith('/api/signals/'))).toBe(false)
  })
})

describe('수집', () => {
  it('판정이 없는 기준일에서도 수집 건수와 목록을 갱신하고 새로 수집 표시는 생략한다', async () => {
    vi.useFakeTimers()
    let polls = 0
    fetchMock.mockImplementation(async (url: string, options?: RequestInit) => {
      if (url.includes('judgment-dates')) return json({ items: [scope] })
      if (options?.method === 'POST') {
        expect(JSON.parse(String(options.body))).toEqual(scope)
        return json({ run_ids: [1, 2] }, 202)
      }
      if (url.includes('collection-runs')) {
        polls += 1
        return json({ items: [run, { ...run, id: 2, status: polls === 1 ? '실행 중' : '성공', new_count: 1 }] })
      }
      if (url.startsWith('/api/signals/4?')) return json(detail)
      lists += 1
      return lists === 1 ? json({ detail: '이 기준일의 판정이 없습니다' }, 404) : json(list())
    })
    await open()
    expect(body()).toContain('이 기준일의 판정이 없습니다')
    await click('수집 실행')
    expect(buttons().some(button => button.disabled && button.textContent?.includes('수집 중'))).toBe(true)
    await act(async () => { await vi.advanceTimersByTimeAsync(2000) })
    expect(lists).toBe(1)
    await act(async () => { await vi.advanceTimersByTimeAsync(2000) })
    expect(body()).toContain('신규 3건')
    expect(body()).toContain('변경 6건')
    expect(body()).toContain('중복 8건')
    expect(body()).toContain('실패 0건')
    expect(body()).toContain('저장본')
    expect(body()).toContain(signal.title)
    expect(body()).not.toContain('새로 수집')
    expect(lists).toBe(2)
  })

  it.each([[409, '실행 중인 요청이 있습니다'], [501, '실제 수집이 준비되지 않았습니다']])(
    '%i 응답의 서버 사유를 표시한다', async (status, message) => {
      const normalFetch = fetchMock.getMockImplementation()!
      fetchMock.mockImplementation((url, options) => options?.method === 'POST'
        ? Promise.resolve(json({ detail: message }, status))
        : normalFetch(url, options))
      await open()
      await click('수집 실행')
      expect(host.querySelector('[role="alert"]')?.textContent).toContain(message)
      expect(buttons().find(button => button.textContent?.includes('수집 실행'))?.disabled).toBe(false)
    },
  )

  it('현재 수집이 끝나면 최신 기준일의 목록과 실행 건수를 보여 준다', async () => {
    vi.useFakeTimers()
    const previous = { mode: '현재', as_of: '2026-11-09' }
    fetchMock.mockImplementation(async (url, options) => {
      if (url === '/api/judgment-dates') return json({ items: [previous] })
      if (options?.method === 'POST') {
        expect(JSON.parse(String(options.body))).toEqual(previous)
        return json({ run_ids: [1] }, 202)
      }
      if (url.startsWith('/api/collection-runs')) return json({ items: [{ ...run, from_saved: false }] })
      if (url.startsWith('/api/signals/4?')) return json(detail)
      return json(list(url.includes('as_of=2026-11-10') ? [signal] : []))
    })
    await act(async () => {
      root.render(<MemoryRouter initialEntries={['/?' + new URLSearchParams(previous)]}><App /></MemoryRouter>)
    })
    await click('수집 실행')
    await act(async () => { await vi.advanceTimersByTimeAsync(2000) })
    expect(host.querySelector('input[type=date]')).toHaveProperty('value', '2026-11-10')
    expect(body()).toContain(signal.title)
    expect(body()).toContain('신규 2건')
  })

  it('일부 실패 사유를 보이면서 수집 전 목록에 없던 자료에만 새 표시를 붙인다', async () => {
    vi.useFakeTimers()
    const normalFetch = fetchMock.getMockImplementation()!
    fetchMock.mockImplementation(async (url, options) => {
      if (options?.method !== 'POST' && url.includes('collection-runs')) {
        return json({ items: [{ ...run, status: '일부 실패', failed_count: 1, error: '한 출처 응답 실패' }] })
      }
      if (url.startsWith('/api/signals?')) {
        lists += 1
        return json(list(lists === 1 ? [signal] : [signal, second]))
      }
      return normalFetch(url, options)
    })
    await open()
    await click('수집 실행')
    await act(async () => { await vi.advanceTimersByTimeAsync(2000) })
    expect(body()).toContain('일부 실패')
    expect(body()).toContain('한 출처 응답 실패')
    expect(body()).toContain('실패 1건')
    const rows = [...host.querySelectorAll('tbody tr')]
    expect(rows[0].textContent).not.toContain('새로 수집')
    expect(rows[1].textContent).toContain('새로 수집')
  })
})

it.each([
  ['https://www.g2b.go.kr/pn/pnz/pnza/UntyAtchFile/downloadFile.do?bfSpecRegNo=R26BD00297289&fileType=BFDTL&fileSeq=1',
    'https://www.g2b.go.kr/link/PRVA004_02/single/?bfSpecRegNo=R26BD00297289'],
  ['https://www.g2b.go.kr/link/PNPE027_01/single/?bidPbancNo=R26BK01783104&bidPbancOrd=000',
    'https://www.g2b.go.kr/link/PNPE027_01/single/?bidPbancNo=R26BK01783104&bidPbancOrd=000'],
])('원문 링크는 사전규격 첨부 대신 나라장터 상세 화면을 연다', (url, expected) => {
  expect(renderToStaticMarkup(<Original url={url} />).replaceAll('&amp;', '&')).toContain(`href="${expected}"`)
})
