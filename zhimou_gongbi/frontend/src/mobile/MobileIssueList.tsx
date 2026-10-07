import { useEffect, useState, type ReactNode } from 'react'
import { MobileIcon } from './WorkbenchIcon'

export interface IssueListItem {
 id: string; title: string; code?: string; category: string; status: string
 group: 'todo' | 'progress' | 'done'; overdue?: boolean; deadline: string
 location: string; detail: string; image?: ReactNode; nextStep?: string
 action: string; onOpen: () => void
}
type ListView = {tab: IssueListItem['group']; filters: boolean; category: string; overdue: boolean; scroll: number}
const initialView: ListView = {tab:'todo',filters:false,category:'全部',overdue:false,scroll:0}
function readView(key: string): ListView {
 try {
  const value = JSON.parse(sessionStorage.getItem(key) || 'null')
  if (!value) return initialView
  return {tab:['todo','progress','done'].includes(value.tab)?value.tab:'todo', filters:value.filters===true,category:['全部','安全','质量','其他'].includes(value.category)?value.category:'全部',overdue:value.overdue===true,scroll:typeof value.scroll==='number'&&Number.isFinite(value.scroll)?Math.max(0,value.scroll):0}
 } catch {return initialView}
}
export default function MobileIssueList({items,role,demo=false,onAll,all=false,scope}:{items:IssueListItem[];role:string;demo?:boolean;onAll?:()=>void;all?:boolean;scope:string}) {
 const key = `zhimou:mobile:issue-view:v1:${scope}:${all?'project':'personal'}`
 const [view,setView] = useState(()=>readView(key))
 const {tab,filters,category,overdue} = view
 const filtered = category!=='全部'||overdue
 const visible=items.filter(item=>(all||item.group===tab)&&(category==='全部'||item.category===category)&&(!overdue||item.overdue)).sort((a,b)=>Number(!!b.overdue)-Number(!!a.overdue))
 const persist=(value:ListView)=>{try{sessionStorage.setItem(key,JSON.stringify(value))}catch{/* View preferences never block business operations. */}}
 const change=(patch:Partial<ListView>)=>{const next={...view,...patch,scroll:0};setView(next);persist(next)}
 const clear=()=>change({category:'全部',overdue:false})
 const open=(item:IssueListItem)=>{persist({...view,scroll:window.scrollY});item.onOpen()}
 useEffect(()=>{const frame=requestAnimationFrame(()=>window.scrollTo({top:readView(key).scroll,behavior:'auto'}));return()=>cancelAnimationFrame(frame)},[key])
 return <section className="mi-list">
  <div className="mi-toolbar"><div><h1>{all?'项目问题':'我的问题'}</h1><p>{all?'查看当前项目可访问的问题':'先处理与我有关的事项'}</p></div><button type="button" aria-expanded={filters} className={filtered?'mi-filter-active':''} onClick={()=>change({filters:!filters})}><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><path d="M4 7h16M4 17h16M8 4v6M16 14v6"/><circle cx="8" cy="7" r="2" fill="white"/><circle cx="16" cy="17" r="2" fill="white"/></svg>筛选{filtered&&<i/>}</button></div>
  {!all&&<div className="mi-tabs" role="group" aria-label="问题状态">{(['todo','progress','done'] as const).map((value,i)=><button type="button" key={value} aria-pressed={tab===value} onClick={()=>change({tab:value})}>{['待我处理','处理中','已完成'][i]} <b>{items.filter(item=>item.group===value).length}</b></button>)}</div>}
  {filters&&<div className="mi-filters"><label>类别<select value={category} onChange={e=>change({category:e.target.value})}><option>全部</option><option>安全</option><option>质量</option><option>其他</option></select></label><label><input type="checkbox" checked={overdue} onChange={e=>change({overdue:e.target.checked})}/>只看超期</label></div>}
  {filtered&&<div className="mi-filter-summary" role="status"><span>{category!=='全部'?category+' · ':''}{overdue?'仅超期 · ':''}找到 {visible.length} 项</span><button type="button" onClick={clear}>清除筛选</button></div>}
  <p className="mi-role"><MobileIcon name="user"/>{demo?'当前示例岗位':'当前办理岗位'}：{role}</p>
  <div className="mi-cards">{visible.map(item=><article className="mi-card" key={item.id}>
   <header><span className={`mi-status ${item.overdue?'late':''}`}>{item.overdue?'已超期':item.status}</span><time className={`mi-deadline ${item.overdue?'late':''}`}>{item.deadline}</time></header>
   <div className="mi-title"><h2>{item.title}</h2><span className={`mi-kind ${item.category==='质量'?'quality':item.category==='安全'?'safety':'other'}`}>{item.category}</span></div>
   <div className="mi-summary"><div className={`mi-thumb ${!item.image?'mi-no-image':''}`}>{item.image||<><MobileIcon name="shield"/><small>暂无关联影像</small></>}</div><div><p className="mi-location"><MobileIcon name="pin"/><span>{item.location}</span></p>{item.code&&<p className="mi-code">{item.code}</p>}<p className={`mi-detail ${item.overdue?'late':''}`}>{item.detail}</p></div></div>
   <footer><span><small>下一步</small>{item.nextStep||(item.action==='进行复查'?'核验整改证据并确认':item.action==='进入整改'?'按要求完成整改并留证':item.action==='查看要求'?'核对原问题要求':'查看当前办理记录')}</span><button type="button" className="primary-button" aria-label={`${item.title}：${item.action}`} onClick={()=>open(item)}>{item.action}</button></footer>
  </article>)}</div>
  {!visible.length&&<div className="mi-empty"><MobileIcon name="shield"/><strong>{filtered?'没有符合条件的问题':all?'暂无可访问的项目问题':tab==='todo'?'当前没有待我处理的事项':tab==='progress'?'当前没有处理中的事项':'暂无已完成事项'}</strong><p>{filtered?'试试其他类别，或清除筛选条件。':'列表按当前账号与项目显示。'}</p>{filtered&&<button type="button" onClick={clear}>清除筛选</button>}</div>}
  {onAll&&!all&&<button type="button" className="mi-all" aria-label="全部问题" onClick={()=>{persist({...view,scroll:window.scrollY});onAll()}}><MobileIcon name="shield"/><span><b>浏览项目问题</b><small>按当前账号权限查看</small></span><MobileIcon name="chevron"/></button>}
  {demo&&<p className="mi-note">示例数据 · 操作仅保存本机，未写入服务器</p>}
 </section>
}
