import { clock, reasonText, resourceNames, states, type EventItem } from '../types'
export function Evidence({event:e}:{event:EventItem}) {
  const elapsed=e.lastSeen?Math.max(0,e.time-e.lastSeen):null
  const reason=e.resource==='availability'?reasonText(e.message):e.status==='delayed'
    ? elapsed===null?'성공 관측값이 없습니다.':`마지막 성공 후 ${elapsed}초 경과 · 지연 기준 180초 초과`
    : `${resourceNames[e.resource]} ${e.value==null?'미관측':`${e.value.toFixed(1)}%`} · 정상 기준 ${e.threshold}% 이하`
  return <div className="evidence-inner"><small>상태 판정 근거</small><p>{reason}</p>
    <dl><div><dt>상태 전환</dt><dd>{states[e.previousStatus]} → {states[e.status]}</dd></div>
      <div><dt>전환 시각</dt><dd>{new Date(e.time*1000).toLocaleString('ko-KR',{hour12:false})}</dd></div>
      <div><dt>마지막 성공</dt><dd>{e.lastSeen?clock(e.lastSeen,true):'관측 전'}</dd></div>
      {e.startedAt!=null && <div><dt>이전 상태 시작</dt><dd>{clock(e.startedAt,true)}</dd></div>}
      {e.recoveredAt!=null && <div><dt>복구 시각</dt><dd>{clock(e.recoveredAt,true)}</dd></div>}
    </dl></div>
}
export function groupedEvents(events:EventItem[]):EventItem[] {
  // A complete sampling gap creates one event per resource; present one device incident in the timeline.
  const result:EventItem[]=[]
  const seen=new Map<string,number>()
  for(const e of events){
    const key=`${e.resource==='availability'?e.id:'metric'}/${e.deviceId}/${e.time}/${e.status}`
    if(seen.has(key)){
      const at=seen.get(key)!
      result[at]={...result[at],message:e.status==='delayed'?'장비 관측 데이터 수집 지연':
        e.status==='normal'?'장비 관측 데이터 수집 재개':result[at].message}
    } else {seen.set(key,result.length);result.push(e)}
  }
  return result
}
