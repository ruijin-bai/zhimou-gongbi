type Name = 'report' | 'link' | 'progress' | 'shield' | 'folder' | 'database' | 'brain' | 'search' | 'pin' | 'person' | 'settings' | 'arrow' | 'external' | 'chevron' | 'report-check'
const paths: Record<Name, string> = {
 'report-check':'M5 2h9l5 5v5M5 2v20h8M14 2v6h5M8 12h5M8 16h3m3 2 3 3 5-7',
 report:'M5 2h9l5 5v15H5ZM14 2v6h5M8 12h8M8 16h8M8 19h5',
 link:'m9 15 6-6M8 17l-1 1a4 4 0 0 1-6-6l5-5a4 4 0 0 1 6 0m0 10a4 4 0 0 0 6 0l5-5a4 4 0 0 0-6-6l-1 1',
 progress:'M3 21V12h4v9M10 21V7h4v14M17 21V3h4v18M2 21h20',
 shield:'m12 2 9 4v6c0 5-5 8-9 10-4-2-9-5-9-10V6Zm-4 10 3 3 5-6',
 folder:'M2 6V3h7l3 3h10v15H2ZM2 9h20',
 database:'M3 6c0-5 18-5 18 0v12c0 5-18 5-18 0ZM3 6c0 5 18 5 18 0M3 12c0 5 18 5 18 0',
 brain:'M12 3v18M12 5C10 0 4 2 5 6 0 7 1 13 4 14 1 19 7 23 12 19M12 5c2-5 8-3 7 1 5 1 4 7 1 8 3 5-3 9-8 5M5 6l3 2M4 14l4-2M19 6l-3 2M20 14l-4-2',
 search:'M15 15l6 6M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0',
 pin:'M12 22S4 13 4 9a8 8 0 1 1 16 0c0 4-8 13-8 13ZM15 9a3 3 0 1 1-6 0 3 3 0 0 1 6 0',
 person:'M16 6a4 4 0 1 1-8 0 4 4 0 0 1 8 0M4 22v-4a8 8 0 0 1 16 0v4Z',
 settings:'m10 2 4 0 1 3 3 1 3-1 2 4-2 2v3l2 2-2 4-3-1-3 1-1 3h-4l-1-3-3-1-3 1-2-4 2-2v-3L1 9l2-4 3 1 3-1ZM16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0',
 arrow:'M3 12h18m-6-6 6 6-6 6', external:'M6 18 18 6M8 6h10v10', chevron:'m5 9 7 7 7-7',
}
export function AutomationStatusIcon({kind}:{kind:'ready'|'waiting'|'failed'}) {
 return <svg viewBox="0 0 32 32" aria-hidden="true">{kind==='waiting'?<><circle cx="16" cy="10" r="6" fill="currentColor"/><path d="M5 28v-3a11 11 0 0 1 22 0v3Z" fill="currentColor"/></>:<><circle cx="16" cy="16" r="13" fill="currentColor"/><circle cx="16" cy="16" r="15" fill="none" stroke="currentColor" opacity=".14"/><path d={kind==='ready'?'m9 16 5 5 9-10':'M16 9v9m0 5h.01'} fill="none" stroke="white" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round"/></>}</svg>
}
export function AutomationIcon({name}:{name:Name}){if(name==='arrow')return <svg viewBox="0 0 32 20" aria-hidden="true"><path d="M1 9h22V4l8 6-8 6v-5H1Z" fill="currentColor"/></svg>;return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[name]}/></svg>}
