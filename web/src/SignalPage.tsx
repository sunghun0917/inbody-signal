import type { ReactNode } from 'react'
import { useParams } from 'react-router'
import { budgetLabel, isNews, money, showDate, showValue, useRequest, type Evidence, type PastCase, type Scope, type SignalDetail } from './api'
import { Breadcrumb, Deadline, Facts, Loading, Notice, Original, PageLink, purchaseValue, TextList, tone } from './ui'

const signs = {
  '＋': { label: '긍정 요인', className: 'plus' },
  '－': { label: '제약 요인', className: 'minus' },
  '？': { label: '확인 필요', className: 'ask' },
}

function signOf(evidence: Evidence) {
  const sign = evidence.sign?.normalize('NFKC')
  return sign === '+' ? '＋' : sign === '-' || sign === '−' ? '－' : '？'
}

const signalPath = (id: number) => '/signals/' + id
const evidencePath = (id: number, no: number) => signalPath(id) + '/evidence/' + no

export default function SignalPage({ scope, query, revision }: { scope: Scope; query: string; revision: number }) {
  const { id, no } = useParams()
  const { data, error, retry } = useRequest<SignalDetail>('/api/signals/' + encodeURIComponent(id ?? '') + query, revision)
  if (error || !data) return <div className="wrap page">
    <Breadcrumb current={no ? '근거 상세' : '시그널 상세'} />
    {error ? <Notice message={error.message} retry={retry} /> : <Loading />}
  </div>
  const evidence = Object.keys(signs).flatMap(sign => data.evidence.filter(item => signOf(item) === sign))
  const confirmed = evidence.filter(item => signOf(item) !== '？')
  if (no === undefined) return <Detail signal={data} evidence={evidence} confirmed={confirmed} asOf={scope.as_of} />
  const index = confirmed.findIndex(item => String(item.no) === no)
  if (index >= 0) return <EvidencePage signal={data} confirmed={confirmed} index={index} />
  const exists = data.evidence.some(item => String(item.no) === no)
  return <div className="wrap page">
    <Breadcrumb eventId={data.event_id} current="근거 상세" />
    <Notice message={exists ? '원문에서 확인되지 않은 항목입니다.' : '이 근거를 찾을 수 없습니다.'} />
  </div>
}

