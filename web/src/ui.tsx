import { Fragment, type ReactNode } from 'react'
import { Link, useLocation } from 'react-router'
import { httpUrl, showDate, type Result, type Signal } from './api'

export const tone = (result: Result) => ({ '우선 대응': 'priority', '추가 확인': 'review', 참고: 'reference' })[result]

export function PageLink({ to, children, className }: { to: string; children: ReactNode; className?: string }) {
  const { search } = useLocation()
  return <Link className={className} to={{ pathname: to, search }}>{children}</Link>
}

export function Original({ url, children = '원문 열기', className }: { url: string | null | undefined; children?: ReactNode; className?: string }) {
  const href = httpUrl(url)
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

export function Deadline({ value }: { value: Signal['deadline'] }) {
  if (!value) return <>확인 필요</>
  if (value.label === '발주 예정' && value.at) return <>발주 예정 {showDate(value.at).slice(0, 7)}</>
  return <>
    {value.label && <>{value.label} </>}{showDate(value.at, value.time_known)}
    {!value.time_known && <> · 시각 미확인</>}
    {value.urgent && <> <span className="badge urgent">마감 임박</span></>}
  </>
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

