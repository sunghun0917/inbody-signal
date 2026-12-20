import { useRef, useState } from 'react'
import { money, results, showDate, showValue, useRequest, type Result, type Scope, type SignalList } from './api'
import { RunCounts, type useCollection } from './collection'
import { Deadline, Loading, Notice, Original, PageLink, tone } from './ui'

const filters = ['전체', ...results] as const
const cardTitles = { '추가 확인': '수요는 보이지만 구매는 미확정입니다', 참고: '배경으로 알아둘 소식' }

export default function List({ scope, query, collector }: {
  scope: Scope; query: string; collector: ReturnType<typeof useCollection>
}) {
  const [filter, setFilter] = useState<Result | '전체'>('전체')
  const [category, setCategory] = useState('')
  const [search, setSearch] = useState('')
  const heading = useRef<HTMLHeadingElement>(null)
  const { data, error, retry } = useRequest<SignalList>('/api/signals' + query, collector.revision)
  const collection = collector.collection
  const selected = collection?.scope.mode === scope.mode && collection.scope.as_of === scope.as_of ? collection : undefined
  const all = data?.items ?? []
  const categories = [...new Set(all.flatMap(signal => signal.category ? [signal.category] : []))]
  const categoryFilter = categories.includes(category) ? category : ''
  const items = all.filter(signal =>
    (filter === '전체' || signal.result === filter) &&
    (!categoryFilter || signal.category === categoryFilter) &&
    (!search.trim() || [signal.title, signal.org_name, signal.region].some(value => value?.toLowerCase().includes(search.trim().toLowerCase()))),
  )
  const count = (label: typeof filters[number]) => label === '전체'
    ? (data?.counts.전체 ?? data?.counts.total ?? results.reduce((sum, result) => sum + (data?.counts[result] ?? 0), 0))
    : (data?.counts[label] ?? 0)

  function choose(result: Result) {
    setFilter(result)
    setCategory('')
    setSearch('')
    heading.current?.focus()
  }

  function startCollection() {
    void collector.start(scope, data?.items.map(signal => signal.event_id))
  }

  return <>
    <div className="wrap overview">
      <h1>먼저 대응할 기관부터 보세요</h1>
      {data && <div className="overview-grid">
        {results.map(result => {
          const signals = all.filter(signal => signal.result === result)
          const first = signals[0]
          return <article key={result} className={'overview-card ' + tone(result)}>
            <span className="badge">{result} {count(result)}건</span>
            {result === '우선 대응' ? <>
              <h2>{first ? showValue(first.title, '제목 확인 필요') : '우선 대응 시그널 없음'}</h2>
              {first && <>
                <p>{first.org_name && <>{first.org_name}<br /></>}
                  {first.stage && <>{first.stage}<br /></>}
                  {first.budget != null && <>예산 {money(first.budget)}<br /></>}
                  {first.deadline && <Deadline value={first.deadline} />}
                </p>
                <PageLink className="button white" to={'/signals/' + first.event_id}>근거와 다음 조치 보기 →</PageLink>
              </>}
            </> : <>
              <h2>{cardTitles[result]}</h2>
              <button className="button white" type="button" onClick={() => choose(result)}>{count(result)}건 보기 ↓</button>
              {!!signals.length && <ul>{signals.slice(0, 3).map(signal => <li key={signal.event_id}>
                <PageLink to={'/signals/' + signal.event_id}>{showValue(signal.title, '제목 확인 필요')}</PageLink>
              </li>)}</ul>}
            </>}
          </article>
        })}
      </div>}

      <section className="collection-bar" aria-labelledby="collection-heading">
        <div><h2 id="collection-heading">수집 현황</h2>
          {scope.mode === '재생' && <p>기준일까지 발표된 저장본을 수집합니다.</p>}
        </div>
        <button className="button primary" type="button" disabled={collector.busy || (!data && error?.status !== 404)}
          onClick={startCollection}>
          {collector.busy ? '수집 중' : '수집 실행'}
        </button>
        {selected?.error && <Notice message={selected.error} retry={startCollection} />}
        {collection?.pollError && <Notice message={'수집 상태를 확인하지 못했습니다. ' + collection.pollError} retry={collector.retry} />}
        {selected?.runs && <div className="collection-results" role="status">
          <strong><RunCounts runs={selected.runs} /></strong>
          <ul>{selected.runs.map(run => <li key={run.id}>
            {run.source} · {run.status} {run.from_saved && <span className="badge reference">저장본</span>}
            {run.error && <span> · {run.error}</span>}
          </li>)}</ul>
        </div>}
      </section>
    </div>
    <section className="list-section">
      <div className="wrap">
        <h2 ref={heading} tabIndex={-1}>시그널 목록</h2>
        {error ? <Notice message={error.message} retry={retry} /> : !data ? <Loading /> : <>
          <div className="list-controls">
            <div className="filters" role="group" aria-label="판정별 보기">
              {filters.map(label => <button key={label} type="button" aria-pressed={filter === label} onClick={() => setFilter(label)}>
                {label} {count(label)}
              </button>)}
            </div>
            <div className="list-inputs">
              <label>구분 <select value={categoryFilter} onChange={event => setCategory(event.target.value)}>
                <option value="">전체</option>{categories.map(value => <option key={value}>{value}</option>)}
              </select></label>
              <label>기관, 제목, 지역 검색 <input type="search" value={search} onChange={event => setSearch(event.target.value)} /></label>
            </div>
          </div>
          {!items.length ? <p>조건에 맞는 시그널이 없습니다.</p> :
            <div className="table-region"><table className="responsive-table signal-table">
              <thead><tr>{['판정', '시그널', '기관·지역', '단계 / 마감', '핵심 근거', '출처', '상세'].map(label =>
                <th key={label} scope="col">{label}</th>)}</tr></thead>
              <tbody>{items.map(signal => <tr key={signal.event_id}>
                <td data-label="판정"><span className={'badge ' + tone(signal.result)}>{signal.result}</span>
                  {signal.direction === '감소' && <span className="badge reference">수요 감소</span>}
                  {signal.ai_failed && <span className="badge reference">AI 분석 실패</span>}
                  {selected?.runs && selected.baseline && !selected.baseline.has(signal.event_id) && <span className="badge review">새로 수집</span>}
                </td>
                <td data-label="시그널"><PageLink className="signal-title" to={'/signals/' + signal.event_id}>{showValue(signal.title, '제목 확인 필요')}</PageLink>
                  <small>{showValue(signal.category)}{signal.budget != null ? ' · ' + money(signal.budget) : ''}</small>
                  <p>{showValue(signal.summary)}</p>
                </td>
                <td data-label="기관·지역">{showValue(signal.org_name)}{signal.region && <small>{signal.region}</small>}</td>
                <td data-label="단계 / 마감">{showValue(signal.stage)}<small><Deadline value={signal.deadline} /></small></td>
                <td data-label="핵심 근거">{showValue(signal.top_evidence?.text)}
                  {signal.top_evidence?.source && <small>{signal.top_evidence.source}</small>}
                  <small>근거 {signal.evidence_count}개</small>
                </td>
                <td data-label="출처">{showValue(signal.source_name)}<small>발표일 {showDate(signal.published_at)}</small><Original url={signal.source_url} /></td>
                <td data-label="상세"><PageLink className="button dark" to={'/signals/' + signal.event_id}>상세 보기 →</PageLink></td>
              </tr>)}</tbody>
            </table></div>}
        </>}
      </div>
    </section>
  </>
}

