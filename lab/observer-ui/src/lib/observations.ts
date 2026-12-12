import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api'
import type { OverviewData } from '../types'
export async function read<T>(path:string,signal?:AbortSignal):Promise<T> {
  const response = await api(path, {signal:AbortSignal.any([AbortSignal.timeout(12000),...(signal?[signal]:[])])})
  if (!response.ok) throw new Error('관측 데이터를 불러오지 못했습니다.')
  const data = await response.json() as T
  signal?.throwIfAborted()
  return data
}
export function useOverview() {
  const [data,setData] = useState<OverviewData | null>(null)
  const [error,setError] = useState(false)
  const [busy,setBusy] = useState(false)
  const active = useRef<AbortController|null>(null)
  const refresh = useCallback(async () => {
    active.current?.abort()
    const request = new AbortController()
    active.current = request
    setBusy(true)
    try {
      const next = await read<OverviewData>('overview',request.signal)
      if (!next.observer || !Array.isArray(next.devices) || !Array.isArray(next.history)) throw new Error()
      if (!request.signal.aborted) {setData(next);setError(false)}
    } catch {if (!request.signal.aborted) setError(true)}
    finally {if (active.current===request) {active.current=null;setBusy(false)}}
  },[])
  useEffect(() => {
    refresh()
    const timer = window.setInterval(()=>{if (!active.current) refresh()},5000)
    return () => {clearInterval(timer);active.current?.abort()}
  },[refresh])
  return {data,error,busy,refresh}
}
