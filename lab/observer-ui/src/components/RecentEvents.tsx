import { Icon } from './Icon'
import { groupedEvents } from './Evidence'
import { reasonText,clock, stateIcon, type EventItem } from '../types'
export default function RecentEvents({events,onAll,onDevice}:{
  events:EventItem[];onAll:()=>void;onDevice:(id:string)=>void
}) {
  return <section className="panel recent-panel"><div className="panel-heading">
    <h2><Icon name="history" size={18}/>최근 상태 변화</h2>
    <button className="text-button" onClick={onAll}>전체 보기 <Icon name="chevron" size={12}/></button>
  </div><div className="event-timeline">{groupedEvents(events).slice(0,4).map(e=><button className="event-mini" key={e.id}
    onClick={()=>onDevice(e.deviceId)} title={`${e.deviceName} 상세: ${reasonText(e.message)}`}>
    <span className={`timeline-icon ${e.status}`}><Icon name={stateIcon[e.status]} size={15}/></span>
    <span className="mini-content"><span className="mini-top"><b>{e.deviceName}</b><time>{clock(e.time,true)}</time></span>
      <span className="mini-message">{reasonText(e.message)}</span></span>
  </button>)}{events.length===0 && <div className="empty">기록된 상태 변화가 없습니다.</div>}</div></section>
}
