import { useState } from 'react'
import { budgetLabel, isNews, money, results, showDate, showValue, useRequest, type Result, type Scope, type SignalDetail, type SignalList } from './api'
import { RunCounts, type useCollection } from './collection'
import { Deadline, Facts, Loading, Notice, Original, PageLink, purchaseValue, tone } from './ui'

const filters = ['전체', ...results] as const
const descriptions = ['기준일까지 찾은 시그널', '지금 대응할 수 있는 구매', '빠진 정보를 확인할 건', '수요 근거가 부족한 건']
const columns = ['판정', '사업명', '기관·지역', '단계', '예산', '마감', '원문']

export default function List({ scope, query, collector }: {
  scope: Scope; query: string; collector: ReturnType<typeof useCollection>
}) {
  const [filter, setFilter] = useState<Result | '전체'>('전체')
  const [category, setCategory] = useState('')
  const [search, setSearch] = useState('')
  const { data, error, retry } = useRequest<SignalList>('/api/signals' + query, collector.revision)
  const collection = collector.collection
  const selected = collection?.scope.mode === scope.mode && collection.scope.as_of === scope.as_of ? collection : undefined
  const runs = selected?.runs
  const finished = runs?.flatMap(run => run.finished_at ? [run.finished_at] : [])
    .map(value => showDate(value, true)).sort().at(-1)
  const all = data?.items ?? []
  const first = all.find(signal => signal.result === '우선 대응')
  const firstPath = first && '/signals/' + first.event_id
  const { data: detail, error: detailError } = useRequest<SignalDetail>(firstPath ? '/api' + firstPath + query : null, collector.revision)
  const categories = [...new Set(all.flatMap(signal => signal.category ? [signal.category] : []))]
  const categoryFilter = categories.includes(category) ? category : ''
  const term = search.trim().toLowerCase()
  const items = all.filter(signal =>
    (filter === '전체' || signal.result === filter) &&
    (!categoryFilter || signal.category === categoryFilter) &&
    (!term || [signal.title, signal.org_name, signal.region].some(value => value?.toLowerCase().includes(term))),
  )
  const count = (label: typeof filters[number]) => label === '전체'
    ? (data?.counts.전체 ?? data?.counts.total ?? results.reduce((sum, result) => sum + (data?.counts[result] ?? 0), 0))
    : (data?.counts[label] ?? 0)

  function startCollection() {
    void collector.start(scope, data?.items.map(signal => signal.event_id))
  }

  return <div className="wrap dashboard">
    <div>
      <div className="top-line"><h1>영업 기회</h1>
        <div className="collect" role="group" aria-label="수집 현황">
          {finished && <span className="muted">마지막 수집 {finished}</span>}
          {runs?.some(run => run.from_saved) && <span className="badge reference">저장본</span>}
          {runs && <span role="status"><RunCounts runs={runs} /></span>}
          <button className="button outline" type="button" disabled={collector.busy || (!data && error?.status !== 404)}
            onClick={startCollection}>{collector.busy ? '수집 중' : '수집 실행'}</button>
        </div>
      </div>
      {scope.mode === '재생' && <small>기준일까지 발표된 저장본을 수집합니다.</small>}
      {runs && <ul className="collection-results">{runs.map(run => <li key={run.id}>
        {run.source} · {run.status} {run.from_saved && <span className="badge reference">저장본</span>}
        {run.error && <span> · {run.error}</span>}
      </li>)}</ul>}
      {selected?.error && <Notice message={selected.error} retry={startCollection} />}
      {collection?.pollError && <Notice message={'수집 상태를 확인하지 못했습니다. ' + collection.pollError} retry={collector.retry} />}
    </div>

    {data && <>
      <div className="kpis" role="group" aria-label="판정별 보기">
        {filters.map((label, index) => <button key={label} type="button"
          className={'kpi ' + (label === '전체' ? '' : tone(label))} aria-pressed={filter === label} onClick={() => setFilter(label)}>
          <span>{label === '전체' ? '전체 시그널' : label}</span><strong>{count(label)}건</strong><small>{descriptions[index]}</small>
        </button>)}
      </div>
      {first && firstPath ? <section className="card focus" aria-labelledby="focus-title">
        <div>
          <div className="badges"><span className="badge priority">{first.result}</span>
            {first.stage && <span className="badge line">{first.stage}</span>}</div>
          <h2 id="focus-title"><PageLink to={firstPath}>{showValue(first.title, '제목 확인 필요')}</PageLink></h2>
          <p className="muted">{purchaseValue(showValue(first.org_name))}</p>
          <Facts items={[
            [budgetLabel(detail?.evidence), <>{purchaseValue(money(first.budget))}{first.budget_bundle && <small>묶음 전체</small>}</>],
            [first.deadline?.label || '마감', <Deadline value={first.deadline} asOf={scope.as_of} labeled={false} />],
            ['관련 제품', showValue(detail?.products.map(product => product.name).join(', '))],
          ]} />
        </div>
        <div className="focus-next"><h3>다음 조치</h3>
          {detail || detailError ? <p>{showValue(detail?.next_actions[0])}</p> : <Loading />}
          <div className="actions">
            <PageLink className="button primary" to={firstPath}>근거와 다음 조치 보기</PageLink>
            <Original url={first.source_url} className="button outline" />
          </div>
        </div>
      </section> : <p className="muted"><small>지금 우선 대응할 시그널이 없습니다.</small></p>}
    </>}

    <section aria-labelledby="list-title">
      <div className="section-head"><h2 id="list-title">시그널 목록</h2>
        {data && <div className="list-inputs">
          <label>구분 <select value={categoryFilter} onChange={event => setCategory(event.target.value)}>
            <option value="">전체</option>{categories.map(value => <option key={value}>{value}</option>)}
          </select></label>
          <label>기관, 제목, 지역 검색 <input type="search" value={search} onChange={event => setSearch(event.target.value)} /></label>
        </div>}
      </div>
      {error ? <Notice message={error.message} retry={retry} /> : !data ? <Loading /> :
        !items.length ? <p>조건에 맞는 시그널이 없습니다.</p> :
          <div className="table-region"><table className="responsive-table signal-table">
            <thead><tr>{columns.map(label =>
              <th key={label} scope="col" className={label === '예산' ? 'num' : undefined}>{label}</th>)}</tr></thead>
            <tbody>{items.map(signal => {
              const news = isNews(signal)
              const none = <span className="muted" role="img" aria-label="해당 없음">-</span>
              const budget = money(signal.budget)
              return <tr key={signal.event_id}>
                <td data-label="판정"><div className="badges"><span className={'badge ' + tone(signal.result)}>{signal.result}</span>
                  {signal.direction === '감소' && <span className="badge reference">수요 감소</span>}
                  {signal.ai_failed && <span className="badge reference">AI 분석 실패</span>}
                </div></td>
                <td data-label="사업명"><PageLink className="signal-title" to={'/signals/' + signal.event_id}>{showValue(signal.title, '제목 확인 필요')}</PageLink>
                  <small>{showValue(signal.category)} · {showValue(signal.source_name)} · {showDate(signal.published_at)} 발표
                    {runs && selected?.baseline && !selected.baseline.has(signal.event_id) && <> · <strong>새로 수집</strong></>}
                  </small>
                </td>
                <td data-label="기관·지역">{news ? showValue(signal.org_name) : purchaseValue(showValue(signal.org_name))}{signal.region && <small>{signal.region}</small>}</td>
                <td data-label="단계">{news ? showValue(signal.stage) : purchaseValue(showValue(signal.stage))}</td>
                <td data-label="예산" className="num">{news && signal.budget == null ? none : news ? budget : purchaseValue(budget)}
                  {signal.budget_bundle && <small>묶음 전체</small>}
                </td>
                <td data-label="마감">{news && !signal.deadline ? none : <Deadline value={signal.deadline} asOf={scope.as_of} compact />}</td>
                <td data-label="원문"><Original url={signal.source_url} className="source-link">
                  원문<span className="sr-only"> · {showValue(signal.title, '제목 확인 필요')}</span>
                </Original></td>
              </tr>
            })}</tbody>
          </table></div>}
    </section>
  </div>
}

