import './bottomNav.css'
import './homeReference.css'
import './homeEntry.css'
import './brandHeader.css'
import {VoiceSceneIcon} from './VoiceSceneIcon'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { MobileIcon, type MobileIconName } from './WorkbenchIcon'
import type { Project } from './types'

function HomeIcon({name}: {name: MobileIconName}) {
 const asset = name === 'camera' || name === 'cameraFilled' ? '/assets/mobile-nav-v3/capture.svg' : name === 'photo' ? '/assets/mobile-message-icons-v2/photo.svg' : name === 'chevron' ? '/assets/mobile-message-icons-v2/right.svg' : undefined
 if(asset) return <span aria-hidden="true" className={`mh-icon mh-icon-${name}`} style={{maskImage:`url(${asset})`,WebkitMaskImage:`url(${asset})`}}/>
 if(name === 'diary' || name === 'note') return <svg className="mh-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M13 3H5v18h7M13 3v6h6l-6-6ZM8 12h5M8 16h2M14 21l3-1 5-5-2-2-5 5-1 3ZM18 15l2 2"/></svg>
 if(name === 'mic') return <VoiceSceneIcon/>
 if(name === 'upload') return <svg className="mh-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M7 19H5a4 4 0 0 1 0-8 7 7 0 0 1 13-2 5 5 0 0 1 1 10h-2M12 21V11m-4 4 4-4 4 4"/></svg>
 return <MobileIcon name={name}/>
}

