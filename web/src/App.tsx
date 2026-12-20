import { useEffect, useRef } from 'react'
import { NavLink, Route, Routes, useLocation, useSearchParams } from 'react-router'
import { runsUrl, showDate, today, useRequest, type Items, type Run, type Scope } from './api'
import { RunCounts, useCollection } from './collection'
import List from './List'
import SignalPage from './SignalPage'
import { Loading, Notice } from './ui'

export default function App() {
  const [params, setParams] = useSearchParams()
  const { pathname, search } = useLocation()
  const mode = params.get('mode') === '재생' ? '재생' : '현재'
  const asOf = params.get('as_of') || today()
  const scope: Scope = { mode, as_of: asOf }
  const query = '?' + new URLSearchParams(scope)
  const collector = useCollection()
  const dates = useRequest<Items<Scope>>('/api/judgment-dates', collector.revision)
  const main = useRef<HTMLElement>(null)
  const previousPath = useRef(pathname)

  useEffect(() => {
    if (params.get('mode') !== mode || !params.get('as_of')) {
      setParams({ mode, as_of: asOf }, { replace: true })
    }
  }, [params, mode, asOf, setParams])

  useEffect(() => {
    if (previousPath.current === pathname) return
    previousPath.current = pathname
    window.scrollTo(0, 0)
    main.current?.focus()
  }, [pathname])

  const availableDates = (dates.data?.items ?? []).filter(item => item.mode === mode)

  function switchMode(nextMode: Scope['mode']) {
    const latest = (dates.data?.items ?? []).filter(item => item.mode === nextMode)
      .map(item => item.as_of).sort().at(-1)
    setParams({ mode: nextMode, as_of: latest || (nextMode === '현재' ? today() : asOf) })
  }

  return <>
    <header className="site-header">
      <div className="wrap header-inner">
        <div className="header-links">
          <span className="brand">InBody Signal</span>
          <nav aria-label="주 메뉴">
            <NavLink to={{ pathname: '/', search }} end>시그널</NavLink>
            <NavLink to={{ pathname: '/runs', search }}>수집 이력</NavLink>
          </nav>
        </div>
        <div className="mode-controls">
          <label>모드 <select value={mode} onChange={event => switchMode(event.target.value as Scope['mode'])}>
            <option>현재</option><option>재생</option>
          </select></label>
          <label>기준일 <input type="date" value={showDate(asOf)} onChange={event => {
            if (event.target.value) setParams({ mode, as_of: event.target.value })
          }} /></label>
          {!!availableDates.length && <label>저장된 판정 <select
            value={availableDates.some(item => item.as_of === asOf) ? asOf : ''}
            onChange={event => setParams({ mode, as_of: event.target.value })}
          >
            <option value="" disabled>날짜 선택</option>
            {availableDates.map(item => <option key={item.as_of} value={item.as_of}>
              {showDate(item.as_of, item.as_of.length > 10)}
            </option>)}
          </select></label>}
          {mode === '재생' && <span className="replay"><strong>과거 재생</strong> {showDate(asOf)} 기준</span>}
        </div>
      </div>
      {dates.error && <div className="wrap dates-error">
        <Notice message={'저장된 기준일을 불러오지 못했습니다. ' + dates.error.message} retry={dates.retry} />
      </div>}
    </header>
    <main tabIndex={-1} ref={main}>
      <Routes>
        <Route path="/" element={<List scope={scope} query={query} collector={collector} />} />
        <Route path="/signals/:id" element={<SignalPage scope={scope} query={query} revision={collector.revision} />} />
        <Route path="/signals/:id/evidence/:no" element={<SignalPage scope={scope} query={query} revision={collector.revision} />} />
        <Route path="/runs" element={<Runs revision={collector.revision} />} />
        <Route path="*" element={<div className="wrap page"><Notice message="이 페이지를 찾을 수 없습니다." /></div>} />
      </Routes>
    </main>
  </>
}

function Runs({ revision }: { revision: number }) {
  const { data, error, retry } = useRequest<Items<Run>>(runsUrl, revision)
  return <div className="wrap page">
    <h1>수집 이력</h1>
    {error ? <Notice message={error.message} retry={retry} /> : !data ? <Loading /> : !data.items.length ? <p>수집 기록이 없습니다.</p> :
      <div className="table-region">
        <table className="responsive-table">
          <thead><tr>{['출처', '상태', '시작 시각', '종료 시각', '수집 결과', '오류'].map(label => <th scope="col" key={label}>{label}</th>)}</tr></thead>
          <tbody>{data.items.map(run => <tr key={run.id}>
            <td data-label="출처"><strong>{run.source}</strong> {run.from_saved && <span className="badge reference">저장본</span>}</td>
            <td data-label="상태">{run.status}</td>
            <td data-label="시작 시각">{showDate(run.started_at, true)}</td>
            <td data-label="종료 시각">{run.finished_at ? showDate(run.finished_at, true) : '기록 없음'}</td>
            <td data-label="수집 결과"><RunCounts runs={[run]} /></td>
            <td data-label="오류">{run.error || '없음'}</td>
          </tr>)}</tbody>
        </table>
      </div>}
    {data && <button type="button" className="button outline runs-refresh" onClick={retry}>이력 새로고침</button>}
  </div>
}

