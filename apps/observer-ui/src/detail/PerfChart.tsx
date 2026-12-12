import { AreaChart,Area,CartesianGrid,ResponsiveContainer,Tooltip,XAxis,YAxis } from 'recharts'
import { clock } from '../types'
type Key='calls'|'errors'|'duration'
type PerfPoint={time:number;calls:number;errors:number;duration:number}
const label={calls:'호출 수',errors:'오류 수',duration:'평균 실행 시간'}
export default function PerfChart({data,metric}:{data:PerfPoint[];metric:Key}){
  const color={calls:'var(--mint)',errors:'var(--red)',duration:'var(--amber)'}[metric]
  return <div style={{width:'100%',height:155}} role="img" aria-label={`${label[metric]} 시계열 그래프`}>
    <ResponsiveContainer width="100%" height="100%" debounce={30}><AreaChart data={data}
      margin={{left:-18,top:10,right:8,bottom:0}}>
      <CartesianGrid strokeDasharray="3 4" stroke="var(--chart-grid)" vertical={false}/>
      <XAxis type="number" dataKey="time" domain={['dataMin','dataMax']} tickFormatter={t=>clock(t)}
        tick={{fontSize:10,fill:'var(--color-muted)'}} axisLine={false} tickLine={false}/>
      <YAxis tick={{fontSize:10,fill:'var(--color-muted)'}} axisLine={false} tickLine={false}/>
      <Tooltip labelFormatter={t=>clock(Number(t),true)} formatter={(v:number)=>[
        `${v.toLocaleString('ko-KR')}${metric==='duration'?'ms':'건'}`,label[metric]]}
        contentStyle={{background:'var(--panel-raised)',border:'1px solid var(--border)',borderRadius:5,fontSize:12}}/>
      <Area dataKey={metric} type="linear" stroke={color} strokeWidth={1.8} fill={color} fillOpacity={.06}
        isAnimationActive={false}/>
    </AreaChart></ResponsiveContainer></div>
}
