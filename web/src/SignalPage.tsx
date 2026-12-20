import { Fragment } from 'react'
import { useParams } from 'react-router'
import { httpUrl, money, showDate, showValue, useRequest, type Evidence, type SignalDetail } from './api'
import { Breadcrumb, Deadline, Facts, Loading, Notice, Original, PageLink, TextList, tone } from './ui'

const signs = [
  ['＋', '가능성을 높이는 근거'],
  ['－', '가능성을 낮추는 근거'],
  ['？', '확인이 필요한 근거'],
] as const

function signOf(evidence: Evidence) {
  const sign = evidence.sign?.normalize('NFKC')
  return sign === '+' ? '＋' : sign === '-' || sign === '−' ? '－' : '？'
}

function interpretationLines(sign: string, evidence: Evidence[]) {
  if (sign === '？') return evidence.map(item => showValue(item.item))
  const demand = evidence.find(item => item.item === '수요기관' && item.content)
  const buyer = demand && evidence.find(item => item.item === '발주기관' && item.content === demand.content)
  return evidence.filter(item => item !== buyer).map(item => {
    const label = buyer && item === demand ? '수요·발주기관' : showValue(item.item)
    return item.content ? label + ': ' + item.content : label
  })
}

const signalPath = (id: number) => '/signals/' + id
const evidencePath = (id: number, no: number) => signalPath(id) + '/evidence/' + no

export default function SignalPage({ query, revision }: { query: string; revision: number }) {
  const { id, no } = useParams()
  const { data, error, retry } = useRequest<SignalDetail>('/api/signals/' + encodeURIComponent(id ?? '') + query, revision)
  if (error || !data) return <div className="wrap page">
    <Breadcrumb current={no ? '근거 상세' : '시그널 상세'} />
    {error ? <Notice message={error.message} retry={retry} /> : <Loading />}
  </div>
  const confirmed = data.evidence.filter(item => signOf(item) !== '？')
  if (no === undefined) return <Detail signal={data} confirmed={confirmed} />
  const index = confirmed.findIndex(item => String(item.no) === no)
  if (index >= 0) return <EvidencePage signal={data} confirmed={confirmed} index={index} />
  const exists = data.evidence.some(item => String(item.no) === no)
  return <div className="wrap page">
    <Breadcrumb eventId={data.event_id} current="근거 상세" />
    <Notice message={exists ? '원문에서 확인되지 않은 항목입니다.' : '이 근거를 찾을 수 없습니다.'} />
  </div>
}

