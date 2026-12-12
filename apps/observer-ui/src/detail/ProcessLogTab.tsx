import type { DetailData } from '../types'
import { fmtTime, fmtPct } from './utils'

interface ProcessTabProps {
  processes: DetailData['processes']
  loading?: boolean
}

export function ProcessTab({ processes, loading }: ProcessTabProps) {
  if (loading && processes.length === 0) {
    return (
      <div className="detail-chart-loading">
        <span className="detail-spinner" />
        프로세스 목록을 불러오는 중…
      </div>
    )
  }
  if (processes.length === 0) {
    return <div className="detail-table-empty">조회된 프로세스가 없습니다</div>
  }

  return (
    <div className="detail-table-wrap">
      <table className="detail-table" aria-label="프로세스 목록">
        <thead>
          <tr>
            <th>PID</th>
            <th>프로세스 이름</th>
            <th className="num">CPU</th>
            <th className="num">메모리</th>
          </tr>
        </thead>
        <tbody>
          {processes.map(p => (
            <tr key={p.pid}>
              <td className="pid">{p.pid}</td>
              <td>{p.name}</td>
              <td className="num">
                {p.cpu != null
                  ? <span style={{ color: p.cpu > 80 ? 'var(--color-abnormal)' : p.cpu > 60 ? 'var(--color-delayed)' : 'var(--color-muted)' }}>
                      {fmtPct(p.cpu)}
                    </span>
                  : <span style={{ color: 'var(--color-muted)' }}>—</span>
                }
              </td>
              <td className="num">
                {p.memory != null
                  ? <span style={{ color: p.memory > 80 ? 'var(--color-abnormal)' : p.memory > 60 ? 'var(--color-delayed)' : 'var(--color-muted)' }}>
                      {fmtPct(p.memory)}
                    </span>
                  : <span style={{ color: 'var(--color-muted)' }}>—</span>
                }
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

interface LogTabProps {
  logs: DetailData['logs']
  loading?: boolean
}

const LEVEL_ORDER = ['ERROR', 'WARN', 'INFO', 'DEBUG']

export function LogTab({ logs, loading }: LogTabProps) {
  if (loading && logs.length === 0) {
    return (
      <div className="detail-chart-loading">
        <span className="detail-spinner" />
        로그를 불러오는 중…
      </div>
    )
  }
  if (logs.length === 0) {
    return <div className="detail-table-empty">조회된 로그가 없습니다</div>
  }

  const sorted = [...logs].sort((a, b) => b.time - a.time)

  return (
    <div className="detail-log-list" role="log" aria-label="시스템 로그">
      {sorted.map((l, i) => {
        const lvl = l.level?.toUpperCase() ?? 'INFO'
        return (
          <div key={i} className="detail-log-row">
            <span className="detail-log-time">{fmtTime(l.time)}</span>
            <span className={`detail-log-level detail-log-level--${lvl}`}>{lvl}</span>
            <span className="detail-log-msg">{l.message}</span>
          </div>
        )
      })}
    </div>
  )
}