function Detail({ signal, evidence, confirmed, asOf }: {
  signal: SignalDetail; evidence: Evidence[]; confirmed: Evidence[]; asOf: string
}) {
  const org = signal.organizations
  const news = isNews(signal)
  const reference = signal.result === '참고'
  const facts: [string, ReactNode][] = news ? [
    [signal.kind === '정책' ? '발표 기관' : '시행 기관', showValue(signal.org_name)],
    ...(['대상', '일정', '설치장소·사용부서'].flatMap((item): [string, ReactNode][] => {
      const value = confirmed.find(entry => entry.item === item)?.content
      return value ? [[item === '설치장소·사용부서' ? '장소' : item, value]] : []
    })),
  ] : [
    ...(org?.buyer && org.buyer === org.demand
      ? [['발주·수요기관', org.buyer] as [string, ReactNode]]
      : [['발주기관', purchaseValue(showValue(org?.buyer))], ['수요기관', purchaseValue(showValue(org?.demand))]] as [string, ReactNode][]),
    ['사용 시설', purchaseValue(showValue(org?.facility))],
    [budgetLabel(signal.evidence), <>{purchaseValue(money(signal.budget))}{signal.budget_bundle && <small>묶음 전체</small>}</>],
    [signal.deadline?.label || '마감', <Deadline value={signal.deadline} asOf={asOf} labeled={false} />],
  ]

  return <>
    <section className="hero">
      <div className="wrap hero-inner">
        <Breadcrumb current="시그널 상세" />
        <div className="hero-lead">
          <div>
            <div className="badges">
              <span className={'badge ' + tone(signal.result)}>{signal.result}</span>
              {signal.category && <span className="badge line">{signal.category}</span>}
              {signal.stage && <span className="badge line">{signal.stage}</span>}
              {signal.direction === '감소' && <span className="badge reference">수요 감소</span>}
              {signal.ai_failed && <span className="badge reference">AI 분석 실패</span>}
            </div>
            <h1>{showValue(signal.title, '제목 확인 필요')}</h1>
            <p className="org">{[signal.org_name, signal.region].filter(Boolean).join(' · ')}</p>
          </div>
          <Original url={signal.source_url} className="button outline" />
        </div>
        <Facts items={[...facts, ['발표일', showDate(signal.published_at)], ['출처', showValue(signal.source_name)]]} />
      </div>
    </section>
    <div className="wrap detail">
      <div className="lead-grid">
        <section className="card">
          <h2>사업 개요</h2>
          <p className="summary">{showValue(signal.summary)}</p>
          <div className="reading">
            <h2>영업 해석</h2>
            <p className="summary">{showValue(signal.reason)}</p>
          </div>
        </section>
        <section className={'card next ' + tone(signal.result) + '-next'}>
          <h2>다음 조치</h2>
          <TextList items={signal.next_actions} empty="다음 조치 확인 필요" ordered />
        </section>
      </div>

      {!news && <Stages signal={signal} news={false} />}

      {news && signal.result === '추가 확인' && signal.similar_cases !== undefined &&
        <PastCases cases={signal.similar_cases} />}

      <section className="card">
        <h2>{reference ? (news ? '원문에서 확인한 사실' : '공고에서 확인한 사실') : '판단 근거: 원문에서 확인한 사실'} {confirmed.length}개</h2>
        {reference && !news && <p className="muted">체성분 장비 구매 근거가 확인되지 않은 공고입니다.</p>}
        {evidence.length ? <table className="responsive-table reasons">
          <thead><tr>{!reference && <th scope="col">구분</th>}<th scope="col">항목</th><th scope="col">내용</th><th scope="col">근거</th></tr></thead>
          <tbody>{evidence.map(item => {
            const sign = signOf(item)
            const unknown = sign === '？'
            const names = item.item === '품목' ? item.content?.split(', ') ?? [] : []
            const content = names.length >= 5
              ? (names.find(name => /체지방측정기|체성분분석기/.test(name)) ?? names[0]) + ' 외 ' + (names.length - 1) + '종'
              : showValue(item.content)
            return <tr key={item.no} className={unknown ? undefined : 'go'}>
              {!reference && <td data-label="구분"><span className={'sign ' + signs[sign].className}>{sign} {signs[sign].label}</span></td>}
              <td data-label="항목">{showValue(item.item)}</td>
              <td data-label="내용" className={unknown ? 'unknown' : undefined}>{unknown ? '원문에서 확인되지 않음' : content}</td>
              <td data-label="근거">{!unknown && <PageLink to={evidencePath(signal.event_id, item.no)}>
                근거 보기<span className="sr-only"> · {showValue(item.item)}</span> <span aria-hidden="true">→</span>
              </PageLink>}</td>
            </tr>
          })}</tbody>
        </table> : <p>근거 없음</p>}
      </section>

      {news && <Stages signal={signal} news />}

      <Products signal={signal} confirmed={confirmed} news={news} />

      <section className="card">
          <h2>기관별 구매 이력</h2>
          {signal.purchase_history.length ? <div className="table-region"><table className="responsive-table">
            <thead><tr><th scope="col">제목</th><th scope="col">날짜</th><th scope="col">금액</th><th scope="col">출처</th></tr></thead>
            <tbody>{signal.purchase_history.map((entry, index) => <tr key={index}>
              <td data-label="제목">{showValue(entry.title)}</td><td data-label="날짜">{showDate(entry.date)}</td>
              <td data-label="금액">{money(entry.amount)}</td><td data-label="출처"><Original url={entry.url} /></td>
            </tr>)}</tbody>
          </table></div> : <p className="muted">수집한 자료에서 찾은 구매 이력이 없습니다</p>}
      </section>
    </div>
  </>
}

