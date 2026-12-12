import { useEffect, useState } from 'react'
import { AreaChart, Area, ReferenceLine, ResponsiveContainer, XAxis, YAxis, CartesianGrid, Tooltip } from 'recharts'
import type { Point, Resource, EventItem } from '../types'
import { clock, resourceNames } from '../types'
import { Badge } from '../components/Chrome'
import { Evidence } from '../components/Evidence'
interface Props {points:Point[];resource:Resource;threshold:number;events:EventItem[];height?:number}
export default function MetricChart({points,resource,threshold,events,height=200}:Props){
  const [selected,setSelected]=useState<EventItem|null>(null)
  useEffect(()=>setSelected(null),[resource])
  const first=points[0]?.time??0,last=points[points.length-1]?.time??0
  const transitions=events.filter(e=>e.resource===resource && e.time>=first && e.time<=last)
  const color=`var(--${resource})`
  return <><div style={{height,width:'100%'}} role="img" aria-label={`${resourceNames[resource]} 관측값과 임계값 ${threshold}%`}>
    <ResponsiveContainer width="100%" height="100%" debounce={30}><AreaChart data={points}
      margin={{top:18,right:10,left:-24,bottom:3}}>
      <defs><linearGradient id="detail-series" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor={color}
        stopOpacity={.24}/><stop offset="100%" stopColor={color} stopOpacity={.015}/></linearGradient></defs>
      <CartesianGrid strokeDasharray="3 4" vertical={false} stroke="var(--chart-grid)"/>
      <YAxis domain={[0,100]} ticks={[0,25,50,75,100]} tick={{fontSize:10,fill:'var(--color-muted)'}}
        tickFormatter={v=>`${v}%`} tickLine={false} axisLine={false}/>
      <XAxis dataKey="time" type="number" domain={['dataMin','dataMax']} tickFormatter={v=>clock(v)}
        tick={{fill:'var(--color-muted)',fontSize:10}} tickLine={false} axisLine={false} minTickGap={32} height={22}/>
      <Tooltip labelFormatter={t=>clock(Number(t),true)} formatter={(v:number)=>[`${v.toFixed(1)}%`,resourceNames[resource]]}
        contentStyle={{background:'var(--panel-raised)',border:'1px solid var(--border)',fontSize:12,borderRadius:5}}/>
      <ReferenceLine y={threshold} stroke="var(--red)" strokeDasharray="5 5" strokeOpacity={.65}
        label={{value:`임계값 ${threshold}%`,fill:'var(--red)',position:'insideTopRight',fontSize:10}}/>
      {selected&&<ReferenceLine x={selected.time} stroke="var(--amber)" strokeDasharray="3 3"/>}
      <Area type="linear" dataKey={resource} stroke={color} strokeWidth={2} fill="url(#detail-series)"
        isAnimationActive={false} dot={points.length===1?{r:3}:false}/>
    </AreaChart></ResponsiveContainer></div>
    {transitions.length>0 && <div className="metric-transitions"><small>상태 전환 시점</small>
      <div>{transitions.slice(0,8).map(e=><button key={e.id} className={selected?.id===e.id?'selected':''}
        onClick={()=>setSelected(selected?.id===e.id?null:e)}><time>{clock(e.time)}</time><Badge status={e.status}/></button>)}</div>
      {selected && <div className="event-evidence"><Evidence event={selected}/></div>}
    </div>}
  </>
}
