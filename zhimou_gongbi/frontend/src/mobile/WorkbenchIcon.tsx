import type { ReactNode } from 'react'
export type MobileIconName = 'home' | 'gallery' | 'uploadFilled' | 'diary' | 'cameraFilled' | 'todoFilled' | 'eye' | 'bell' | 'building' | 'pin' | 'upload' | 'camera' | 'note' | 'mic' | 'photo' | 'todo' | 'shield' | 'user' | 'chevron' | 'back' | 'close' | 'check' | 'refresh'
const paths: Record<MobileIconName, ReactNode> = {
 home: <><path d="m3 10 9-7 9 7M5 9v12h14V9M9 21v-8h6v8"/></>,
 gallery: <><path d="M7 3h13a1 1 0 0 1 1 1v12M4 7h12a1 1 0 0 1 1 1v13H3V8a1 1 0 0 1 1-1Z"/><circle cx="7" cy="11" r="1.3"/><path d="m4 19 4-5 3 3 2-2 3 4"/></>,
 uploadFilled: <><path fill="currentColor" stroke="none" d="M6 20a5 5 0 0 1-1-9.9A7 7 0 0 1 18 8a6 6 0 0 1 0 12Z"/><path d="M12 18V9m-4 4 4-4 4 4" stroke="var(--mc-upload-arrow,#006bff)" strokeWidth="2.2"/></>,
 diary: <><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h5M14 2v6h5M14 2l5 5M8 12h5M8 16h2"/><path d="m14 21 2.7-.7 6-6a1.8 1.8 0 0 0-2.6-2.6l-6 6ZM19 14l2.6 2.6"/></>,
 cameraFilled: <><path fill="currentColor" stroke="none" d="M4 6h3l1.5-2h7L17 6h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2Z"/><circle cx="12" cy="14" r="5" fill="white" stroke="none"/><circle cx="12" cy="14" r="2.6" stroke="none" fill="var(--mw-blue, #006bff)"/></>,
 todoFilled: <><path fill="currentColor" stroke="none" d="M6 4H4a2 2 0 0 0-2 2v15a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2h-2v3H6Z"/><rect x="7" y="1" width="10" height="5" rx="1.7" fill="currentColor" stroke="none"/><path d="m7 14 3 3 7-7" stroke="white" strokeWidth="2.6"/></>,
 eye: <><path d="M2 12c5-9 15-9 20 0-5 9-15 9-20 0Z"/><circle cx="12" cy="12" r="4" fill="currentColor"/><circle cx="13" cy="10.5" r="1.1" fill="white" stroke="none"/><path d="m17 19 5-4"/></>,
 bell: <><path d="M5 17h14l-2-3V9a5 5 0 0 0-10 0v5Zm5 3h4M12 2v2"/></>,
 building: <><path d="M4 22V3h11v19M15 11h5v11M2 22h20M8 7h3M8 11h3M8 15h3M8 22v-3h3v3"/></>,
 pin: <><path d="M19 10c0 5-7 12-7 12S5 15 5 10a7 7 0 0 1 14 0Z"/><circle cx="12" cy="10" r="2.5"/></>,
 upload: <><path d="M6 18H5a4 4 0 0 1-.2-8 7 7 0 0 1 13.6-1A4.5 4.5 0 0 1 19 18h-1M12 21V10m-4 4 4-4 4 4"/></>,
 camera: <><path d="M3 7h4l2-3h6l2 3h4v14H3Z"/><circle cx="12" cy="13" r="4"/></>,
 note: <><path d="M4 2h10l5 5v15H4ZM14 2v6h5M8 12h7M8 16h7M8 19h4"/></>,
 mic: <><rect x="9" y="2" width="6" height="13" rx="3"/><path d="M6 10v2a6 6 0 0 0 12 0v-2M12 18v4M8 22h8"/></>,
 photo: <><rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8" cy="8" r="1.8"/><path d="m4 18 5-6 4 4 3-5 5 7"/></>,
 todo: <><path d="M8 4H4v18h16V4h-4"/><rect x="8" y="2" width="8" height="4" rx="1"/><path d="m8 14 3 3 6-7"/></>,
 shield: <><path d="m12 2 9 4v6c0 5-5 8-9 10-4-2-9-5-9-10V6Z"/><path d="M12 7v6m0 4h.01"/></>,
 user: <><circle cx="12" cy="7" r="4"/><path d="M4 22v-3a8 8 0 0 1 16 0v3Z"/></>,
 chevron: <path d="m9 5 7 7-7 7"/>, back: <path d="m15 5-7 7 7 7"/>,
 close: <path d="m6 6 12 12M6 18 18 6"/>, check: <path d="m5 12 5 5L20 6"/>,
 refresh: <><path d="M21 8V3l-3 3a9 9 0 1 0 3 11M16 8h5"/></>,
}
export function MobileIcon({name, className}: {name: MobileIconName; className?: string}) {
 const generated: Partial<Record<MobileIconName,string>> = {home:'home',gallery:'gallery',camera:'camera',cameraFilled:'camera',shield:'shield',user:'user',bell:'bell',mic:'mic',upload:'upload',diary:'diary',note:'diary',building:'building',pin:'pin',chevron:'chevron',photo:'gallery'}
 if (generated[name]) return <span aria-hidden="true" className={`mw-generated-icon ${className || ''}`} style={{maskImage:`url(/assets/mobile-reference-v1/${generated[name]}.png)`,WebkitMaskImage:`url(/assets/mobile-reference-v1/${generated[name]}.png)`}}/>
 return <svg className={className} viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>
}