export type WorkTab = 'home' | 'circle' | 'capture' | 'issues' | 'profile'
export interface MobileTodo {
 id: string; title: string; status: string; tone: 'red' | 'blue' | 'amber'
 due: string; overdue: boolean; today: boolean; detail: string; source: string
 action: string; kind: 'issue' | 'image' | 'daily'; photo?: string; location?: string
}
export function MobileSheet({title, children, onClose}: {title: string; children: ReactNode; onClose: () => void}) {
 const dialog = useRef<HTMLDialogElement>(null)
 useEffect(() => {const focus = document.activeElement as HTMLElement | null; dialog.current?.showModal(); return () => {dialog.current?.close(); focus?.focus()}}, [])
 return <dialog ref={dialog} className="mw-dialog" aria-label={title} onCancel={event => {event.preventDefault(); onClose()}}><header><h2>{title}</h2><button type="button" aria-label="关闭弹窗" onClick={onClose}><MobileIcon name="close"/></button></header>{children}</dialog>
}
export function MobileHeader({projects, projectId, onProject, location, demo = false, disabled = false, online = true, circle = false, unreadCount, onNotifications}: {projects: Project[]; projectId: string; onProject: (id: string) => void; location: string; demo?: boolean; disabled?: boolean; online?: boolean; circle?: boolean; unreadCount?:number|null; onNotifications: () => void}) {
 return <><div className={circle ? "mm-cover" : "mw-header-shell"}><header className="mw-brand"><div><img className="mw-brand-art" src="/assets/mobile-reference-v1/brand.png" alt=""/><strong>智眸 · 工笔</strong></div><button type="button" aria-label="查看办理提醒" onClick={onNotifications}><MobileIcon name="bell"/>{unreadCount!==undefined&&unreadCount!==null&&unreadCount>0&&<span className="mn-badge">{unreadCount>99?"99+":unreadCount}</span>}</button></header>{circle && <div className="mm-cover-title"><h1>现场圈</h1><p>分享现场进展，交流施工情况。</p></div>}</div>
 <section className="mw-context"><div><MobileIcon name="building"/><select aria-label="当前项目" value={projectId} disabled={disabled} onChange={event => onProject(event.target.value)}>{!projects.length && <option value="">暂无可用项目</option>}{projects.map(project => <option key={project.id} value={project.id}>{project.name}</option>)}</select>{demo && <span>示例</span>}{!online && <span className="mw-offline">离线</span>}</div><p><MobileIcon name="pin"/>当前位置：{location || '尚未选择施工部位'}</p></section></>
}
export function MobileBottomNav({tab, onTab, disabled = false, canCapture = true}: {tab: WorkTab; onTab: (tab: WorkTab) => void; disabled?: boolean; canCapture?: boolean}) {
 const entries: {id: WorkTab; label: string; icon: MobileIconName}[] = [{id:'home',label:'首页',icon:'home'},{id:'circle',label:'现场圈',icon:'gallery'},{id:'capture',label:'采集',icon:'camera'},{id:'issues',label:'问题',icon:'shield'},{id:'profile',label:'我的',icon:'user'}]
 return <nav className="mw-bottom-nav" aria-label="手机工作导航">{entries.map(item => <button key={item.id} type="button" className={`${item.id === 'capture' ? 'mw-nav-capture' : ''} ${tab === item.id ? 'selected' : ''}`} aria-current={tab === item.id ? 'page' : undefined} disabled={disabled || (item.id === 'capture' && !canCapture)} onClick={() => onTab(item.id)}><span className="mw-nav-icon"><span aria-hidden="true" className={`mw-nav-symbol mw-nav-symbol-${item.id}`}/></span><span>{item.label}</span></button>)}</nav>
}
export function MobileHome({tasks, queueCount, queueUnit = '条', loading = false, error = '', scopeNote, canCapture = true, onCapture, onUploadFiles, onManual, onDaily, onVoice, onQueue, onTask, onPreview, onRefresh}: {tasks: MobileTodo[]; queueCount: number; queueUnit?: string; loading?: boolean; error?: string; scopeNote?: string; canCapture?: boolean; onCapture: () => void; onUploadFiles: () => void; onManual: () => void; onDaily: () => void; onVoice: () => void; onQueue: () => void; onTask: (task: MobileTodo) => void; onPreview: (task: MobileTodo) => void; onRefresh?: () => void}) {
 const [filter, setFilter] = useState<'all' | 'today' | 'overdue'>('all'), [expanded, setExpanded] = useState(false)
 const rows = tasks.filter(task => filter === 'all' || (filter === 'today' ? task.today : task.overdue))
 const visible = expanded ? rows : rows.slice(0, 3)
 return <section className="mw-home"><div className="mw-home-heading"><div><h1>现场工作</h1><p>拍照留证，让现场工作有据可查</p></div><span className="mw-home-count">待办 <b>{loading || error ? '—' : tasks.length}</b> 项</span></div>
  <div className="mw-entry-hierarchy">
   <button className="mw-entry-camera" type="button" disabled={!canCapture} onClick={onCapture}><img className="mw-entry-art" src="/assets/mobile-home-entry-v2/camera.png" alt=""/><span><b>拍照采集</b><small>{canCapture ? '拍清现场，留存施工证据' : '当前岗位无采集权限'}</small></span></button>
   <div className="mw-entry-shortcuts">
    <button type="button" aria-label="语音记录现场" disabled={!canCapture} onClick={onVoice}><img className="mw-entry-art" src="/assets/mobile-home-entry-v3/voice.png" alt=""/><b>语音记录</b><small>说完转文字</small></button>
    <button type="button" disabled={!canCapture} onClick={onUploadFiles}><img className="mw-entry-art" src="/assets/mobile-home-entry-v3/upload.png" alt=""/><b>上传文件</b><small>图片、视频、Word、PDF</small></button>
    <button type="button" disabled={!canCapture} onClick={onManual}><img className="mw-entry-art" src="/assets/mobile-home-entry-v3/manual.png" alt=""/><b>手动录入</b><small>记录现场情况</small></button>
   </div>
   <div className="mw-entry-tools"><button type="button" className="mw-entry-queue" onClick={onQueue}><img className="mw-entry-art" src="/assets/mobile-home-entry-v3/upload.png" alt=""/><span>待上传 <b>{queueCount}</b> {queueUnit}</span><HomeIcon name="chevron"/></button><button type="button" aria-label="填写日报 支持语音转文字" onClick={onDaily}><img className="mw-entry-art" src="/assets/mobile-home-entry-v3/manual.png" alt=""/><span>填写日报</span><HomeIcon name="chevron"/></button></div>
  </div>
  <div className="mw-tasks-heading"><h2>我的待办</h2><span>按事项完成现场工作</span></div>
  <div className="mw-task-tabs" role="group" aria-label="筛选待办">{([{id:'all',label:'全部',count:tasks.length},{id:'today',label:'今日到期',count:tasks.filter(t => t.today).length},{id:'overdue',label:'已超期',count:tasks.filter(t => t.overdue).length}] as const).map(item => <button key={item.id} type="button" aria-pressed={filter === item.id} className={filter === item.id ? 'selected' : ''} onClick={() => {setFilter(item.id); setExpanded(false)}}>{item.label} {loading || error ? '—' : item.count}</button>)}</div>
  {scopeNote && <p className="mw-scope-note">{scopeNote}</p>}
  {loading ? <p className="mw-empty" role="status">正在核实当前项目待办…</p> : error ? <div className="mw-empty" role="alert"><p>{error}</p><button type="button" onClick={onRefresh}>重新读取</button></div> : <>
   {!rows.length && <p className="mw-empty">{tasks.length ? '此筛选下暂无待办' : '当前无待办事项'}</p>}
   <div className="mw-task-list">{visible.map(task => <article className={`mw-task-card ${task.photo ? 'featured' : ''} ${task.overdue ? 'overdue' : ''}`} key={task.id}>
    <header><span className={`mw-badge ${task.tone}`}>{task.status}</span><time className={task.overdue ? 'red' : ''}>{task.due}</time></header>
    {task.photo ? <><h2>{task.title}</h2><div className="mw-featured-detail"><button className="mw-photo-button" type="button" aria-label="放大原问题影像" onClick={() => onPreview(task)}><img src={task.photo} alt="原问题施工影像（示例）"/></button><div><p>位置：{task.location}</p><p>{task.detail}</p></div></div><footer><button className="mw-voice-inline" type="button" onClick={() => onTask({...task,action:'voice'})}><HomeIcon name="mic"/>语音说明整改</button><button className="primary-button" type="button" onClick={() => onTask(task)}><HomeIcon name="cameraFilled"/>{task.action}</button></footer></> : <div className="mw-task-body"><span className="mw-icon-tile"><HomeIcon name={task.kind === 'image' ? 'photo' : task.kind === 'daily' ? 'note' : 'shield'}/></span><div><h2>{task.title}</h2><p>{task.detail}</p>{task.source && <p>{task.source}</p>}{task.kind === 'daily' && <button className="mw-voice-inline" type="button" onClick={() => onTask({...task,action:'voice'})}><HomeIcon name="mic"/>可语音补充说明</button>}</div><button className="secondary-button" type="button" onClick={() => onTask(task)}>{task.action}</button></div>}
   </article>)}</div>
   {rows.length > 3 && <button className="mw-view-all" type="button" onClick={() => setExpanded(value => !value)}>{expanded ? '收起列表' : `查看全部 ${rows.length} 项`}<HomeIcon name="chevron"/></button>}
  </>}
 </section>
}
export function MobilePageTitle({title, onBack, end}: {title: string; onBack: () => void; end?:ReactNode}) {
 return <header className="mw-page-title"><button type="button" aria-label="返回待办首页" onClick={onBack}><MobileIcon name="back"/></button><h1>{title}</h1>{end}</header>
}
