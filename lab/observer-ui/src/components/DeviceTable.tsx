import { useEffect, useRef, useState } from 'react'
import { Icon,osIcon } from './Icon'
import { Badge } from './Chrome'
import { clock,environment,resources,states,type Device,type Resource } from '../types'
export function Select({label,value,onChange,options}:{
  label:string;value:string;onChange:(v:string)=>void;options:{value:string;label:string}[]
}) {
  return <label className="compact-select"><select aria-label={label} value={value} onChange={e=>onChange(e.target.value)}>
    {options.map(o=><option key={o.value} value={o.value}>{o.label}</option>)}</select><Icon name="down" size={12}/></label>
}
export function SearchBox({value,onChange,placeholder}:{value:string;onChange:(v:string)=>void;placeholder:string}) {
  return <label className="search-box"><Icon name="search" size={14}/><input value={value} type="search"
    aria-label={placeholder} placeholder={placeholder} onChange={e=>onChange(e.target.value)}/></label>
}
function DeviceRow({device:d,onDevice}:{device:Device;onDevice:(id:string,r?:Resource)=>void}) {
  const previous=useRef(d.status)
  const [changed,setChanged]=useState(false)
  useEffect(()=>{
    if(previous.current!==d.status){previous.current=d.status;setChanged(true)
      const t=setTimeout(()=>setChanged(false),700);return ()=>clearTimeout(t)}
  },[d.status])
  return <tr className={changed?'row-flash':''} onClick={()=>onDevice(d.id)}>
    <td><button className="device-name" onClick={e=>{e.stopPropagation();onDevice(d.id)}}>
      <span className={`os-tile ${d.source==='local'?'local':d.os.toLowerCase()}`}>
        <Icon name={d.source==='local'?'server':osIcon(d.os)} size={20}/></span>
      <span><strong>{d.name}</strong><small>{d.os==='WSL'?'WSL · Ubuntu':d.os}
        <span className="mobile-source"> · {d.source==='local'?'실측':'모의'}</span></small></span></button></td>
    <td title={d.reason}><Badge status={d.status}/></td>
    <td className="source-cell" title={d.source==='local'?'백엔드 실행 환경의 실제 관측값':'로컬 시뮬레이터에서 생성한 외부 환경 관측값'}><span className={`source-pill ${d.source}`}>
      <Icon name={d.source==='local'?'radio':'layers'} size={11}/>{d.source==='local'?'로컬 관측':'시뮬레이션'}</span></td>
    {resources.map(r=><td className={`meter-cell ${r}`} key={r}><button className={`mini-meter ${d.metrics[r].status==='abnormal'?'high':''}`}
      title={`${d.name} · ${d.metrics[r].reason} · 상세 보기`}
      onClick={e=>{e.stopPropagation();onDevice(d.id,r)}}><span>{d[r]==null?'미관측':d[r].toFixed(1)}{d[r]!=null&&<small>%</small>}</span>
      <i><b style={{width:`${Math.max(0,Math.min(100,d[r]))}%`}}/></i></button></td>)}
    <td className={`time-cell ${d.status==='delayed'?'late':''}`}><i className={`dot status-${d.status}`}/>{d.lastSeen?clock(d.lastSeen,true):'관측 전'}</td>
    <td className="arrow-cell"><Icon name="chevron" size={14}/></td>
  </tr>
}
export default function DeviceTable({devices,env,status,onEnv,onStatus,onDevice}:{
  devices:Device[];env:string;status:string;onEnv:(v:string)=>void;onStatus:(v:string)=>void
  onDevice:(id:string,r?:Resource)=>void
}) {
  const [query,setQuery]=useState('')
  const shown=devices.filter(d=>(env==='all'||environment(d)===env)&&(status==='all'||d.status===status)&&
    `${d.name} ${d.os}`.toLowerCase().includes(query.trim().toLowerCase()))
  const environments=[...new Set(devices.map(environment))]
  return <section className="panel devices-panel" id="device-list"><div className="table-toolbar">
    <h2><Icon name="server" size={18}/>관측 장비 목록 <span className="count-pill">{shown.length}</span></h2>
    <div className="table-filters"><SearchBox value={query} onChange={setQuery} placeholder="장비 검색..."/>
      <Select label="환경 필터" value={env} onChange={onEnv}
        options={[{value:'all',label:'전체 환경'},...environments.map(g=>({value:g,label:g}))]}/>
      <Select label="상태 필터" value={status} onChange={onStatus}
        options={[{value:'all',label:'전체 상태'},...Object.entries(states).map(([value,label])=>({value,label}))]}/></div>
  </div><div className="table-scroll"><table className="devices-table"><thead><tr>
    <th>장비명</th><th>상태</th><th className="source-cell">데이터 출처</th><th>CPU</th><th>메모리</th><th>디스크</th>
    <th className="time-cell">마지막 갱신</th><th className="arrow-cell" aria-label="상세 보기"/>
  </tr></thead><tbody>{shown.map(d=><DeviceRow key={d.id} device={d} onDevice={onDevice}/>)}</tbody></table></div>
    {!shown.length && <div className="empty"><Icon name="search" size={22}/><p>조건에 맞는 장비가 없습니다.</p>
      <button className="subtle-button" onClick={()=>{setQuery('');onEnv('all');onStatus('all')}}>필터 초기화</button></div>}
    <div className="table-foot"><span>전체 <b>{devices.length}</b>대 중 <b>{shown.length}</b>대 표시</span>
      <span><Icon name="info" size={12}/>장비를 선택하여 상세 정보를 확인하세요</span></div>
  </section>
}
