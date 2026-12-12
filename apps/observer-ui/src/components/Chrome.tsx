import { useEffect, useRef, useState } from 'react'
import { Icon } from './Icon'
import { groupedEvents } from './Evidence'
import { reasonText,clock, stateIcon, states, type EventItem } from '../types'
export function Topbar({title,online,events,onMenu,onDevice,onEvents,onHome}:{
  title:string;online:boolean;events:EventItem[];onMenu:()=>void
  onDevice:(id:string)=>void;onEvents:()=>void;onHome:()=>void
}) {
  const [open,setOpen] = useState(false)
  const panel = useRef<HTMLDivElement>(null)
  useEffect(()=>{
    const close=(e:PointerEvent)=>{if (!panel.current?.contains(e.target as Node)) setOpen(false)}
    const esc=(e:KeyboardEvent)=>{if(e.key==='Escape')setOpen(false)}
    document.addEventListener('pointerdown',close)
    document.addEventListener('keydown',esc)
    return ()=>{document.removeEventListener('pointerdown',close);document.removeEventListener('keydown',esc)}
  },[])
  const alerts=groupedEvents(events).filter(e=>e.status!=='normal').slice(0,4)
  return <header className="topbar">
    <div className="breadcrumbs"><button className="mobile-menu icon-button" onClick={onMenu} aria-label="탐색 메뉴 열기">
      <Icon name="menu"/></button><Icon name="layers" size={15}/><button onClick={onHome}>워크스페이스</button>
      <span className="crumb-sep">/</span><strong>{title}</strong></div>
    <div className="top-tools"><span className={`connection ${online?'online':''}`}><i className="dot"/>
      {online?'시스템 연결됨':'연결 확인 중'}</span><span className="top-divider"/><span className="read-only">
      <Icon name="lock" size={12}/>읽기 전용</span><div className="notifications" ref={panel}>
      <button className={`notification-btn ${open?'selected':''}`} aria-expanded={open} aria-label="최근 알림 보기"
        onClick={()=>setOpen(!open)}><Icon name="bell" size={18}/>{alerts.length>0 && <i/>}</button>
      {open && <div className="notification-popover"><div className="popover-title">최근 알림 <span>{alerts.length}</span></div>
        {alerts.map(e=><button key={e.id} onClick={()=>{onDevice(e.deviceId);setOpen(false)}}>
          <span className={`notification-icon ${e.status}`}><Icon name={stateIcon[e.status]} size={16}/></span>
          <span><b>{e.deviceName}</b><small>{reasonText(e.message)}</small></span><time>{clock(e.time)}</time></button>)}
        {!alerts.length && <p className="empty">최근 알림이 없습니다.</p>}
        <button className="notification-all" onClick={()=>{setOpen(false);onEvents()}}>전체 이벤트 보기 <Icon name="arrow" size={14}/></button>
      </div>}</div>
    </div>
  </header>
}
export function Badge({status}:{status:keyof typeof states}) {
  return <span className={`status-badge ${status}`}><Icon name={stateIcon[status]} size={12}/>{states[status]}</span>
}
export function PageIntro({eyebrow,title,subtitle,children}:{
  eyebrow:string;title:string;subtitle:string;children?:React.ReactNode
}) {
  return <div className="page-intro"><div><div className="eyebrow"><i/>{eyebrow}</div>
    <h1>{title}</h1><p>{subtitle}</p></div><div className="intro-actions">{children}</div></div>
}
