import { useEffect,useState } from 'react'
import { PageIntro,Badge } from '../components/Chrome'
import { Icon } from '../components/Icon'
import { read } from '../lib/observations'
import { evidence as probeEvidence,timestamp,clock,resources,resourceNames,type Device,type Resource,type DetailData } from '../types'
import { fmtPct } from './utils'
import MetricChart from './MetricChart'
import Performance from './Performance'
import EventsTab from './EventsTab'
import { ProcessTab,LogTab } from './ProcessLogTab'
import './detail.css'
interface Props {device:Device;initialResource?:Resource;onBack:()=>void}
const periods=[{n:15,label:'15분'},{n:60,label:'1시간'},{n:360,label:'6시간'},{n:1440,label:'24시간'}]
const tabs=[{id:'processes',label:'프로세스',icon:'cpu'},{id:'logs',label:'로그 미리보기',icon:'terminal'},
  {id:'events',label:'장애·복구 이력',icon:'history'}] as const
export default function DeviceDetail({device,initialResource,onBack}:Props){
  const [detail,setDetail]=useState<DetailData|null>(null)
  const [error,setError]=useState(false)
  const [loading,setLoading]=useState(true)
  const [retry,setRetry]=useState(0)
  const [resource,setResource]=useState<Resource>(initialResource??'cpu')
  const [period,setPeriod]=useState(60)
  const [tab,setTab]=useState<typeof tabs[number]['id']>(device.source==='local'?'processes':'events')
  const [evidence,setEvidence]=useState(false)
  useEffect(()=>{
    const c=new AbortController()
    let sequence=0
    const load=async()=>{
      const current=++sequence
      try{
        const res=await read<DetailData>(`devices/${device.id}?minutes=${period}`,c.signal)
        if(current===sequence&&!c.signal.aborted){setDetail(res);setError(false)}
      }catch{if(current===sequence&&!c.signal.aborted)setError(true)}finally{if(current===sequence&&!c.signal.aborted)setLoading(false)}
    }
    setLoading(true);load()
    const interval=setInterval(load,5000)
    return ()=>{c.abort();clearInterval(interval)}
  },[device.id,period,retry])
  const dev=detail?.device??device
  const metric=dev.metrics[resource]
  const select=(r:Resource)=>{setResource(r);setEvidence(false)}
  return <div className="detail-root"><PageIntro eyebrow="DEVICE OBSERVABILITY" title={dev.name}
    subtitle={dev.source==='local'?'백엔드 실행 환경에서 직접 수집한 읽기 전용 관측값입니다.':
      '등록된 주소 또는 파일에서 직접 확인한 검사 결과입니다.'}>
    <button className="subtle-button" onClick={onBack}><Icon name="back" size={14}/>전체 현황</button>
  </PageIntro>
    <div className="detail-metadata"><Badge status={dev.status}/><span><Icon name="monitor" size={13}/>{dev.os}</span>
      <span className={`source-pill ${dev.source}`}>{probeEvidence(dev)} · {timestamp(dev.checked_at)}</span>
      <span className="detail-last-seen">마지막 성공 <time>{dev.lastSeen?clock(dev.lastSeen,true):'관측 전'}</time></span></div>
    {error&&<div className="error-banner" role="alert">상세 관측값을 불러오지 못했습니다.
      <button onClick={()=>setRetry(n=>n+1)}>다시 시도</button></div>}
    {dev.source==='local'&&<><div className="detail-resource-cards">{resources.map(r=><button key={r} className={`panel detail-resource ${r} ${r===resource?'picked':''}`}
      aria-pressed={r===resource} onClick={()=>select(r)}><span><b><Icon name={r} size={17}/>{resourceNames[r]}</b>
        <Badge status={dev.metrics[r].status}/></span><strong>{fmtPct(dev[r])}</strong>
      <i><i style={{width:`${dev[r]??0}%`}}/></i><div>임계값 {dev.metrics[r].threshold}%<Icon name="chevron" size={12}/></div></button>)}</div>
    <section className="panel detail-chart-panel"><div className="table-toolbar"><h2><Icon name="activity"/>{resourceNames[resource]} 사용량 추이</h2>
      <div className="detail-periods">{periods.map(p=><button key={p.n} className={period===p.n?'active':''}
        aria-pressed={period===p.n} onClick={()=>setPeriod(p.n)}>{p.label}</button>)}</div></div>
      <div className="detail-plot">{loading?<div className="empty">기간별 관측값을 불러오는 중…</div>:
        detail?.history.length?<MetricChart points={detail.history} resource={resource}
          threshold={metric.threshold} events={detail.events}/>:<div className="empty">선택한 기간에 성공한 관측값이 없습니다.</div>}</div>
      <button className="detail-reason-btn" aria-expanded={evidence} onClick={()=>setEvidence(!evidence)}>
        <Icon name="info" size={14}/><b>상태 판정 근거</b><span>{metric.reason}</span><Icon name="down" size={13}/></button>
      {evidence&&<div className="detail-current-evidence"><Badge status={metric.status}/>
        <p>관측값 <b>{fmtPct(metric.value)}</b> · 임계값 <b>{metric.threshold}%</b></p>
        <p>마지막 성공: {metric.lastSeen?new Date(metric.lastSeen*1000).toLocaleString('ko-KR'):'아직 관측되지 않음'}</p>
        <small>수집 주기 60초 · 마지막 성공 후 180초 초과 시 관측 지연</small></div>}
    </section></>}
    <section className="panel detail-info-panel"><div className="detail-tab-list" role="tablist" aria-label="장비 관측 기록">
      {tabs.filter(t=>dev.source==='local'||t.id==='events').map(t=><button key={t.id} role="tab" aria-selected={tab===t.id} className={tab===t.id?'active':''}
        onClick={()=>setTab(t.id)}><Icon name={t.icon} size={14}/>{t.label}
        {t.id==='processes'&&detail&&<span className="count-pill">{detail.processes.length}</span>}</button>)}</div>
      <div role="tabpanel">{!detail?<div className="empty">{error?'관측 데이터 연결 대기 중':'관측 기록을 확인하고 있습니다.'}</div>:
        tab==='events'?<EventsTab device={dev.id} updated={dev.checked_at}/>:
        <>{tab==='processes'?<ProcessTab processes={detail.processes}/>:<LogTab logs={detail.logs}/>}
        <div className="detail-capture-time">스냅샷 기준 · {detail.snapshotTime?new Date(detail.snapshotTime*1000).toLocaleString('ko-KR'):'아직 관측되지 않음'}</div></>}
      </div></section>
    {detail?.performance&&<Performance performance={detail?.performance??null} loading={loading} period={period}/> }
  </div>
}
