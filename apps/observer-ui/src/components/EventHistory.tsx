import { useCallback,useEffect,useRef,useState } from 'react'
import { Badge,PageIntro } from './Chrome'
import { Select,SearchBox } from './DeviceTable'
import { Icon } from './Icon'
import { Evidence } from './Evidence'
import { read } from '../lib/observations'
import { clock,reasonText,states,type EventItem,type Device } from '../types'
export default function EventHistory({devices,updated,onDevice}:{
  devices:Device[];updated:number;onDevice:(id:string)=>void
}) {
  const [device,setDevice]=useState('all')
  const [status,setStatus]=useState('all')
  const [query,setQuery]=useState('')
  const [limit,setLimit]=useState(40)
  const [records,setRecords]=useState<EventItem[]>([])
  const [loading,setLoading]=useState(true)
  const [error,setError]=useState(false)
  const [more,setMore]=useState(false)
  const [retry,setRetry]=useState(0)
  const [expanded,setExpanded]=useState<number|null>(null)
  const sentinel=useRef<HTMLDivElement>(null)
  useEffect(()=>{
    const c=new AbortController()
    const load=async()=>{
      const result:EventItem[]=[]
      try {
        for(let offset=0;offset<limit;offset+=40){
          const rows=await read<EventItem[]>(`events?limit=40&offset=${offset}${device==='all'?'':`&device=${device}`}`,c.signal)
          result.push(...rows)
          if(rows.length<40)break
        }
        if(!c.signal.aborted){setRecords(result);setMore(result.length>=limit);setError(false)}
      }catch{if(!c.signal.aborted)setError(true)}finally{if(!c.signal.aborted)setLoading(false)}
    }
    load();return ()=>c.abort()
  },[device,limit,updated,retry])
  useEffect(()=>{
    if(!sentinel.current||!more||loading||error)return
    const observer=new IntersectionObserver(entries=>{if(entries[0].isIntersecting){setLoading(true);setLimit(p=>p+40)}},
      {rootMargin:'20px'})
    observer.observe(sentinel.current);return ()=>observer.disconnect()
  },[more,loading,error,limit])
  const rows=records.filter(e=>(status==='all'||status===e.status)&&
    `${e.deviceName} ${reasonText(e.message)}`.toLowerCase().includes(query.toLowerCase()))
  return <><PageIntro eyebrow="EVENT HISTORY" title="이벤트 이력" subtitle="장비의 상태 전환과 장애·복구 기록을 시간순으로 확인하세요."/>
    <section className="panel history-panel"><div className="table-toolbar"><h2><Icon name="history"/>상태 변화 기록</h2>
      <div className="table-filters"><SearchBox value={query} onChange={setQuery} placeholder="이력 검색..."/>
        <Select label="이력 장비 필터" value={device} onChange={v=>{setRecords([]);setLoading(true);setDevice(v);setLimit(40)}}
          options={[{value:'all',label:'전체 장비'},...devices.map(d=>({value:d.id,label:d.name}))]}/>
        <Select label="이력 상태 필터" value={status} onChange={setStatus}
          options={[{value:'all',label:'전체 상태'},...Object.entries(states).map(([value,label])=>({value,label}))]}/></div>
    </div><div className="history-records">{rows.map(e=><article className={`history-record ${expanded===e.id?'expanded':''}`} key={e.id}>
      <button onClick={()=>setExpanded(expanded===e.id?null:e.id)} aria-expanded={expanded===e.id}>
        <time>{new Date(e.time*1000).toLocaleDateString('ko-KR',{month:'short',day:'numeric'})} <b>{clock(e.time,true)}</b></time>
        <Badge status={e.status}/><strong>{e.deviceName}</strong><span className="history-message">{reasonText(e.message)}</span>
        <Icon name="down" size={13}/></button>
      {expanded===e.id && <div className="event-evidence"><Evidence event={e}/>
        <button className="subtle-button" onClick={()=>onDevice(e.deviceId)}>장비 상세 <Icon name="arrow" size={14}/></button></div>}
    </article>)}</div>
    {error?<div className="empty">기록을 불러오지 못했습니다. <button className="subtle-button" onClick={()=>setRetry(x=>x+1)}>다시 시도</button></div>:
      !rows.length&&!loading?<div className="empty">조건에 맞는 이력이 없습니다.</div>:null}
    <div className="history-end" ref={sentinel}>{loading?'기록을 불러오는 중…':more?
      <button className="text-button" onClick={()=>{setLoading(true);setLimit(n=>n+40)}}>이전 기록 더 보기</button>:
      `${rows.length}개의 상태 변화 기록`}</div></section></>
}
