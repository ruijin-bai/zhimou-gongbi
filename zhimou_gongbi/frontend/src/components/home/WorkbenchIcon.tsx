import type { CSSProperties, ReactNode } from 'react'

type IconName = 'home' | 'camera' | 'report' | 'shield' | 'progress' | 'folder' | 'settings' | 'photo' | 'microphone' | 'note' | 'send' | 'check' | 'clock' | 'minus' | 'info' | 'people' | 'excavator' | 'warning' | 'calendar'
const paths: Record<IconName, ReactNode> = {
 check: <path d="m6 12 4 4 8-9"/>,
 clock: <><circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 3"/></>,
 minus: <path d="M7 12h10"/>,
 info: <><circle cx="12" cy="12" r="10"/><path d="M12 11v6M12 7h.01"/></>,
 people: <><circle cx="12" cy="6" r="3"/><circle cx="4" cy="9" r="2"/><circle cx="20" cy="9" r="2"/><path d="M6 22v-6a6 6 0 0 1 12 0v6M1 21v-6a3 3 0 0 1 4-3M23 21v-6a3 3 0 0 0-4-3"/></>,
 excavator: <><rect x="2" y="18" width="14" height="4" rx="2"/><path d="M4 18V9h6l3 9M5 10v5h6M11 10l5-7 4 9-3 5h5l-2-5M9 18h6"/></>,
 warning: <><path d="m12 2 10 19H2Z" fill="currentColor" stroke="none"/><path d="M12 8v6M12 17h.01" stroke="white" strokeWidth="2"/></>,
 calendar: <><rect x="3" y="5" width="18" height="17" rx="2"/><path d="M7 2v6M17 2v6M3 11h18m-13 5 3 3 5-5"/></>,
 home: <><path d="m3 11 9-8 9 8v10h-6v-7H9v7H3Z" fill="currentColor" stroke="none"/><path d="M9 21v-7h6v7" stroke="none"/></>,
 camera: <><path d="M3 7h4l2-3h6l2 3h4v14H3Z"/><circle cx="12" cy="13" r="4"/></>,
 report: <><path d="M5 2h9l5 5v15H5Z"/><path d="M14 2v6h5M8 12h8M8 15h8M8 18h5"/></>,
 shield: <><path d="m12 2 9 4v6c0 5-5 8-9 10-4-2-9-5-9-10V6Z"/><path d="m8 12 3 3 5-6"/></>,
 progress: <><path d="M3 22V13h4v9M10 22V7h4v15M17 22V2h4v20M2 22h20"/></>,
 folder: <><path d="M2 6V3h7l3 3h10v16H2Z"/><path d="M2 9h20"/></>,
 settings: <><path d="m10 2 4 0 1 3 3 1 3-1 2 4-2 2v3l2 2-2 4-3-1-3 1-1 3h-4l-1-3-3-1-3 1-2-4 2-2v-3L1 9l2-4 3 1 3-1Z"/><circle cx="12" cy="12" r="4"/></>,
 photo: <><rect x="3" y="3" width="18" height="18" rx="1"/><circle cx="8" cy="8" r="2"/><path d="m4 18 5-6 4 4 3-5 5 7"/></>,
 microphone: <><rect x="9" y="2" width="6" height="13" rx="3"/><path d="M6 10v2a6 6 0 0 0 12 0v-2M12 18v4M8 22h8"/></>,
 note: <><path d="M5 2h9l5 5v15H5Z"/><path d="M14 2v6h5M8 12h8M8 15h8M8 18h5"/></>,
 send: <><path d="M2 10 22 2l-8 20-4-9Z" fill="currentColor"/><path d="m10 13 8-7" stroke="#103654"/></>,
}
export function WorkbenchIcon({ name, className, style }: { name: IconName; className?: string; style?: CSSProperties }) {
 return <svg className={className} style={style} width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinejoin="round" strokeLinecap="round" aria-hidden="true">{paths[name]}</svg>
}
export function ReportOutcomeIcon({ weekly = false }: { weekly?: boolean }) {
 return <svg className="wb-outcome-icon" width="44" height="48" viewBox="0 0 44 48" aria-hidden="true">
  {weekly ? <><rect x="4" y="5" width="32" height="37" rx="5" fill="#00a3a5"/><rect x="8" y="2" width="31" height="37" rx="4" fill="#00b3b7" opacity=".2"/><path d="M14 15h14M14 24h14M14 33h14M10 15h1M10 24h1M10 33h1M27 10h5v23h-5" fill="none" stroke="white" strokeWidth="2.4" strokeLinecap="round"/></> : <><path d="M5 4h20l11 11v27H5Z" fill="#073562"/><path d="M25 4v12h11" fill="#40749a"/><path d="M13 26h15M13 31h15M13 36h10M13 13v5h4" fill="none" stroke="white" strokeWidth="2.2"/></>}
 </svg>
}
