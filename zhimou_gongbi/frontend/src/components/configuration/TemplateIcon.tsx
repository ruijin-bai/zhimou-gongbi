import type {ReactNode} from 'react'
type Kind='document'|'search'|'apply'|'bridge'|'bars'|'arrow'|'plus'|'check'
export default function TemplateIcon({name}:{name:Kind}){
 const document=<><path d="M5 2h9l5 5v15H5Z"/><path d="M14 2v6h5M8 12h7M8 16h7"/></>
 const paths:Record<Kind,ReactNode>={document,search:<>{document}<circle cx="15" cy="16" r="4" fill="var(--tp-icon-surface,white)"/><path d="m18 19 3 3"/></>,apply:<>{document}<path d="m10 18 3 3 7-7"/></>,bridge:<><path d="M2 15h20M5 4v17M19 4v17M12 8v7M8 11v4M16 11v4M2 12c3 0 3-6 3-8 0 9 14 9 14 0 0 2 0 8 3 8"/></>,bars:<><rect x="3" y="13" width="4" height="9" rx=".5"/><rect x="10" y="8" width="4" height="14" rx=".5"/><rect x="17" y="2" width="4" height="20" rx=".5"/></>,arrow:<path d="M3 12h18m-6-6 6 6-6 6"/>,plus:<><circle cx="12" cy="12" r="9"/><path d="M12 7v10M7 12h10"/></>,check:<><circle cx="12" cy="12" r="9"/><path d="m7 12 3 3 7-7"/></>}
 return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>
}