function PastCases({ cases }: { cases: PastCase[] | null }) {
  const ordered = cases && [
    ...cases.filter(entry => entry.has_composition_equipment),
    ...cases.filter(entry => !entry.has_composition_equipment),
  ]
  return <section className="card past-cases" aria-labelledby="past-cases-title">
    <h2 id="past-cases-title">{ordered === null ? '검색된 과거 사례'
      : ordered.length ? '검색된 과거 사례 ' + ordered.length + '건' : '검색된 과거 사례 없음'}</h2>
    {ordered === null ? <p className="muted">과거 사례를 아직 검색하지 않았습니다.</p> :
      ordered.length === 0 ? <p className="muted">수요가 없다는 뜻은 아닙니다.</p> : <>
        <p className="muted">목적이 비슷한지 아직 비교하지 않은 검색 결과입니다. 판정에는 반영하지 않습니다.</p>
        <ul className="case-list">{ordered.slice(0, 3).map(entry => <PastCaseItem key={entry.case_id} entry={entry} />)}</ul>
        {ordered.length > 3 && <details>
          <summary>나머지 사례 {ordered.length - 3}건 보기</summary>
          <ul className="case-list">{ordered.slice(3).map(entry => <PastCaseItem key={entry.case_id} entry={entry} />)}</ul>
        </details>}
      </>}
  </section>
}

function PastCaseItem({ entry }: { entry: PastCase }) {
  const stage = entry.stage === '구매·계약' ? '구매 확인' : entry.stage === '설치·도입' ? '도입 확인' : entry.stage
  const group = entry.purchase_group
  const heading = (group && entry.summary['정책·사업']) || entry.org || entry.title || entry.case_id
  const facts: [string, string][] = (['정책·사업', '목적', '대상'] as const).flatMap(label => {
    const value = entry.summary[label]
    return value ? [[label, value]] : []
  })
  if (entry.equipment) facts.push([entry.equipment.label, entry.equipment.value])
  return <li className="past-case">
    <div className="past-case-header">
      <h3>{heading}</h3>
      <span className={'badge ' + (stage === '구매 확인' ? 'dark' : 'line')}>{stage}</span>
      {entry.reference && <span className="badge reference">참고 사례</span>}
      {entry.date && <time dateTime={entry.date}>{showDate(entry.date)}</time>}
      {entry.url && <Original url={entry.url} />}
    </div>
    {entry.title && entry.title !== heading && <p className="muted">{entry.title}</p>}
    {entry.amount !== null && <p><span className="muted">{entry.amount_label || '금액'}</span> {money(entry.amount)}</p>}
    {(facts.length > 0 || entry.summary.설명) && <div className="past-case-summary">
      <small>원문을 줄여 쓴 내용</small>
      {facts.length > 0 && <Facts items={facts} />}
      {entry.summary.설명 && <p>{entry.summary.설명}</p>}
    </div>}
    {entry.quote && <div className="past-case-original"><small>원문</small><blockquote>{entry.quote}</blockquote></div>}
    {group && group.count > 0 && <details>
      <summary>개별 구매 {group.count}건 보기</summary>
      <p className="muted">{showDate(group.from)}{group.from !== group.through && ' ~ ' + showDate(group.through)}</p>
      <table className="responsive-table"><thead><tr>
        <th scope="col">기관</th><th scope="col">날짜</th><th scope="col">금액</th><th scope="col">원문</th>
      </tr></thead><tbody>{group.purchases.map((purchase, index) => <tr key={index}>
        <td data-label="기관">{purchase.org}</td><td data-label="날짜">{showDate(purchase.date)}</td>
        <td data-label="금액">{purchase.amount !== null && money(purchase.amount)}</td>
        <td data-label="원문">{purchase.url && <Original url={purchase.url} />}</td>
      </tr>)}</tbody></table>
    </details>}
  </li>
}

const standardStages = ['발주계획', '사전규격', '입찰공고', '계약']

