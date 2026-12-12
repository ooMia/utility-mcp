export type Status = 'normal' | 'abnormal' | 'delayed'
export type Resource = 'cpu' | 'memory' | 'disk'
export interface Device {
  id: string
  name: string
  os: string
  source: 'local' | 'simulated'
  status: Status
  cpu: number | null
  memory: number | null
  disk: number | null
  metrics: Record<Resource, {value:number|null;status:Status;reason:string;lastSeen:number;threshold:number;statusSince:number}>
  lastSeen: number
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
  resource: Resource
  previousStatus: Status
  value: number | null
  threshold: number
  lastSeen: number
  startedAt: number | null
  recoveredAt: number | null
}
export interface OverviewData {
  devices: Device[]
  history: Point[]
  events: EventItem[]
  updated: number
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
export const states: Record<Status, string> = {normal:'정상', abnormal:'비정상', delayed:'관측 지연'}
export const stateIcon: Record<Status,string> = {normal:'circle-check', abnormal:'alert', delayed:'clock'}
export const resources: Resource[] = ['cpu','memory','disk']
export const resourceNames: Record<Resource, string> = {cpu:'CPU', memory:'메모리', disk:'디스크'}
export const clock = (time:number, seconds = false) => new Date(time * 1000).toLocaleTimeString('ko-KR', {
  hour:'2-digit', minute:'2-digit', second:seconds ? '2-digit' : undefined, hour12:false,
})
export const environment = (d:Device) => d.source === 'local' ? '로컬 환경' : d.os
export type Page = 'overview' | 'events' | 'analysis' | 'device' | 'mcp'
