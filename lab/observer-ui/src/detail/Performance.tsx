import { useState } from 'react'
import type { DetailData } from '../types'
import { Icon } from '../components/Icon'
import PerfChart from './PerfChart'
import { fmtMs } from './utils'
export default function Performance({performance:perf,loading,period}:{performance:DetailData['performance'];loading:boolean;period:number}){
  const [metric,setMetric]=useState<'calls'|'errors'|'duration'>('calls')
  return <section className="panel detail-perf"><div className="table-toolbar"><h2><Icon name="chart"/>실행 성능 지표</h2>
    <small>최근 {period>=60?`${period/60}시간`:`${period}분`} 기준</small></div>
    {loading?<div className="empty">성능 통계를 불러오는 중…</div>:!perf?<div className="detail-unavailable"><Icon name="info" size={15}/>
      <div><b>성능 지표 미제공</b><p>이 장비 또는 선택한 기간에는 호출 통계가 제공되지 않습니다.</p></div></div>:<>
    <div className="detail-perf-stats">{[['총 호출 수',perf.calls.toLocaleString('ko-KR'),'건'],['오류 수',perf.errors.toLocaleString('ko-KR'),'건'],
      ['오류율',perf.errorRate.toFixed(2),'%'],['평균 실행 시간',fmtMs(perf.duration),'']].map(([label,n,unit])=>
      <div key={label}><small>{label}</small><b>{n}<small>{unit}</small></b></div>)}</div>
    <div className="detail-periods perf-choices">{(['calls','errors','duration'] as const).map(k=><button key={k} className={k===metric?'active':''}
      onClick={()=>setMetric(k)}>{{calls:'호출 추이',errors:'오류 추이',duration:'실행 시간 추이'}[k]}</button>)}</div>
    <div className="detail-plot"><PerfChart data={perf.history} metric={metric}/></div></>}
  </section>
}