function Stages({ signal, news }: { signal: SignalDetail; news: boolean }) {
  const { stages } = signal
  const latest = stages.map(stage => stage.link_status).lastIndexOf('확정')
  const latestKind = stages[latest]?.kind
  const order = latestKind === '낙찰' ? 2 : standardStages.indexOf(latestKind)
  const missing = news || order < 0 ? [] : standardStages.slice(order + 1)
    .filter(kind => !stages.some(stage => stage.kind === kind))

  return <section className="card">
    <h2>{news ? '관련 소식' : '구매 진행 단계'}</h2>
    {stages.length ? <ol className={news ? 'related-news' : 'steps'}>
      {stages.map((stage, index) => {
        const candidate = stage.link_status === '후보'
        const current = !news && index === latest
        const dashed = !news && (candidate || stages[index + 1]?.link_status === '후보' || (index === stages.length - 1 && missing.length > 0))
        const basis = news ? stage.link_basis : stage.link_basis?.replace(
          /\(공개 (\d{4}-\d{2}-\d{2}T[^)]+)\)/g, (_, value: string) => '(공개 ' + showDate(value, true) + ')',
        )
        return <li key={index} className={[!news && candidate && 'maybe', current && 'now', dashed && 'dash'].filter(Boolean).join(' ') || undefined}>
          <strong>{news ? stage.title || stage.kind : stage.kind}</strong>
          {candidate && <span className="badge line">{news ? '같은 건일 수 있는 자료' : '같은 구매일 수 있음'}</span>}
          {current && <span className="badge dark">확인된 최신 단계</span>}
          <small>{showDate(stage.occurred_at, !news && stage.time_known)}{!news && !stage.time_known && ' · 시각 미확인'}</small>
          {!news && stage.number && <small>{stage.number}</small>}
          {basis && <p>{basis}</p>}
          <Original url={stage.url}>원문</Original>
        </li>
      })}
      {missing.map(kind => <li key={kind} className="none dash"><strong>{kind}</strong><small>확인된 자료 없음</small></li>)}
    </ol> : <p className="muted">{news ? '확인된 관련 소식 없음' : '확인된 구매 단계 없음'}</p>}
  </section>
}

const referenceModel = '규격서에 적힌 기준 모델'

function specifications(values: SignalDetail['products'][number]['matched']) {
  return [values].flat().filter((value): value is string => Boolean(value)).map(value =>
    value.replace(/ 지원$/, '').replace(/^(체수분|위상각) 측정$/, '$1')
      .replace(/^내장지방(?: 단면적)?(?: 확인)?$/, '내장지방'),
  )
}

function Products({ signal, confirmed, news }: { signal: SignalDetail; confirmed: Evidence[]; news: boolean }) {
  const products = signal.products.map(product => ({
    ...product, matched: specifications(product.matched), unknown: specifications(product.unknown),
  }))
  const requirements = [...new Set(products.flatMap(product => [...product.matched, ...product.unknown]))]
  const hasVisceralFatArea = signal.products.some(product => [product.matched, product.unknown].flat()
    .some(value => value?.startsWith('내장지방 단면적')))
  const hasSpecs = confirmed.some(item => ['측정방식', '측정부위', '주파수', '요구기능', '규격', '특정제품명'].includes(item.item || ''))
  const empty = signal.result === '참고' && !news
    ? '체성분 장비 구매가 확인되지 않아 제품을 추천하지 않습니다.'
    : hasSpecs ? '원문의 규격으로 추천할 제품을 찾지 못했습니다. 필수 사양에 맞는 모델을 확인하세요.'
      : '원문에 장비 규격이 없어 제품을 추천하기 어렵습니다. 필요한 측정 항목과 장비의 필수 기능을 확인하세요.'

  return <section className="card" aria-labelledby="products-title">
    <h2 id="products-title">{products.length ? '관련 제품과 요구 사양 비교' : '관련 제품'}</h2>
    {products.length ? <div className="scroll" role="region" aria-labelledby="products-title" tabIndex={0}>
      <table className="compare">
        <thead><tr><th scope="col">규격서의 요구 사양</th>{products.map(product => <th key={product.id} scope="col">
          <div className="product">
            {product.image_url && /^\/products\/\d+\.png$/.test(product.image_url) &&
              <img src={product.image_url} alt="" onError={event => { event.currentTarget.hidden = true }} />}
            <div>{product.name}{product.category && <small>{product.category}</small>}</div>
          </div>
        </th>)}</tr></thead>
        <tbody>
          {requirements.map(requirement => <tr key={requirement}>
            <th scope="row">{requirement === '내장지방' && hasVisceralFatArea ? '내장지방 단면적' : requirement}</th>
            {products.map(product => <td key={product.id}>{product.matched.includes(requirement)
              ? <span className="ok">{requirement === referenceModel ? '✓ 기준 모델' : '✓ 지원'}</span>
              : requirement === referenceModel ? '다른 모델'
                : product.unknown.includes(requirement) ? <span className="unknown">확인 필요</span>
                  : <span className="muted" role="img" aria-label="비교 정보 없음">-</span>}</td>)}
          </tr>)}
          <tr><th scope="row">제품 정보</th>{products.map(product =>
            <td key={product.id}><Original url={product.url}>{product.name} 보기</Original></td>)}</tr>
        </tbody>
      </table>
    </div> : <p className="muted">{empty}</p>}
  </section>
}

