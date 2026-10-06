type Name='calendar'|'report'|'pie'|'trend'|'bell'|'check'|'cube'|'calculator'|'alert'|'arrow'|'info'|'chevron'|'external'
const paths:Record<Name,string>={
 calendar:'M4 5h16v16H4ZM4 9h16M8 2v6M16 2v6m-8 6 2 2 5-5',
 report:'M5 2h9l5 5v15H5ZM14 2v6h5M8 12h8M8 16h8M8 19h5',
 pie:'M12 2v10h10A10 10 0 0 0 12 2ZM8 3a10 10 0 1 0 13 13H8Z',
 trend:'M3 3v18h19M6 15l5-5 4 3 6-8M17 5h4v4',
 bell:'M5 17h14l-2-3V9a5 5 0 0 0-10 0v5ZM10 21h4M12 2v2',
 check:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0Zm-15 0 3 3 7-7',
 cube:'m12 2 10 5v10l-10 5L2 17V7Zm0 10v10M2 7l10 5 10-5',
 calculator:'M5 2h14v20H5ZM8 5h8v4H8ZM8 13h3m-1.5-1.5v3M14 13h3M8 18l3-3m-3 0 3 3M14 16h3m-3 2h3',
 alert:'m12 2 10 19H2ZM12 9v5m0 3h.01',
 arrow:'M3 12h18m-6-5 6 5-6 5',info:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM12 11v6m0-10h.01',chevron:'m9 5 7 7-7 7',external:'M6 18 18 6M8 6h10v10'
}
export default function ProgressRuleIcon({name}:{name:Name}){return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[name]}/></svg>}
export function ProgressSummaryIcon({kind}:{kind:number}){return <svg viewBox="0 0 48 48" aria-hidden="true"><circle cx="24" cy="24" r="23" fill="currentColor"/><circle cx="24" cy="24" r="18" fill="white" opacity=".06"/>{kind===0?<path d="m13 24 7 7 15-16" stroke="white" strokeWidth="2.7" fill="none" strokeLinecap="round" strokeLinejoin="round"/>:kind===1?<><path d="m24 12 12 22H12Z" fill="white"/><path d="M24 20v7m0 3h.01" stroke="#f49a0a" strokeWidth="2" strokeLinecap="round"/></>:<path d="M16 13h12l5 5v17H16ZM28 13v6h5M20 23h9M20 27h9M20 31h6" stroke="white" strokeWidth="1.8" fill="none" strokeLinejoin="round"/>}</svg>}
