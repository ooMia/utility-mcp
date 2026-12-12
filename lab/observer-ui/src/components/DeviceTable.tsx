import { useEffect, useRef, useState } from 'react'
import { Icon,osIcon } from './Icon'
import { Badge } from './Chrome'
import { timestamp,evidence,environment,states,type Device,type Resource } from '../types'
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
      <span><strong>{d.name}</strong><small>{d.source.toUpperCase()} · {d.id}</small></span></button></td>
    <td><Badge status={d.status}/></td>
    <td className="probe-reason">{evidence(d)}</td>
    <td>{timestamp(d.checked_at)}</td>
    <td>{timestamp(d.last_success_at)}</td>
    <td>{d.latency_ms==null?'—':d.latency_ms+' ms'}</td>
    <td className="arrow-cell"><Icon name="chevron" size={14}/></td>
  </tr>
}
export default function DeviceTable({devices,env,status,onEnv,onStatus,onDevice}:{
  devices:Device[];env:string;status:string;onEnv:(v:string)=>void;onStatus:(v:string)=>void
  onDevice:(id:string,r?:Resource)=>void
}) {
  const [query,setQuery]=useState('')
  const shown=devices.filter(d=>(env==='all'||environment(d)===env)&&(status==='all'||d.status===status)&&
    `${d.name} ${d.id} ${d.os}`.toLowerCase().includes(query.trim().toLowerCase()))
  const environments=[...new Set(devices.map(environment))]
  return <section className="panel devices-panel" id="device-list"><div className="table-toolbar">
    <h2><Icon name="server" size={18}/>관측 대상 목록 <span className="count-pill">{shown.length}</span></h2>
    <div className="table-filters"><SearchBox value={query} onChange={setQuery} placeholder="대상 검색..."/>
      <Select label="환경 필터" value={env} onChange={onEnv}
        options={[{value:'all',label:'전체 환경'},...environments.map(g=>({value:g,label:g}))]}/>
      <Select label="상태 필터" value={status} onChange={onStatus}
        options={[{value:'all',label:'전체 상태'},...Object.entries(states).map(([value,label])=>({value,label}))]}/></div>
  </div><div className="table-scroll"><table className="devices-table"><thead><tr>
    <th>관측 대상</th><th>상태</th><th>판정 근거</th><th>최근 검사</th><th>마지막 성공</th><th>소요 시간</th>
    <th className="arrow-cell" aria-label="상세 보기"/>
  </tr></thead><tbody>{shown.map(d=><DeviceRow key={d.id} device={d} onDevice={onDevice}/>)}</tbody></table></div>
    {!shown.length && <div className="empty"><Icon name="search" size={22}/><p>조건에 맞는 대상이 없습니다.</p>
      <button className="subtle-button" onClick={()=>{setQuery('');onEnv('all');onStatus('all')}}>필터 초기화</button></div>}
    <div className="table-foot"><span>전체 <b>{devices.length}</b>개 중 <b>{shown.length}</b>개 표시</span>
      <span><Icon name="info" size={12}/>대상을 선택하여 상세 정보를 확인하세요</span></div>
  </section>
}