function Detail({ signal, confirmed }: { signal: SignalDetail; confirmed: Evidence[] }) {
  const org = signal.organizations
  const reasons = signs.map(([sign, label]) => ({
    sign,
    label,
    evidence: signal.evidence.filter(item => signOf(item) === sign),
  })).filter(group => group.evidence.length > 0)
  const news = signal.kind === '사업' || signal.kind === '정책'
  return <>
    <section className={'hero ' + tone(signal.result)}>
      <div className="wrap hero-inner">
        <Breadcrumb current="시그널 상세" />
        <div className="hero-lead">
          <div>
            <div className="badges"><span className="badge">{signal.result}</span>
              {signal.direction === '감소' && <span className="badge">수요 감소</span>}
              {signal.ai_failed && <span className="badge">AI 분석 실패</span>}</div>
            <h1>{showValue(signal.title, '제목 확인 필요')}</h1>
            <p>{[signal.category, signal.stage, signal.org_name, signal.region].filter(Boolean).join(' · ')}</p>
          </div>
          <Original url={signal.source_url} className="button white" />
        </div>
        <Facts items={[
          ['발주기관', showValue(org?.buyer)], ['수요기관', showValue(org?.demand)], ['사용 시설', showValue(org?.facility)],
          ['마감', <Deadline value={signal.deadline} />], ['예산', money(signal.budget)],
          ['발표일', showDate(signal.published_at)], ['출처', showValue(signal.source_name)],
        ]} />
      </div>
    </section>
    <div className="wrap detail-layout">
      <div className="detail-main">
        <section>
          <h2>어떤 시그널인가요?</h2>
          <p className="summary">{showValue(signal.summary)}</p>
        </section>
        <section>
          <h2 className="marked blue-mark">영업 관점의 해석</h2>
          <div className="interpretation">
            <p>{showValue(signal.reason)}</p>
            {reasons.length > 0 && <div className="sign-grid">
              {reasons.map(({ sign, label, evidence }) => <div key={sign} data-sign={sign}>
                <h3>{sign} {label}</h3>
                <ul>{interpretationLines(sign, evidence).map((line, index) => <li key={index}>{line}</li>)}</ul>
              </div>)}
            </div>}
          </div>
        </section>
        <section>
          <h2 className="marked">원문에서 확인한 근거 {confirmed.length}개</h2>
          {confirmed.length ? <ol className="evidence-list">{confirmed.map((item, index) => <li key={item.no}>
            <PageLink to={evidencePath(signal.event_id, item.no)}>
              <span className="evidence-number">{index + 1}</span>
              <span><strong>{signOf(item)} {showValue(item.item)}{item.content && ' · ' + item.content}</strong>
                <small>{showValue(item.source?.title)} · {showDate(item.source?.published_at)}</small></span>
              <span className="arrow" aria-hidden="true">→</span>
            </PageLink>
          </li>)}</ol> : <p>근거 없음</p>}
        </section>
        <section>
          <h2>같은 기관의 구매 이력</h2>
          {signal.purchase_history.length ? <div className="table-region"><table className="responsive-table">
            <thead><tr><th scope="col">제목</th><th scope="col">날짜</th><th scope="col">금액</th><th scope="col">출처</th></tr></thead>
            <tbody>{signal.purchase_history.map((entry, index) => <tr key={index}>
              <td data-label="제목">{showValue(entry.title)}</td><td data-label="날짜">{showDate(entry.date)}</td>
              <td data-label="금액">{money(entry.amount)}</td><td data-label="출처"><Original url={entry.url} /></td>
            </tr>)}</tbody>
          </table></div> : <p>수집한 자료에서 찾은 구매 이력이 없습니다</p>}
        </section>
        <section>
          <h2>비슷한 사례</h2>
          {signal.similar_cases.length ? <ul className="case-list">{signal.similar_cases.map(entry => <li key={entry.event_id}>
            <h3>{showValue(entry.org)} · {showDate(entry.date)}</h3>
            <Facts items={[
              ['구분', showValue(entry.kind)], ['금액', money(entry.amount)], ['결과', showValue(entry.outcome)],
              ['공통점', showValue(entry.common)], ['차이점', showValue(entry.difference)], ['출처', <Original url={entry.url} />],
            ]} />
          </li>)}</ul> : <p>비슷한 사례 없음</p>}
        </section>
      </div>
      <aside className="detail-side">
        <section className="panel next">
          <h2>다음 조치</h2>
          <TextList items={signal.next_actions} empty="다음 조치 확인 필요" ordered />
        </section>
        <section className="panel needs">
          <h2>확인 필요</h2>
          <TextList items={signal.missing} empty="서버가 제공한 확인 항목 없음" />
        </section>
        <section className="panel">
          <h2>{news ? '관련 소식' : '구매 단계'}</h2>
          {signal.stages.length ? <ol className="stages">
            {signal.stages.map((stage, index) => <li key={index} className={stage.link_status === '후보' ? 'candidate' : undefined}>
              <strong>{news ? stage.title || stage.kind : stage.kind}</strong>
              {stage.link_status === '후보' && <span className="badge reference">
                {news ? '같은 건일 수 있는 자료' : '같은 구매일 수 있음'}
              </span>}
              <small>{showDate(stage.occurred_at, stage.time_known)}{!stage.time_known && ' · 시각 미확인'}</small>
              {stage.number && <small>{stage.number}</small>}
              {stage.link_basis && <p>{stage.link_basis}</p>}
              <Original url={stage.url} />
            </li>)}
          </ol> : <p>{news ? '확인된 관련 소식 없음' : '확인된 구매 단계 없음'}</p>}
        </section>
        <section className="panel">
          <h2>관련 제품</h2>
          {signal.products.length ? <ul className="products">{signal.products.map(product => {
            const image = product.image_url && /^\/products\/\d+\.png$/.test(product.image_url) ? product.image_url : null
            const matched = [product.matched].flat().filter((item): item is string => Boolean(item))
            const unknown = [product.unknown].flat().filter(Boolean)
            return <li key={product.id}>
              {image && <img src={image} alt="" onError={event => { event.currentTarget.hidden = true }} />}
              <div><h3>{product.name}</h3>
                {product.category && <p>{product.category}</p>}
                {matched.length > 0 && <>
                  <p>일치 항목</p>
                  <ul className="product-matches">{matched.map(item => {
                    const bands = item.startsWith('주파수 ') ? item.split('·') : []
                    return <li key={item}>{bands.length > 1 ? bands.map((band, index) => <Fragment key={index}>
                      <span className="frequency-band">{band}{index < bands.length - 1 && '·'}</span>
                      {index < bands.length - 1 && <wbr />}
                    </Fragment>) : item}</li>
                  })}</ul>
                </>}
                {unknown.length > 0 && <p>확인 필요 {showValue(product.unknown)}</p>}
                {httpUrl(product.url) && <Original url={product.url}>제품 정보</Original>}
              </div>
            </li>
          })}</ul> : <p>{confirmed.some(item => ['측정방식', '측정부위', '주파수', '요구기능', '규격', '특정제품명'].includes(item.item || ''))
            ? '원문의 규격으로 추천할 제품을 찾지 못했습니다. 필수 사양에 맞는 모델을 확인하세요.'
            : '원문에 장비 규격이 없어 제품을 추천하기 어렵습니다. 필요한 측정 항목과 장비의 필수 기능을 확인하세요.'}</p>}
        </section>
      </aside>
    </div>
  </>
}

