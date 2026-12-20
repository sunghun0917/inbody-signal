import { useEffect, useState } from 'react'

export const results = ['우선 대응', '추가 확인', '참고'] as const
export type Result = typeof results[number]
export type Scope = { mode: '현재' | '재생'; as_of: string }
export type Items<T> = { items: T[] }
type Text = string | null

export type Signal = {
  event_id: number; result: Result; category: Text; direction: Text; title: Text
  kind?: Text; ai_failed?: boolean
  org_name: Text; region: Text; stage: Text; published_at: Text
  deadline: { label: Text; at: Text; time_known: boolean; urgent: boolean } | null
  budget: string | number | null; budget_bundle: boolean; summary: Text
  source_name: Text; source_url: Text
}
export type SignalList = Scope & Items<Signal> & {
  counts: Partial<Record<Result | '전체' | 'total', number>>
}
export type Evidence = {
  no: number; sign: Text; item: Text; content: Text; quote: Text; location: Text; impact: Text
  source: { title: Text; org: Text; published_at: Text; number: Text; url: Text } | null
  fields: { label: string; value: string | number | boolean | null; highlighted: boolean }[]
}
type PastCaseSource = {
  org: Text; title: Text; stage: string; date: Text; amount: number | Text; amount_label: Text; quote: Text; url: Text
}
export type PastCase = PastCaseSource & {
  case_id: string
  summary: Partial<Record<'정책·사업' | '목적' | '대상' | '설명', string>>
  equipment: { label: '산 장비' | '도입한 장비' | '사려는 장비'; value: string } | null
  has_composition_equipment: boolean; reference: boolean
  purchase_group: { count: number; from: Text; through: Text; purchases: PastCaseSource[] } | null
}
export type SignalDetail = Signal & {
  reason: Text; next_actions: string[]
  organizations: { buyer: Text; demand: Text; facility: Text } | null
  stages: { kind: string; title?: Text; number: Text; occurred_at: Text; time_known: boolean; link_status: Text; link_basis: Text; url: Text }[]
  evidence: Evidence[]
  products: { id: number | string; name: string; category: Text; image_url: Text; url: Text; matched: Text | string[]; unknown: Text | string[] }[]
  similar_cases?: PastCase[] | null
  purchase_history: { title: Text; date: Text; amount: number | Text; url: Text }[]
}
export type Run = {
  id: number; source: string; from_saved: boolean; status: '실행 중' | '성공' | '실패' | '일부 실패'
  new_count: number; changed_count: number; duplicate_count: number; failed_count: number
  error: Text; started_at: Text; finished_at: Text
}
export const runsUrl = '/api/collection-runs?limit=20'

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message)
  }
}

export async function request<T>(url: string, options?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(url, options)
  } catch {
    throw new ApiError(0, '서버에 연결할 수 없습니다.')
  }
  const body = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = [body?.detail, body?.error, body?.message].find(value => typeof value === 'string' && value.trim())
    throw new ApiError(response.status, detail === 'Not Found' || !detail
      ? '서버 요청에 실패했습니다. (' + response.status + ')'
      : detail)
  }
  if (body === null) throw new ApiError(response.status, '서버 응답을 읽을 수 없습니다.')
  return body as T
}

export function useRequest<T>(url: string | null, revision = 0) {
  const [attempt, setAttempt] = useState(0)
  const key = JSON.stringify([url, revision, attempt])
  const [state, setState] = useState<{ key: string; data?: T; error?: ApiError }>()
  useEffect(() => {
    if (url === null) return
    const controller = new AbortController()
    request<T>(url, { signal: controller.signal }).then(
      data => { if (!controller.signal.aborted) setState({ key, data }) },
      error => { if (!controller.signal.aborted) setState({ key, error }) },
    )
    return () => controller.abort()
  }, [url, key])
  return {
    ...(state?.key === key ? state : undefined),
    retry: () => setAttempt(value => value + 1),
  }
}

export const isNews = (signal: Signal) => signal.kind === '사업' || signal.kind === '정책'

export function budgetLabel(evidence?: Evidence[]) {
  const content = evidence?.find(item => item.item === '예산')?.content
  return content?.match(/^(배정예산|발주금액|추정가격)은/)?.[1] ?? '예산'
}

const kst = 'Asia/Seoul'
const dateFormatter = new Intl.DateTimeFormat('sv-SE', { timeZone: kst })
const dateTimeFormatter = new Intl.DateTimeFormat('sv-SE', {
  timeZone: kst, dateStyle: 'short', timeStyle: 'short',
})

export const today = () => dateFormatter.format(new Date())

export function showDate(value: Text | undefined, withTime = false) {
  if (!value) return '확인 필요'
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return value
  const date = new Date(/(?:Z|[+-]\d{2}:?\d{2})$/i.test(value) ? value : value + '+09:00')
  if (Number.isNaN(date.valueOf())) return value
  return (withTime ? dateTimeFormatter : dateFormatter).format(date)
}

export function httpUrl(value: Text | undefined) {
  if (!value) return null
  try {
    const url = new URL(value)
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.href : null
  } catch {
    return null
  }
}

export function showValue(value: string | number | boolean | string[] | null | undefined, fallback = '확인 필요') {
  if (Array.isArray(value)) return value.length ? value.join(' · ') : fallback
  if (typeof value === 'boolean') return value ? '예' : '아니요'
  return value === '' || value == null ? fallback : String(value)
}

export function money(value: string | number | null) {
  return typeof value === 'number' ? value.toLocaleString('ko-KR') + '원' : showValue(value)
}

