import { useEffect,useState } from 'react'
import type { EventItem } from '../types'
import { reasonText,clock,resourceNames } from '../types'
import { Badge } from '../components/Chrome'
import { Icon } from '../components/Icon'
import { Evidence } from '../components/Evidence'
import { read } from '../lib/observations'
export default function EventsTab({device,updated}:{device:string;updated:number}){
  const [page,setPage]=useState(0)
  const [events,setEvents]=useState<EventItem[]>([])
  const [expanded,setExpanded]=useState<number|null>(null)
  const [more,setMore]=useState(false)
  const [error,setError]=useState(false)
  const [retry,setRetry]=useState(0)
  const size=8
  useEffect(()=>{
    const c=new AbortController()
    read<EventItem[]>(`events?device=${device}&limit=${size+1}&offset=${page*size}`,c.signal)
      .then(rows=>{setEvents(rows.slice(0,size));setMore(rows.length>size);setError(false)})
      .catch(()=>{if(!c.signal.aborted)setError(true)})
    return ()=>c.abort()
  },[device,page,updated,retry])
  return <div>{events.map(e=><article className="detail-transition" key={e.id}>
    <button onClick={()=>setExpanded(expanded===e.id?null:e.id)} aria-expanded={expanded===e.id}>
      <Badge status={e.status}/><b>{resourceNames[e.resource]}</b><span>{reasonText(e.message)}</span>
      <time>{new Date(e.time*1000).toLocaleDateString('ko-KR',{month:'numeric',day:'numeric'})} {clock(e.time,true)}</time>
      <Icon name="down" size={12}/></button>
    {e.id===expanded&&<div className="event-evidence"><Evidence event={e}/></div>}</article>)}
    {error?<div className="empty">이력을 불러오지 못했습니다. <button className="subtle-button"
      onClick={()=>setRetry(n=>n+1)}>다시 시도</button></div>:!events.length?<div className="empty">기록된 상태 전환이 없습니다.</div>:null}
    {(page>0||more)&&<div className="detail-pagination"><button disabled={page===0} onClick={()=>setPage(p=>p-1)}>
      이전</button><span>{page+1} 페이지</span><button disabled={!more} onClick={()=>setPage(p=>p+1)}>다음</button></div>}
  </div>
}
