import { Fragment, type ReactNode } from 'react'
import { Link, useLocation } from 'react-router'
import { httpUrl, showDate, type Result, type Signal } from './api'

export const tone = (result: Result) => ({ '우선 대응': 'priority', '추가 확인': 'review', 참고: 'reference' })[result]

export function PageLink({ to, children, className }: { to: string; children: ReactNode; className?: string }) {
  const { search } = useLocation()
  return <Link className={className} to={{ pathname: to, search }}>{children}</Link>
}

export function Original({ url, children = '원문 열기', className }: { url: string | null | undefined; children?: ReactNode; className?: string }) {
  // 나라장터 API는 사전규격에 첨부 내려받기 주소만 주므로 같은 번호의 상세 화면으로 보낸다.
  const href = httpUrl(url)?.replace(/^(https:\/\/www\.g2b\.go\.kr)\/pn\/.*\/downloadFile\.do\?bfSpecRegNo=(\w+).*$/,
    '$1/link/PRVA004_02/single/?bfSpecRegNo=$2')
  return href
    ? <a href={href} target="_blank" rel="noopener noreferrer" className={className}>{children} ↗</a>
    : <span>원문 링크 확인 필요</span>
}

export function Notice({ message, retry }: { message: string; retry?: () => void }) {
  return <div className="notice" role="alert">
    <p>{message}</p>
    {retry && <button type="button" className="button" onClick={retry}>다시 시도</button>}
  </div>
}

export function Loading() {
  return <p role="status">불러오는 중입니다.</p>
}

export function purchaseValue(value: string) {
  return value === '확인 필요' ? <span className="unknown">{value}</span> : value
}

export function Deadline({ value, asOf, compact = false, labeled = true }: {
  value: Signal['deadline']; asOf: string; compact?: boolean; labeled?: boolean
}) {
  if (!value) return purchaseValue('확인 필요')
  const day = showDate(value.at)
  const month = day.slice(0, 7)
  const planned = value.label === '발주 예정'
  const [year, monthNumber] = month.split('-').map(Number)
  const end = planned ? Date.UTC(year, monthNumber, 0) : Date.parse(day)
  const days = (end - Date.parse(showDate(asOf))) / 86_400_000
  const date = showDate(value.at, value.time_known)
  const displayDate = planned && value.at ? month
    : compact && /^\d{4}-\d{2}-\d{2}/.test(date) && date.slice(0, 4) === asOf.slice(0, 4) ? date.slice(5) : date
  const status = planned ? (days < 0 ? '예정 월 지남' : '')
    : days < 0 ? '마감 지남' : days === 0 ? 'D-DAY' : days > 0 ? 'D-' + days : ''
  return <span className={compact ? 'deadline compact' : 'deadline'}>
    <span className="deadline-date">{labeled && value.label && value.label + ' '}
      {purchaseValue(displayDate)}
      {!planned && !value.time_known && ' · 시각 미확인'}
    </span>
    {(status || value.urgent) && <span className="deadline-status">
      {status && <span className={days < 0 ? 'muted' : days <= 7 ? 'dday soon' : 'dday'}>{status}</span>}
      {value.urgent && <span className="badge urgent">마감 임박</span>}
    </span>}
  </span>
}

export function Facts({ items }: { items: [string, ReactNode][] }) {
  return <dl className="facts">{items.map(([label, value]) =>
    <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
}

export function TextList({ items, empty, ordered = false }: { items: string[]; empty: string; ordered?: boolean }) {
  const List = ordered ? 'ol' : 'ul'
  return items.length ? <List>{items.map((item, index) => <li key={index}>{item}</li>)}</List> : <p>{empty}</p>
}

export function Breadcrumb({ eventId, current }: { eventId?: number; current: string }) {
  return <nav className="breadcrumb" aria-label="현재 위치">
    <PageLink to="/">시그널 목록</PageLink><span aria-hidden="true">›</span>
    {eventId !== undefined && <Fragment>
      <PageLink to={'/signals/' + eventId}>시그널 상세</PageLink><span aria-hidden="true">›</span>
    </Fragment>}
    <strong aria-current="page">{current}</strong>
  </nav>
}