function EvidencePage({ signal, confirmed, index }: { signal: SignalDetail; confirmed: Evidence[]; index: number }) {
  const evidence = confirmed[index]
  const previous = confirmed[index - 1]
  const next = confirmed[index + 1]
  const source = evidence.source
  const response = evidence.location?.startsWith('나라장터 응답')
  const label = evidence.item === '예산' ? budgetLabel([evidence]) : showValue(evidence.item)
  const budget = evidence.fields.find(field => field.highlighted)?.value
  const value = evidence.item === '예산' && (typeof budget === 'number' || typeof budget === 'string')
    ? money(budget) : showValue(evidence.content)

  return <>
    <section className="hero">
      <div className="wrap hero-inner">
        <Breadcrumb eventId={signal.event_id} current={'근거 ' + (index + 1)} />
        <div className="badges">
          <span className={'badge ' + tone(signal.result)}>{signal.result}</span>
          <span className="badge line">근거 {index + 1}/{confirmed.length}</span>
        </div>
        <h1>{showValue(evidence.item)}{evidence.content && ' · ' + evidence.content}</h1>
        <p className="org">{showValue(signal.title, '제목 확인 필요')}</p>
      </div>
    </section>
    <div className="wrap evidence-layout">
      <section className="card transcript">
        <h2>{response ? label : '근거 문장'}</h2>
        {response ? <p className="found">{value}</p> : <blockquote>{showValue(evidence.quote)}</blockquote>}
        {evidence.location && <small>원문 위치 {evidence.location}</small>}
        <h3>원문에서 확인한 항목</h3>
        {evidence.fields.length ? <table className="field-table" aria-label="원문 항목"><tbody>
          {evidence.fields.map((field, index) => <tr key={index} className={field.highlighted ? 'highlighted' : undefined}>
            <th scope="row">{field.label}</th>
            <td>{field.label === '예산' && typeof field.value !== 'boolean' ? money(field.value)
              : typeof field.value === 'string' && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(field.value)
                ? showDate(field.value, true) : showValue(field.value)}</td>
          </tr>)}
        </tbody></table> : <p className="muted">표시할 원문 항목 없음</p>}
        {response && <details key={evidence.no}>
          <summary>원본 데이터 보기</summary>
          <code>{showValue(evidence.quote)}</code>
        </details>}
      </section>
      <aside className="evidence-side">
        <section className="card">
          <h2>{signal.result === '참고' ? '이 항목으로 확인한 것' : '판정에 준 영향'}</h2><p>{showValue(evidence.impact)}</p>
        </section>
        <section className="card">
          <h2>출처</h2>
          <Facts items={[
            ['문서', showValue(source?.title)], ['기관', showValue(source?.org)],
            ['발표일', showDate(source?.published_at)], ['번호', showValue(source?.number)],
          ]} />
          <Original url={source?.url} className="button outline" />
        </section>
      </aside>
      <nav className="evidence-nav" aria-label="근거 이동">
        {previous && <PageLink className="button outline" to={evidencePath(signal.event_id, previous.no)}>이전 근거</PageLink>}
        {next && <PageLink className="button outline" to={evidencePath(signal.event_id, next.no)}>다음 근거</PageLink>}
        <PageLink className="button dark" to={signalPath(signal.event_id)}>근거 목록으로</PageLink>
      </nav>
    </div>
  </>
}