function EvidencePage({ signal, confirmed, index }: { signal: SignalDetail; confirmed: Evidence[]; index: number }) {
  const evidence = confirmed[index]
  const previous = confirmed[index - 1]
  const next = confirmed[index + 1]
  const source = evidence.source
  return <>
    <section className={'hero ' + tone(signal.result)}>
      <div className="wrap hero-inner evidence-hero">
        <Breadcrumb eventId={signal.event_id} current={'근거 ' + (index + 1)} />
        <p>{showValue(signal.title, '제목 확인 필요')} · 근거 {index + 1}/{confirmed.length}</p>
        <h1>{showValue(evidence.item)}{evidence.content && ' · ' + evidence.content}</h1>
      </div>
    </section>
    <div className="wrap evidence-layout">
      <section className="transcript">
        <div className="transcript-head">
          <span className="badge dark">원문</span>
          <h2>{showValue(source?.title)}</h2>
        </div>
        <div className="quotation">
          <h3>근거 문장</h3>
          <blockquote>{showValue(evidence.quote)}</blockquote>
          {evidence.location && <small>원문 위치 {evidence.location}</small>}
        </div>
        {evidence.fields.length ? <table className="field-table" aria-label="원문 항목"><tbody>
          {evidence.fields.map((field, index) => <tr key={index} className={field.highlighted ? 'highlighted' : undefined}>
            <th scope="row">{field.label}</th>
            <td>{field.label === '예산' && typeof field.value !== 'boolean' ? money(field.value)
              : typeof field.value === 'string' && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(field.value)
                ? showDate(field.value, true) : showValue(field.value)}</td>
          </tr>)}
        </tbody></table> : <p className="quotation">표시할 원문 항목 없음</p>}
      </section>
      <aside className="evidence-side">
        <section className="panel impact">
          <h2>판정에 준 영향</h2><p>{showValue(evidence.impact)}</p>
        </section>
        <section className="panel">
          <h2>출처</h2>
          <Facts items={[
            ['기관', showValue(source?.org)], ['발표일', showDate(source?.published_at)], ['번호', showValue(source?.number)],
          ]} />
          <Original url={source?.url} className="button primary" />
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

