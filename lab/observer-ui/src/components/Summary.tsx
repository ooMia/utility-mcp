import { useState } from 'react'
import { Icon } from './Icon'
import type { Device, Status } from '../types'
const matrices = {
  all: ['0001111100000','0010000010000','0100000001000','1000000000100','0110000011000','0001111100000','0110000011000','1001111100100','0110000011000','0001111100000'],
  normal:['0000000000000','0000000000011','0000000000110','0000000001100','0100000011000','0110000110000','0011001100000','0001111000000','0000110000000','0000000000000'],
  delayed:['0000111110000','0011000001100','0010001000100','0100001000010','0100001000010','0100001110010','0100000000010','0010000000100','0011000001100','0000111110000'],
  abnormal:['0000001000000','0000011100000','0000010100000','0000100010000','0001001001000','0001001001000','0010001000100','0010000000100','0100001000010','0111111111110'],
}
function DotArt({kind}:{kind:keyof typeof matrices}) {
  return <svg className="dot-art" viewBox="0 0 52 40" aria-hidden="true">{matrices[kind].flatMap((row,y)=>
    row.split('').map((v,x)=><circle key={`${y}-${x}`} cx={x*4+1.5} cy={y*4+1.5} r="1.35" opacity={v==='1'?0.88:0.07}/>))}</svg>
}
export default function Summary({devices,filter,onFilter}:{devices:Device[];filter:string;onFilter:(x:string)=>void}) {
  const cards = [
    {key:'all',name:'전체 관측 장비',icon:'server',desc:'등록된 관측 대상'},
    {key:'normal',name:'정상 장비',icon:'circle-check',desc:'모든 리소스 정상'},
    {key:'delayed',name:'관측 지연',icon:'clock',desc:'수집 주기 초과'},
    {key:'abnormal',name:'비정상 장비',icon:'alert',desc:'리소스 임계값 초과'},
  ] as const
  return <section className="kpi-strip" aria-label="전체 장비 상태 요약">{cards.map(c=>{
    const count=c.key==='all'?devices.length:devices.filter(d=>d.status===c.key).length
    return <button key={c.key} className={`kpi-card ${c.key} ${filter!=='all' && filter===c.key?'kpi-picked':''}`}
      onClick={()=>onFilter(c.key===filter?'all':c.key)} title={`${c.name} 목록 보기`}>
      <span className="kpi-label"><span className="kpi-icon"><Icon name={c.icon} size={16}/></span>{c.name}</span>
      <div className="kpi-content"><span className="kpi-number">{count}<small>대</small></span><DotArt kind={c.key}/></div>
      <span className="kpi-desc"><i/>{c.desc}</span>
    </button>
  })}</section>
}
