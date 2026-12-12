import { useState } from 'react'
import { PageIntro,Badge } from './Chrome'
import { Select } from './DeviceTable'
import { Icon,osIcon } from './Icon'
import { resources,resourceNames } from '../types'
import type { Device,Resource } from '../types'
export default function ResourceAnalysis({devices,onDevice}:{devices:Device[];onDevice:(id:string,r:Resource)=>void}) {
  const [metric,setMetric]=useState<Resource>('cpu')
  const [sort,setSort]=useState('desc')
  const items=[...devices].sort((a,b)=>a[metric]==null?1:b[metric]==null?-1:
    sort==='desc'?b[metric]-a[metric]:a[metric]-b[metric])
  const average=(r:Resource)=>{
    const measured=devices.filter(d=>d[r]!=null&&d.metrics[r].status!=='delayed')
    return measured.length?(measured.reduce((s,d)=>s+d[r],0)/measured.length).toFixed(1):'—'
  }
  return <><PageIntro eyebrow="RESOURCE ANALYSIS" title="리소스 분석" subtitle="장비별 사용량을 비교하고, 리소스를 선택해 세부 지표를 확인하세요."/>
    <div className="resource-summary">{resources.map(r=><button key={r} onClick={()=>setMetric(r)}
      className={`panel resource-choice ${metric===r?'selected':''}`}><span><Icon name={r}/>{resourceNames[r]}</span>
      <strong>{average(r)}<small>%</small></strong>
      <p>최근 관측 장비 평균 · 지연 제외</p></button>)}</div>
    <section className="panel"><div className="table-toolbar"><h2><Icon name="chart"/>{resourceNames[metric]} 사용량 비교</h2>
      <Select label="사용량 정렬" value={sort} onChange={setSort} options={[{value:'desc',label:'높은 사용량순'},{value:'asc',label:'낮은 사용량순'}]}/>
    </div><div className="resource-rankings">{items.map(d=><button key={d.id} onClick={()=>onDevice(d.id,metric)}>
      <span className="rank-name"><Icon name={osIcon(d.os)}/><b>{d.name}</b></span>
      <span className={`rank-bar ${metric}`}><i style={{width:`${d[metric]}%`}}/></span>
      <strong className="mono">{d[metric]==null?'미관측':`${d[metric].toFixed(1)}%`}</strong>
      <Badge status={d.metrics[metric].status}/>
      <Icon name="chevron" size={14}/></button>)}</div></section>
  </>
}
