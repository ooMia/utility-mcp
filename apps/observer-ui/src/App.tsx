import { useEffect,useState } from 'react'
import { useOverview } from './lib/observations'
import { useNavigation } from './lib/navigation'
import Sidebar from './components/Sidebar'
import { Topbar,PageIntro } from './components/Chrome'
import Summary from './components/Summary'
import RecentEvents from './components/RecentEvents'
import TrendChart from './components/TrendChart'
import DeviceTable from './components/DeviceTable'
import EventHistory from './components/EventHistory'
import ResourceAnalysis from './components/ResourceAnalysis'
import DeviceDetail from './detail/DeviceDetail'
import McpAnalytics from './analytics/McpAnalytics'
import { Icon } from './components/Icon'
import { clock,type Page } from './types'
import './index.css'
import './styles/shell.css'
import './styles/dashboard.css'
import './styles/table.css'
import './styles/responsive.css'
export default function App() {
  const {data,error,busy,refresh}=useOverview()
  const nav=useNavigation()
  const [env,setEnv]=useState('all')
  const [status,setStatus]=useState('all')
  const [mobile,setMobile]=useState(false)
  const {page,id,resource}=nav.route
  const devices=data?.devices??[]
  const selected=devices.find(d=>d.id===id)
  const title={overview:'전체 현황',events:'이벤트 이력',analysis:'리소스 분석',mcp:'MCP 호출 분석',device:selected?.name||'장비 상세'}[page]
  const online=Boolean(data?.observer.ok)&&!error
  useEffect(()=>{document.title=`${title} · NodePulse`},[title])
  useEffect(()=>{if(!mobile)return
    const close=(e:KeyboardEvent)=>{if(e.key==='Escape')setMobile(false)}
    document.addEventListener('keydown',close);return ()=>document.removeEventListener('keydown',close)
  },[mobile])
  const go=(p:Page)=>{setMobile(false);if(p==='overview'){setEnv('all');setStatus('all')}nav.go(p)}
  const chooseEnv=(g:string)=>{nav.go('overview');setEnv(env===g?'all':g);setStatus('all');setMobile(false)
    setTimeout(()=>document.getElementById('device-list')?.scrollIntoView({behavior:'smooth',block:'nearest'}),100)}
  return <div className="app-shell"><Sidebar page={page} devices={devices} env={env} mobile={mobile} online={online}
    onPage={go} onEnv={chooseEnv} onClose={()=>setMobile(false)}/><div className="workspace-main">
    <Topbar title={title} online={online} events={data?.events??[]} onMenu={()=>setMobile(!mobile)} onHome={()=>go('overview')}
      onDevice={nav.device} onEvents={()=>go('events')}/>
    {nav.tabs.length>0 && <div className="open-tabs" aria-label="열린 상세 화면"><button className={page==='overview'?'selected':''}
      onClick={()=>go('overview')}><Icon name="grid" size={13}/>전체 현황</button>{nav.tabs.map(t=>
      <span key={t} className={page==='device'&&id===t?'selected':''}><button onClick={()=>nav.device(t)}>
        <Icon name="monitor" size={13}/>{devices.find(d=>d.id===t)?.name??'장비 상세'}</button>
        <button className="close-tab" aria-label={`${devices.find(d=>d.id===t)?.name||'장비'} 탭 닫기`} onClick={()=>nav.close(t)}>
          <Icon name="x" size={11}/></button></span>)}</div>}
    <main className="main-content" id="main-content">
      {data && !error && !online && <div role="alert" className="error-banner"><Icon name="alert" size={16}/>
        {!data.observer.configured?'관측 대상 미설정 · config.toml에 대상을 등록하세요.':
          data.observer.storage_error?'저장 실패 · 마지막으로 저장한 결과입니다.':'관측기 지연 · 수집 완료 시각을 확인하세요.'}
        {data.observer.last_completed && <span>최근 검사 완료 {clock(data.observer.last_completed,true)}</span>}
      </div>}
      {error && <div className="error-banner"><Icon name="alert" size={16}/>{data?'연결이 지연되어 마지막 관측 결과를 표시합니다.':'수집 엔진에 연결하지 못했습니다.'}
        <button onClick={refresh}>다시 연결</button></div>}
      {page==='mcp'?<McpAnalytics/>:!data?<div className="initial-loading"><Icon name="radio" size={29}/><h2>{error?'관측 엔진 연결 대기':'관측 데이터를 불러오는 중'}</h2>
        <p>장비의 최신 수집 결과를 확인하고 있습니다.</p></div>:
      page==='device'?(selected?<DeviceDetail key={`${id}/${resource??''}`} device={selected} initialResource={resource}
        onBack={()=>go('overview')}/>:<div className="empty">장비를 찾을 수 없습니다. <button onClick={()=>go('overview')}>전체 현황</button></div>):
      page==='events'?<EventHistory devices={devices} updated={data.updated} onDevice={nav.device}/>:
      page==='analysis'?<ResourceAnalysis devices={devices.filter(d=>d.source==='local')} onDevice={nav.device}/>:<>
        <PageIntro eyebrow="SYSTEM OVERVIEW" title="전체 현황" subtitle="모든 관측 환경의 상태와 리소스 사용량을 한눈에 확인하세요.">
          <div className="update-label"><i className={`dot ${online?'green':'amber'}`}/><span>마지막 갱신</span><time>{data.updated==null?'저장 전':clock(data.updated,true)}</time></div>
          <button className={`refresh-button ${busy?'refreshing':''}`} aria-label="지금 새로고침" title="지금 새로고침" onClick={refresh}>
            <Icon name="refresh" size={15}/></button>
        </PageIntro><Summary devices={devices} filter={status} onFilter={setStatus}/>
        <DeviceTable devices={devices} env={env} status={status} onEnv={setEnv} onStatus={setStatus} onDevice={nav.device}/>
        <div className="overview-charts"><TrendChart history={data.history} updated={data.updated}/>
          <RecentEvents events={data.events} onAll={()=>go('events')} onDevice={nav.device}/></div>
        <footer className="dashboard-foot"><span><i className={`dot ${online?'green':'amber'}`}/> {online?'실시간 모니터링 활성':'마지막 관측값 표시'}</span>
          <span>검사 15초 · 리소스 60초 <i/> 표본 7일 · 이벤트 30일</span></footer>
      </>}
    </main></div></div>
}
