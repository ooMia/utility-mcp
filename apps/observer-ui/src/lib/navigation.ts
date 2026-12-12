import { useEffect,useState } from 'react'
import type { Device,Page,Resource } from '../types'
interface Route {page:Page;id:string;resource?:Resource}
function parse():Route {
  const [page='overview',id='',resource]=window.location.hash.slice(1).split('/')
  return {page:['device','events','analysis','mcp'].includes(page)?page as Page:'overview',id,
    resource:['cpu','memory','disk'].includes(resource)?resource as Resource:undefined}
}
export function useNavigation() {
  const [route,setRoute]=useState<Route>(parse)
  const [tabs,setTabs]=useState<string[]>(()=>parse().page==='device'?[parse().id]:[])
  useEffect(()=>{
    const changed=()=>{const r=parse();setRoute(r)
      if(r.page==='device'&&r.id)setTabs(t=>t.includes(r.id)?t:[...t,r.id])
      window.scrollTo({top:0,behavior:'instant' as ScrollBehavior})}
    window.addEventListener('hashchange',changed)
    return ()=>window.removeEventListener('hashchange',changed)
  },[])
  const go=(page:Page)=>{window.location.hash=page}
  const device=(id:string,r?:Resource)=>{window.location.hash=`device/${id}${r?`/${r}`:''}`}
  const close=(id:string)=>{
    const next=tabs.filter(t=>t!==id);setTabs(next)
    if(route.page==='device'&&route.id===id){if(next.length)device(next[next.length-1]);else go('overview')}
  }
  return {route,tabs,go,device,close}
}
