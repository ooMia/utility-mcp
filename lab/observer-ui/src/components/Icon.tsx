import type { ReactNode } from 'react'
const paths: Record<string,ReactNode> = {
  grid:<><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></>,
  activity:<path d="M2 12h4l3-8 5 16 3-10 2 2h3"/>,
  chart:<><path d="M3 3v17h18M7 15l4-6 4 3 6-7"/></>,
  history:<><path d="M3 10a9 9 0 1 1 1 7M3 4v6h6M12 7v5l3 2"/></>,
  monitor:<><rect x="2.5" y="3.5" width="19" height="13" rx="2"/><path d="M8 21h8m-4-4v4"/></>,
  server:<><rect x="3" y="3" width="18" height="7" rx="1.5"/><rect x="3" y="14" width="18" height="7" rx="1.5"/><path d="M6 6.5h.1M6 17.5h.1M9 6.5h4M9 17.5h4"/></>,
  cpu:<><rect x="5.5" y="5.5" width="13" height="13" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3"/></>,
  memory:<><rect x="2" y="5" width="20" height="12" rx="2"/><path d="M6 9v4m4-4v4m4-4v4m4-4v4M6 18v3m4-3v3m4-3v3m4-3v3"/></>,
  disk:<><path d="m6 4-4 11v4a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-4L18 4Z"/><path d="M3 14h18m-4 3h2"/></>,
  check:<path d="m5 12 4 4L19 6"/>,
  'circle-check':<><circle cx="12" cy="12" r="9"/><path d="m8 12 2.5 2.5 5.5-6"/></>,
  alert:<><path d="m10.5 4-8 14a1.8 1.8 0 0 0 1.5 3h16a1.8 1.8 0 0 0 1.5-3l-8-14a1.7 1.7 0 0 0-3 0Z"/><path d="M12 9v5m0 3v.1"/></>,
  clock:<><circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/></>,
  layers:<><path d="m12 3 10 5.5L12 14 2 8.5zM3 12.5l9 5 9-5M3 17l9 5 9-5"/></>,
  lock:<><rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 1 1 8 0v3m-4 5v2"/></>,
  bell:<><path d="M18 8a6 6 0 0 0-12 0c0 8-3 8-3 10h18c0-2-3-2-3-10ZM10 21h4"/></>,
  search:<><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/></>,
  filter:<><path d="M3 6h9m5 0h4M3 17h3m5 0h10"/><circle cx="14" cy="6" r="2.5"/><circle cx="8.5" cy="17" r="2.5"/></>,
  chevron:<path d="m9 6 6 6-6 6"/>, down:<path d="m6 9 6 6 6-6"/>,
  arrow:<path d="M4 12h15m-5-5 5 5-5 5"/>, back:<path d="M20 12H5m5-6-6 6 6 6"/>,
  external:<><path d="M7 17 18 6m-9 0h9v9"/></>,
  refresh:<><path d="M20 8a8.5 8.5 0 0 0-15-3L2.5 8M3 3v5h5M4 16a8.5 8.5 0 0 0 15 3l2.5-3M21 21v-5h-5"/></>,
  radio:<><circle cx="12" cy="12" r="2"/><path d="M8 7a7 7 0 0 0 0 10m8-10a7 7 0 0 1 0 10M5 4a11 11 0 0 0 0 16m14-16a11 11 0 0 1 0 16"/></>,
  terminal:<><rect x="2" y="3.5" width="20" height="17" rx="2.5"/><path d="m6 8 4 4-4 4m7 0h5"/></>,
  menu:<path d="M3 6h18M3 12h18M3 18h18"/>, x:<path d="m6 6 12 12M6 18 18 6"/>,
  database:<><ellipse cx="12" cy="5.5" rx="8" ry="3.5"/><path d="M4 5.5v13c0 4.5 16 4.5 16 0v-13M4 12c0 4.5 16 4.5 16 0"/></>,
  windows:<path fill="currentColor" stroke="none" d="m2 5 8.5-1.2v7.5H2zm10-1.5 10-1.4v9.2H12zM2 12.8h8.5v7.5L2 19zm10 0h10V22l-10-1.5z"/>,
  apple:<path fill="currentColor" stroke="none" d="M17.2 1.8c.1 2-1.5 4.1-3.5 4.4-.4-1.8 1.4-4 3.5-4.4ZM20.5 8c-3.1 1.8-2.6 5.8.6 7.1-1 2.7-2.8 5.8-4.8 5.8-1.4 0-2.1-.8-3.5-.8-1.6 0-2.5.8-3.6.8-2.1 0-5.3-5-5.3-9 0-3.2 1.8-5.6 4.8-5.6 1.7 0 2.5.9 3.9.9 1.3 0 2.5-1.2 4.1-1.1 1.5 0 2.9.7 3.8 1.9Z"/>,
  linux:<><path d="M8 11c0-2-1-7 4-7s4 5 4 7l3 6-3 3H8l-3-3z"/><path d="m10 10 2 2 2-2M9 19l-3 2m9-2 3 2"/></>,
  code:<><path d="m7 8-4 4 4 4m10-8 4 4-4 4m-4-12-2 16"/></>,
  list:<><path d="M8 6h13M8 12h13M8 18h13M3 6h.5M3 12h.5M3 18h.5"/></>,
  info:<><circle cx="12" cy="12" r="9"/><path d="M12 10v7m0-10v.2"/></>,
}
const aliases: Record<string,string> = {'chevron-right':'chevron','chevron-down':'down','arrow-left':'back','arrow-right':'arrow',
 'hard-drive':'disk','memory-stick':'memory', 'bar-chart-3':'chart', 'alert-triangle':'alert', 'check-circle':'circle-check',
 'triangle-alert':'alert', 'circle-check-2':'circle-check', 'clock-3':'clock','shield-check':'circle-check','zap':'activity'}
export function Icon({name,size=18,className=''}:{name:string;size?:number;className?:string}) {
  return <svg className={className} width={size} height={size} viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {paths[aliases[name]||name] || paths.activity}</svg>
}
export const osIcon = (os:string) => ({Windows:'windows',macOS:'apple',WSL:'terminal',Linux:'linux','로컬 환경':'server'})[os] || 'monitor'
