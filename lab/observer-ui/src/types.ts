export type Status = 'normal' | 'abnormal' | 'delayed' | 'unknown' | 'responding'
export type Resource = 'cpu' | 'memory' | 'disk'
export interface Device {
  id: string
  name: string
  os: string
  source: 'local' | 'sqlite' | 'mcp' | 'tunnel'
  reason_code: string
  checked_at: number | null
  last_success_at: number | null
  latency_ms: number | null
  previous_status?: Status
  previous_reason?: string
  status: Status
  cpu: number | null
  memory: number | null
  disk: number | null
  metrics: Record<Resource, {value:number|null;status:Status;reason:string;lastSeen:number;threshold:number;statusSince:number}>
  lastSeen: number | null
  reason: string
}
export interface Point { time: number; cpu: number | null; memory: number | null; disk: number | null }
export interface EventItem {
  id: number
  time: number
  deviceId: string
  deviceName: string
  status: Status
  message: string
  resource: Resource | 'availability'
  previousStatus: Status
  value: number | null
  threshold: number | null
  lastSeen: number | null
  startedAt: number | null
  recoveredAt: number | null
}
export interface OverviewData {
  devices: Device[]
  history: Point[]
  events: EventItem[]
  observer: {ok:boolean; configured:boolean; stale:boolean; storage_error:boolean; last_completed:number|null; last_saved:number|null}
  updated: number | null
  interval: number
}
export interface DetailData {
  snapshotTime: number
  device: Device
  history: Point[]
  events: EventItem[]
  processes: {pid: number; name: string; cpu: number | null; memory: number | null}[]
  logs: {time: number; level: string; message: string}[]
  performance: null | {
    calls: number; errors: number; duration: number; errorRate: number
    history: {time: number; calls: number; errors: number; duration: number}[]
  }
}
export const states: Record<Status, string> = {unknown:'미확인',responding:'응답 확인',normal:'정상', abnormal:'검사 실패', delayed:'관측 지연'}
export const stateIcon: Record<Status,string> = {unknown:'clock',responding:'radio',normal:'circle-check', abnormal:'alert', delayed:'clock'}
export const resources: Resource[] = ['cpu','memory','disk']
export const resourceNames: Record<Resource|'availability', string> = {availability:'가용성',cpu:'CPU', memory:'메모리', disk:'디스크'}
export const clock = (time:number, seconds = false) => new Date(time * 1000).toLocaleTimeString('ko-KR', {
  hour:'2-digit', minute:'2-digit', second:seconds ? '2-digit' : undefined, hour12:false,
})
export const environment = (d:Device) => d.source === 'local' ? '로컬 환경' : d.source.toUpperCase()
export type Page = 'overview' | 'events' | 'analysis' | 'device' | 'mcp'

const reasons:Record<string,string>={
  ready:'준비 검사 통과', health_only:'준비 여부 미확인', sqlite_read:'스키마 및 조회 확인',
  collected:'리소스 수집 완료', partial:'일부 리소스 미확인', missing:'DB 파일 없음',
  schema_mismatch:'관측 스키마 불일치', refused:'연결 거부', permission:'관측 권한 부족',
  sqlite_unavailable:'DB 접근 불가', not_checked:'검사 전', timeout:'검사 시간 초과',
  probe_error:'검사 실행 오류', stale:'갱신 기한 초과', clock_shift:'시계 변경 감지',
}
export const reasonText=(code:string)=>reasons[code]??code.replace(/^http_/,'HTTP ')
export const evidence=(d:Device)=>reasonText(d.reason_code)+(d.previous_status?
  ` · 이전 ${states[d.previous_status]} (${reasonText(d.previous_reason!)})`:'')
export const timestamp=(t:number|null)=>t==null?'—':new Date(t*1000).toLocaleString('ko-KR',{
  month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false,
})
