import { useEffect, useState } from 'react'
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Icon } from './Icon'
import { clock, resources, resourceNames, type Point, type Resource } from '../types'
import { read } from '../lib/observations'
const colors:Record<Resource,string> = {cpu:'var(--cpu)',memory:'var(--memory)',disk:'var(--disk)'}
export default function TrendChart({history,updated}:{history:Point[];updated:number}) {
  const [period,setPeriod] = useState(60)
  const [series,setSeries] = useState<Point[]>([])
  const [error,setError] = useState(false)
  const [hidden,setHidden] = useState<Resource[]>([])
  useEffect(()=>{
    if(period===60)return
    const abort=new AbortController()
    read<Point[]>(`history?minutes=${period}`,abort.signal).then(data=>{setSeries(data);setError(false)})
      .catch(()=>{if(!abort.signal.aborted)setError(true)})
    return ()=>abort.abort()
  },[period,updated])
  const data = period===60?history:series
  const maxUsage=Math.max(0,...data.flatMap(p=>resources.map(r=>p[r]??0)))
  const top=Math.min(100,Math.max(20,Math.ceil(maxUsage/20)*20))
  const ticks=Array.from({length:top/20+1},(_,i)=>i*20)
  function toggle(key:Resource) {
    setHidden(prev=>prev.includes(key)?prev.filter(r=>r!==key):prev.length<2?[...prev,key]:prev)
  }
  return <section className="panel trend-panel"><div className="panel-heading">
    <h2><Icon name="activity" size={19}/>리소스 사용량 추이</h2>
    <label className="compact-select"><select aria-label="그래프 조회 기간" value={period}
      onChange={e=>{setSeries([]);setError(false);setPeriod(Number(e.target.value))}}>
      <option value={15}>최근 15분</option><option value={60}>최근 1시간</option>
      <option value={360}>최근 6시간</option><option value={1440}>최근 24시간</option></select><Icon name="down" size={11}/></label>
  </div><div className="chart-description">전체 장비 평균 사용량 <span>단위: %</span></div>
    <div className="chart-legends">{resources.map(r=><button key={r} onClick={()=>toggle(r)}
      aria-pressed={!hidden.includes(r)} className={hidden.includes(r)?'disabled-series':''}>
      <i style={{background:colors[r]}}/>{resourceNames[r]}</button>)}</div>
    <div className="chart-frame" role="img" aria-label={`최근 ${period}분 동안의 CPU, 메모리, 디스크 평균 사용률`}>
      {period!==60 && error?<div className="empty">기간별 기록을 불러오지 못했습니다.</div>:data.length===0?
        <div className="empty">관측 기록을 확인하고 있습니다.</div>:
      <ResponsiveContainer width="100%" height="100%" debounce={30}>
        <AreaChart data={data} margin={{top:9,right:8,left:-27,bottom:2}}>
          <defs>{resources.map(r=><linearGradient key={r} id={`overview-${r}`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={colors[r]} stopOpacity={0.16}/><stop offset="100%" stopColor={colors[r]} stopOpacity={0}/>
          </linearGradient>)}</defs>
          <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 4" vertical={false}/>
          <XAxis dataKey="time" type="number" domain={['dataMin','dataMax']} tickFormatter={v=>clock(v)}
            tickLine={false} axisLine={false} tickMargin={11} minTickGap={25} tickCount={6} height={26}
            tick={{fill:'var(--chart-label)',fontSize:10,fontFamily:'var(--mono)'}}/>
          <YAxis domain={[0,top]} ticks={ticks} tickFormatter={x=>`${x}%`} tickLine={false}
            axisLine={false} tickMargin={5} tick={{fill:'var(--chart-label)',fontSize:10,fontFamily:'var(--mono)'}}/>
          <Tooltip labelFormatter={v=>clock(Number(v),true)} formatter={(v:number,k:Resource)=>[`${v.toFixed(1)}%`,resourceNames[k]]}
            cursor={{stroke:'var(--color-muted)',strokeDasharray:'3 3'}}
            contentStyle={{background:'var(--panel-raised)',border:'1px solid var(--border-bright)',borderRadius:6,fontSize:12}}/>
          {resources.map(r=><Area key={r} dataKey={r} hide={hidden.includes(r)} type="linear" stroke={colors[r]}
            strokeWidth={2.05} fill={`url(#overview-${r})`} isAnimationActive={false} activeDot={{r:3,strokeWidth:1}}/>)}
        </AreaChart>
      </ResponsiveContainer>}
    </div>
  </section>
}
