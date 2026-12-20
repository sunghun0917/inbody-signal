import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import type { Evidence } from './api'

const scope = { mode: '재생', as_of: '2026-11-10' }
const query = '?' + new URLSearchParams(scope)
const signal = {
  event_id: 4, result: '우선 대응', category: '구매 진행', direction: '증가',
  title: '시험용 구매 시그널', org_name: '시험 기관', region: null, stage: '사전규격',
  published_at: '2026-11-09', deadline: { label: '의견 마감', at: '2026-11-14', time_known: false, urgent: true },
  budget: null, summary: '시험 설명', missing: [],
  top_evidence: { text: '시험 근거', source: '공고' }, evidence_count: 3, source_name: '공고', source_url: 'https://example.org',
}
const second = { ...signal, event_id: 2, title: '시험용 사업 시그널', result: '추가 확인', deadline: null }
const detail = {
  ...signal, reason: '시험 해석', next_actions: [], organizations: { buyer: null, demand: null, facility: null },
  stages: [{ kind: '발주계획', link_status: '후보', link_basis: '시험 연결', number: null, occurred_at: null, time_known: false, url: null }],
  evidence: [], products: [], purchase_history: [], similar_cases: [],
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
const openEvidence = (path = '', evidence: Evidence[] = [positive, unknown, negative]) => {
  const normalFetch = fetchMock.getMockImplementation()!
  fetchMock.mockImplementation((url, options) => url.startsWith('/api/signals/4?')
    ? Promise.resolve(json({ ...detail, evidence }))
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
    expect(rows()[0]).toContain('시각 미확인')
    expect(rows()[0]).toContain('근거 3개')
    expect(host.querySelector('.overview-card.priority')?.textContent).toContain(signal.org_name)
    expect(body()).toContain('추가 확인 8')
    await click('추가 확인 8')
    expect(rows()).toHaveLength(1)
    expect(rows()[0]).toContain(second.title)
  })

  it('설명, 해석, 근거 순서와 단계 후보 및 빈 목록을 표시한다', async () => {
    await open('/signals/4')
    const headings = [...host.querySelectorAll('h2')].map(h => h.textContent ?? '')
    expect(headings.findIndex(h => h.includes('어떤 시그널'))).toBeLessThan(headings.findIndex(h => h.includes('영업 관점의 해석')))
    expect(headings.findIndex(h => h.includes('영업 관점의 해석'))).toBeLessThan(headings.findIndex(h => h.includes('원문에서 확인한 근거')))
    expect(body()).toContain('같은 구매일 수 있음')
    expect(body()).toContain('근거 없음')
    expect(body()).toContain('수집한 자료에서 찾은 구매 이력이 없습니다')
  })

  it('확인 필요 근거는 해석에만 표시하고 원문 목록에서 제외한다', async () => {
    await openEvidence()
    const links = [...host.querySelectorAll<HTMLAnchorElement>('.evidence-list a')]
    expect(host.querySelector('.sign-grid')?.textContent).toContain(unknown.item)
    expect(host.querySelector('.sign-grid')?.textContent).not.toContain(unknown.content)
    expect(body()).toContain('원문에서 확인한 근거 2개')
    expect(links.map(link => new URL(link.href).pathname)).toEqual(['/signals/4/evidence/1', '/signals/4/evidence/3'])
  })

  it('국립암센터 해석에서는 기관을 합치고 원문 근거는 별도로 유지한다', async () => {
    await openEvidence('', [
      { ...positive, item: '품목', content: '체지방측정기' },
      { ...positive, no: 4, item: '수요기관', content: '국립암센터' },
      { ...positive, no: 5, item: '발주기관', content: '국립암센터' },
      { ...unknown, no: 8, item: '수량', content: '확인 필요' },
    ])
    expect([...host.querySelectorAll('.sign-grid li')].map(item => item.textContent)).toEqual([
      '품목: 체지방측정기', '수요·발주기관: 국립암센터', '수량',
    ])
    const evidence = host.querySelector('.evidence-list')?.textContent
    expect(evidence).toContain('수요기관 · 국립암센터')
    expect(evidence).toContain('발주기관 · 국립암센터')
  })

  it('국립암센터 예산 근거에서 원문 값과 표의 원화 표기를 각각 표시한다', async () => {
    await openEvidence('/evidence/3', [{
      ...positive, no: 3, item: '예산', content: '배정예산은 2,396만 원',
      quote: 'asignBdgtAmt: 23960000', location: '나라장터 응답 · 배정예산',
      fields: [{ label: '예산', value: 23960000, highlighted: true }],
    }])
    expect(host.querySelector('blockquote')?.textContent).toBe('asignBdgtAmt: 23960000')
    expect(host.querySelector('.field-table td')?.textContent).toBe('23,960,000원')
  })

  it.each([
    [[positive, unknown], ['＋ 가능성을 높이는 근거', '？ 확인이 필요한 근거']],
    [[positive, negative, unknown], ['＋ 가능성을 높이는 근거', '－ 가능성을 낮추는 근거', '？ 확인이 필요한 근거']],
  ])('해석에는 근거가 있는 칸만 표시한다 (%#)', async (evidence, labels) => {
    await openEvidence('', evidence)
    const interpretation = host.querySelector('.interpretation')
    expect([...interpretation!.querySelectorAll('h3')].map(heading => heading.textContent)).toEqual(labels)
    expect(interpretation?.textContent).not.toContain('확인된 항목 없음')
  })

  it('해석할 근거가 모두 비면 이유만 표시한다', async () => {
    await open('/signals/4')
    const interpretation = host.querySelector('.interpretation')
    expect(interpretation?.querySelector('.sign-grid')).toBeNull()
    expect(interpretation?.textContent).toBe(detail.reason)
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
    expect(body()).toContain('시그널이 없습니다')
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

