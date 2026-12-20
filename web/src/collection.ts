import { useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router'
import { ApiError, request, runsUrl, showDate, type Items, type Run, type Scope } from './api'

type Collection = {
  scope: Scope
  baseline: Set<number> | undefined
  ids?: number[]
  runs?: Run[]
  error?: string
  pollError?: string
}

const errorText = (error: unknown) => error instanceof Error ? error.message : '서버 요청에 실패했습니다.'

export function useCollection() {
  const [params, setParams] = useSearchParams()
  const [collection, setCollection] = useState<Collection>()
  const running = useRef(false)
  const [revision, setRevision] = useState(0)

  async function start(scope: Scope, eventIds: number[] | undefined) {
    if (running.current) return
    running.current = true
    const pending = { scope, baseline: eventIds && new Set(eventIds) }
    setCollection(pending)
    try {
      const { run_ids } = await request<{ run_ids: number[] }>('/api/collection-runs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(scope),
      })
      if (!run_ids?.length) throw new Error('서버가 수집 실행 번호를 반환하지 않았습니다.')
      setCollection({ ...pending, ids: run_ids })
    } catch (error) {
      running.current = false
      const label = error instanceof ApiError
        && error.status === 409 ? '이미 수집 중입니다.'
        : undefined
      setCollection({ ...pending, error: [...new Set([label, errorText(error)].filter(Boolean))].join(' ') })
    }
  }

  useEffect(() => {
    if (!collection?.ids || collection.runs || collection.pollError) return
    const { ids, scope } = collection
    const controller = new AbortController()
    let timer = setTimeout(poll, 2000)

    async function poll() {
      try {
        const { items } = await request<Items<Run>>(runsUrl, { signal: controller.signal })
        if (controller.signal.aborted) return
        const runs = ids.map(id => items.find(run => run.id === id))
        if (!runs.every((run): run is Run => Boolean(run && run.status !== '실행 중'))) {
          timer = setTimeout(poll, 2000)
          return
        }
        const finish = runs.find(run => run.status !== '실패')?.finished_at
        const asOf = scope.mode === '현재' && finish ? showDate(finish) : scope.as_of
        if (asOf !== scope.as_of && params.get('mode') === scope.mode && params.get('as_of') === scope.as_of) {
          setParams({ ...scope, as_of: asOf }, { replace: true })
        }
        running.current = false
        setRevision(value => value + 1)
        setCollection(value => value && { ...value, scope: { ...scope, as_of: asOf }, runs })
      } catch (error) {
        if (!controller.signal.aborted) {
          setCollection(value => value && { ...value, pollError: errorText(error) })
        }
      }
    }

    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [collection, params, setParams])

  return {
    collection, revision, start,
    busy: Boolean(collection && !collection.error && !collection.runs),
    retry: () => setCollection(value => value && { ...value, pollError: undefined }),
  }
}

export function RunCounts({ runs }: { runs: Run[] }) {
  const counts = [
    ['신규', 'new_count'], ['변경', 'changed_count'], ['중복', 'duplicate_count'], ['실패', 'failed_count'],
  ] as const
  return counts.map(([label, field]) => label + ' ' + runs.reduce((sum, run) => sum + run[field], 0) + '건').join(' · ')
}

