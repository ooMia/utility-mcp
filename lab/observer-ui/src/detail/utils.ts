export function fmtTime(unix: number): string {
  const d = new Date(unix * 1000)
  return d.toLocaleString('ko-KR', {
    month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit',
    hour12: false,
  })
}

export function fmtTimeShort(unix: number): string {
  const d = new Date(unix * 1000)
  return d.toLocaleString('ko-KR', {
    hour: '2-digit', minute: '2-digit',
    hour12: false,
  })
}

export function fmtDate(unix: number): string {
  const d = new Date(unix * 1000)
  return d.toLocaleString('ko-KR', {
    month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit',
    hour12: false,
  })
}

export function relTime(unix: number): string {
  const diff = Math.floor(Date.now() / 1000) - unix
  if (diff < 60) return `${diff}초 전`
  if (diff < 3600) return `${Math.floor(diff / 60)}분 전`
  if (diff < 86400) return `${Math.floor(diff / 3600)}시간 전`
  return `${Math.floor(diff / 86400)}일 전`
}

export function fmtPct(v: number | null | undefined): string {
  if (v == null) return '—'
  return v.toFixed(1) + '%'
}

export function fmtMs(v: number): string {
  if (v < 1000) return v.toFixed(0) + 'ms'
  return (v / 1000).toFixed(2) + 's'
}

export function statusLabel(s: string): string {
  if (s === 'normal') return '정상'
  if (s === 'abnormal') return '비정상'
  if (s === 'delayed') return '관측 지연'
  return s
}

export function resourceLabel(r: string): string {
  if (r === 'cpu') return 'CPU'
  if (r === 'memory') return '메모리'
  if (r === 'disk') return '디스크'
  return r.toUpperCase()
}

export function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v))
}
