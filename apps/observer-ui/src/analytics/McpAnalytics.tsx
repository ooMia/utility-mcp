import { useEffect, useRef, useState } from 'react'
import { PageIntro } from '../components/Chrome'
import { read } from '../lib/observations'

type Metric = { samples: number; min: number; max: number; p50: number; p95: number }
type UsageRow = {
  endpoint: string | null
  tid: string | null
  calls: number
  success: number
  error: number
  incomplete: number
  metrics: Partial<Record<'duration_ns' | 'request_bytes' | 'response_bytes', Metric>>
}
type Report = {
  source: 'utility-mcp'
  provenance: { scope: string; schema_version: number; rule: string }
  total: UsageRow | null
  endpoints: UsageRow[]
  tids: UsageRow[]
  truncated: { endpoints: boolean; tids: boolean }
}
type UsageResponse = { status: 'disabled' | 'available'; data: Report | null }

const count = (value: number) => value.toLocaleString('ko-KR')
const ms = (value: number | undefined) => value == null ? '—' : (value / 1e6).toFixed(3) + ' ms'
const rate = (row: UsageRow) => {
  const completed = row.success + row.error
  return completed ? (row.error / completed * 100).toFixed(2) + '%' : '—'
}

function UsageTable({ title, rows, tids, truncated }: {
  title: string; rows: UsageRow[]; tids?: boolean; truncated: boolean
}) {
  return <section className="panel">
    <div className="panel-heading"><h2>{title}</h2></div>
    {truncated && <p>호출량 상위 100개만 표시합니다.</p>}
    {rows.length === 0 ? <div className="empty">기록 없음</div> :
      <div style={{ overflowX: 'auto', padding: '0 16px 16px' }}>
        <table style={{ width: '100%', textAlign: 'left', borderSpacing: '8px' }}>
          <thead><tr><th>Endpoint</th>{tids && <th>TID</th>}<th>호출</th><th>성공</th>
            <th>오류</th><th>미완료</th><th>오류율</th><th>p50</th><th>p95</th></tr></thead>
          <tbody>{rows.map(row => <tr key={JSON.stringify([row.endpoint, row.tid])}>
            <td>{row.endpoint ?? '—'}</td>{tids && <td>{row.tid ?? '—'}</td>}
            <td>{count(row.calls)}</td><td>{count(row.success)}</td><td>{count(row.error)}</td>
            <td>{count(row.incomplete)}</td><td>{rate(row)}</td>
            <td>{ms(row.metrics.duration_ns?.p50)}</td><td>{ms(row.metrics.duration_ns?.p95)}</td>
          </tr>)}</tbody>
        </table>
      </div>}
  </section>
}

export default function McpAnalytics() {
  const [result, setResult] = useState<UsageResponse | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(false)
  const active = useRef<AbortController | null>(null)
  useEffect(() => {
    const timer = window.setTimeout(refresh, 0)
    return () => { clearTimeout(timer); active.current?.abort(); active.current = null }
  }, [])
  async function refresh() {
    if (active.current) return
    const controller = new AbortController()
    active.current = controller
    setBusy(true)
    setError(false)
    try {
      const next = await read<UsageResponse>('mcp/usage', controller.signal)
      if (!controller.signal.aborted) setResult(next)
    } catch {
      if (!controller.signal.aborted) setError(true)
    } finally {
      if (!controller.signal.aborted) {
        active.current = null
        setBusy(false)
      }
    }
  }
  const report = result?.data
  const total = report?.total
  return <>
    <PageIntro eyebrow="MCP ANALYTICS" title="MCP 호출 분석" subtitle="기록된 실제 호출의 집계입니다. 호출 수는 가용성 판정에 사용하지 않습니다.">
      <button className="subtle-button" onClick={refresh} disabled={busy}>{busy ? '조회 중…' : '통계 조회'}</button>
    </PageIntro>
    {error && <div className="error-banner">{report ? '조회 실패 · 이전 결과 표시' : '호출 통계를 조회하지 못했습니다.'}</div>}
    {!result && !error && <div className="empty">통계를 조회하고 있습니다.</div>}
    {result?.status === 'disabled' && <div className="empty">MCP 관측 데이터 소스가 설정되지 않았습니다.</div>}
    {report && <>
      <p>스키마 v{report.provenance.schema_version} · 범위: {report.provenance.scope} · {report.provenance.rule}</p>
      {total ? <div className="resource-summary">
        <section className="panel resource-choice"><span>기록된 호출</span><strong>{count(total.calls)}</strong><p>미완료 {count(total.incomplete)}</p></section>
        <section className="panel resource-choice"><span>오류율</span><strong>{rate(total)}</strong><p>응답이 기록된 호출 기준</p></section>
        <section className="panel resource-choice"><span>지연 p50 / p95</span><strong>{ms(total.metrics.duration_ns?.p50)} / {ms(total.metrics.duration_ns?.p95)}</strong><p>커밋된 지연 표본</p></section>
      </div> : <div className="empty">선택된 범위에 기록된 호출이 없습니다.</div>}
      <UsageTable title="Endpoint별 호출" rows={report.endpoints} truncated={report.truncated.endpoints}/>
      <UsageTable title="Endpoint × TID별 호출" rows={report.tids} tids truncated={report.truncated.tids}/>
    </>}
  </>
}
