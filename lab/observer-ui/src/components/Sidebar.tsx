import { Icon, osIcon } from './Icon'
import { environment, type Device, type Page } from '../types'
interface Props {
  page:Page; devices:Device[]; env:string; mobile:boolean; online:boolean
  onPage:(p:Page)=>void; onEnv:(s:string)=>void; onClose:()=>void
}
export default function Sidebar({page,devices,env,mobile,online,onPage,onEnv,onClose}:Props) {
  const groups = ['로컬 환경','Windows','WSL','macOS','Linux']
  const links = [{id:'overview',name:'전체 현황',icon:'grid'}, {id:'analysis',name:'리소스 분석',icon:'chart'},
    {id:'events',name:'이벤트 이력',icon:'history'}, {id:'mcp',name:'MCP 호출 분석',icon:'chart'}] as const
  return <>
    {mobile && <button className="side-scrim" aria-label="메뉴 닫기" onClick={onClose}/>}
    <aside className={`sidebar ${mobile?'open':''}`}>
      <button className="brand" onClick={()=>onPage('overview')} aria-label="NodePulse 전체 현황">
        <span className="brand-mark"><svg width="28" height="28" viewBox="0 0 28 28" aria-hidden="true">
          <path d="M2 15h5l4-10 5 18 4-12 2 4h4" stroke="currentColor" strokeWidth="2.5" fill="none"
            strokeLinejoin="round" strokeLinecap="round"/></svg></span>
        <span>Node<span className="brand-light">Pulse</span></span>
      </button>
      <div className="sidebar-inner">
        <div className="nav-caption">워크스페이스</div>
        <nav aria-label="주 메뉴">{links.map(l=><button key={l.id}
          className={`nav-link ${page===l.id?'active':''}`} onClick={()=>onPage(l.id)}>
          <Icon name={l.icon} size={17}/><span>{l.name}</span>{page===l.id && <i className="active-marker"/>}
        </button>)}</nav>
        <div className="side-rule"/>
        <div className="nav-caption with-meta">관측 환경 <span>ENVIRONMENTS</span></div>
        <nav aria-label="환경별 장비">{groups.map(g=>{
          const count=devices.filter(d=>environment(d)===g).length
          return <button key={g} className={`nav-link environment ${env===g && page==='overview'?'chosen':''}`}
            onClick={()=>onEnv(g)} title={`${g} 장비 ${count}대 보기`}>
            <Icon name={osIcon(g)} size={16}/><span>{g}</span><b>{count}</b>
          </button>
        })}</nav>
      </div>
      <div className="sidebar-bottom">
        <div className="engine-card"><div className="engine-top"><span className="engine-icon"><Icon name="radio" size={17}/></span>
          <strong>관측 엔진</strong><i className={`dot ${online?'green':'amber'}`}/></div>
          <div className="engine-status"><span>{online?'데이터 수집 중':'연결 대기 중'}</span><span className="mono">{online?'5s interval':'—'}</span></div>
        </div>
        <div className="workspace-foot"><span className="workspace-icon"><Icon name="layers" size={17}/></span>
          <div><b>로컬 워크스페이스</b><small>읽기 전용 환경</small></div><Icon name="lock" size={13}/></div>
      </div>
    </aside>
  </>
}
