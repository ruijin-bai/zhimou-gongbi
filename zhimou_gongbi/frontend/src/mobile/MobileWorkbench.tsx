import { useEffect, useRef, useState, type ReactNode } from 'react'
import { MobileIcon, type MobileIconName } from './WorkbenchIcon'
import type { Project } from './types'

export type WorkTab = 'home' | 'capture' | 'issues' | 'profile'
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
export function MobileHeader({projects, projectId, onProject, location, demo = false, disabled = false, online = true, onNotifications}: {projects: Project[]; projectId: string; onProject: (id: string) => void; location: string; demo?: boolean; disabled?: boolean; online?: boolean; onNotifications: () => void}) {
 return <><header className="mw-brand"><div><MobileIcon name="eye"/><strong>智眸 · 工笔</strong></div><button type="button" aria-label="查看办理提醒" onClick={onNotifications}><MobileIcon name="bell"/></button></header>
 <section className="mw-context"><div><MobileIcon name="building"/><select aria-label="当前项目" value={projectId} disabled={disabled} onChange={event => onProject(event.target.value)}>{!projects.length && <option value="">暂无可用项目</option>}{projects.map(project => <option key={project.id} value={project.id}>{project.name}</option>)}</select>{demo && <span>示例</span>}{!online && <span className="mw-offline">离线</span>}</div><p><MobileIcon name="pin"/>当前位置：{location || '尚未选择施工部位'}</p></section></>
}
export function MobileBottomNav({tab, onTab, disabled = false, canCapture = true}: {tab: WorkTab; onTab: (tab: WorkTab) => void; disabled?: boolean; canCapture?: boolean}) {
 const entries: {id: WorkTab; label: string; icon: MobileIconName}[] = [{id:'home',label:'待办',icon:'todo'},{id:'capture',label:'采集',icon:'camera'},{id:'issues',label:'问题',icon:'shield'},{id:'profile',label:'我的',icon:'user'}]
 return <nav className="mw-bottom-nav" aria-label="手机工作导航">{entries.map(item => <button key={item.id} type="button" className={tab === item.id ? 'selected' : ''} aria-current={tab === item.id ? 'page' : undefined} disabled={disabled || (item.id === 'capture' && !canCapture)} onClick={() => onTab(item.id)}><MobileIcon name={item.id === 'home' && tab === 'home' ? 'todoFilled' : item.icon}/><span>{item.label}</span></button>)}</nav>
}
export function MobileHome({tasks, queueCount, queueUnit = '条', loading = false, error = '', scopeNote, canCapture = true, onCapture, onDaily, onVoice, onQueue, onTask, onPreview, onRefresh}: {tasks: MobileTodo[]; queueCount: number; queueUnit?: string; loading?: boolean; error?: string; scopeNote?: string; canCapture?: boolean; onCapture: () => void; onDaily: () => void; onVoice: () => void; onQueue: () => void; onTask: (task: MobileTodo) => void; onPreview: (task: MobileTodo) => void; onRefresh?: () => void}) {
 const [filter, setFilter] = useState<'all' | 'today' | 'overdue'>('all'), [expanded, setExpanded] = useState(false)
 const rows = tasks.filter(task => filter === 'all' || (filter === 'today' ? task.today : task.overdue))
 const visible = expanded ? rows : rows.slice(0, 3)
 return <section className="mw-home"><div className="mw-home-heading"><h1>我的待办</h1><p>拍照留证，按待办完成现场工作</p></div>
  <div className="mw-primary-actions"><button className="mw-camera-action" type="button" disabled={!canCapture} onClick={onCapture}><MobileIcon name="upload"/><span><b>拍照采集</b><small>{canCapture ? '拍照后可语音补充' : '当前岗位无采集权限'}</small></span></button><button type="button" onClick={onDaily}><MobileIcon name="diary"/><span><b>填写日报</b><small>支持语音转文字</small></span></button></div>
  <button type="button" className="mw-voice-entry" disabled={!canCapture} onClick={onVoice}><span className="mw-icon-tile"><MobileIcon name="mic"/></span><span><b>语音记录现场情况</b><small>转成文字，确认后提交</small></span><MobileIcon name="chevron"/></button>
  <button type="button" className="mw-queue-strip" onClick={onQueue}><MobileIcon name="upload"/><span>待上传 <b>{queueCount}</b> {queueUnit}</span><span>查看 <MobileIcon name="chevron"/></span></button>
  <div className="mw-task-tabs" role="group" aria-label="筛选待办">{([{id:'all',label:'全部',count:tasks.length},{id:'today',label:'今日到期',count:tasks.filter(t => t.today).length},{id:'overdue',label:'已超期',count:tasks.filter(t => t.overdue).length}] as const).map(item => <button key={item.id} type="button" aria-pressed={filter === item.id} className={filter === item.id ? 'selected' : ''} onClick={() => {setFilter(item.id); setExpanded(false)}}>{item.label} {loading || error ? '—' : item.count}</button>)}</div>
  {scopeNote && <p className="mw-scope-note">{scopeNote}</p>}
  {loading ? <p className="mw-empty" role="status">正在核实当前项目待办…</p> : error ? <div className="mw-empty" role="alert"><p>{error}</p><button type="button" onClick={onRefresh}>重新读取</button></div> : <>
   {!rows.length && <p className="mw-empty">{tasks.length ? '此筛选下暂无待办' : '当前无待办事项'}</p>}
   <div className="mw-task-list">{visible.map(task => <article className={`mw-task-card ${task.photo ? 'featured' : ''} ${task.overdue ? 'overdue' : ''}`} key={task.id}>
    <header><span className={`mw-badge ${task.tone}`}>{task.status}</span><time className={task.overdue ? 'red' : ''}>{task.due}</time></header>
    {task.photo ? <><h2>{task.title}</h2><div className="mw-featured-detail"><button className="mw-photo-button" type="button" aria-label="放大原问题影像" onClick={() => onPreview(task)}><img src={task.photo} alt="原问题施工影像（示例）"/></button><div><p>位置：{task.location}</p><p>{task.detail}</p></div></div><footer><button className="mw-voice-inline" type="button" onClick={() => onTask({...task,action:'voice'})}><MobileIcon name="mic"/>语音说明整改</button><button className="primary-button" type="button" onClick={() => onTask(task)}><MobileIcon name="cameraFilled"/>{task.action}</button></footer></> : <div className="mw-task-body"><span className="mw-icon-tile"><MobileIcon name={task.kind === 'image' ? 'photo' : task.kind === 'daily' ? 'note' : 'shield'}/></span><div><h2>{task.title}</h2><p>{task.detail}</p>{task.source && <p>{task.source}</p>}{task.kind === 'daily' && <button className="mw-voice-inline" type="button" onClick={() => onTask({...task,action:'voice'})}><MobileIcon name="mic"/>可语音补充说明</button>}</div><button className="secondary-button" type="button" onClick={() => onTask(task)}>{task.action}</button></div>}
   </article>)}</div>
   {rows.length > 3 && <button className="mw-view-all" type="button" onClick={() => setExpanded(value => !value)}>{expanded ? '收起列表' : `查看全部 ${rows.length} 项`}<MobileIcon name="chevron"/></button>}
  </>}
 </section>
}
export function MobilePageTitle({title, onBack, end}: {title: string; onBack: () => void; end?:ReactNode}) {
 return <header className="mw-page-title"><button type="button" aria-label="返回待办首页" onClick={onBack}><MobileIcon name="back"/></button><h1>{title}</h1>{end}</header>
}
