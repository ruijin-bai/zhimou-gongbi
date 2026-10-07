import {useEffect,useRef,useState} from 'react'
import {getMobileMessages,readMobileMessage,readAllMobileMessages,type MobileMessage} from './api'
import './messageCenter.css'

function MessageIcon(p:{name:string}){return <span aria-hidden="true" className={`mn-icon mn-icon-${p.name}`}/> }

export function demoMessages(projectId:string):MobileMessage[]{
 const today=new Date(),yesterday=new Date(today);yesterday.setDate(today.getDate()-1)
 const rows=[['临边防护整改已提交','3号桥墩 · AQ-006','请核对整改证据，完成独立复查。','issue','rect'],['工程日报已退回','3号桥墩 · 10月07日','请补充现场影像引用后重新提交。','daily','daily'],['现场影像处理完成','3号桥墩 · 3张影像','整理结果已生成，请核对原始资料。','image','image'],['整改复查已通过','2号桥墩 · AQ-005','查看复查结论与办理记录。','issue','past'],['工程日报已批准','3号桥墩 · 10月06日','查看日报及审批记录。','daily','past']]
 return rows.map(([title,part,body,kind,target],i)=>({id:`demo-message-${i}`,project_id:projectId,payload:{title,part,body,kind,target},created_at:(()=>{const d=new Date(i<3?today:yesterday);const times=[[10,26],[9,40],[9,12],[16,30],[15,20]];d.setHours(times[i][0],times[i][1],0,0);return d.toISOString()})(),read_at:i<3?null:today.toISOString()}))
}
export default function MobileMessageCenter(p:{token?:string;userId:string;projectId:string;online:boolean;onBack:()=>void;onUnread:(count:number|null)=>void;onOpen:(m:MobileMessage)=>Promise<void>|void}){
 const aliveRef=useRef(true);useEffect(()=>{aliveRef.current=true;return()=>{aliveRef.current=false}},[])
 const demo=!p.token,key=`zhimou:mobile:messages:v1:${p.userId}:${p.projectId}`
 const [items,setItems]=useState<MobileMessage[]>([]),[total,setTotal]=useState<number|null>(null),[unread,setUnread]=useState<number|null>(null),[filter,setFilter]=useState(false),[page,setPage]=useState(1),[revision,setRevision]=useState(0),[loading,setLoading]=useState(true),[busy,setBusy]=useState(false),[error,setError]=useState(''),[collapsed,setCollapsed]=useState<string[]>([])
 useEffect(()=>{let alive=true;setError('');setLoading(true);if(page===1)setItems([])
  const load=async()=>{
   if(demo){let read:string[]=[];try{read=JSON.parse(localStorage.getItem(key+':read')||'[]')}catch{throw Error('示例已读记录无法读取')};const rows=demoMessages(p.projectId).map(m=>read.includes(m.id)?{...m,read_at:new Date().toISOString()}:m);return {items:filter?rows.filter(m=>!m.read_at):rows,total:filter?rows.filter(m=>!m.read_at).length:rows.length,unread:rows.filter(m=>!m.read_at).length}}
   if(!p.online){if(filter||page>1)throw Error('离线时无法核实未读或读取更多消息');const cached=localStorage.getItem(key);if(!cached)throw Error('离线且暂无缓存消息');const data=JSON.parse(cached);if(!Array.isArray(data.items)||data.items.some((m:MobileMessage)=>m.project_id!==p.projectId||typeof m.id!=='string'||!m.payload||typeof m.payload!=='object'))throw Error('缓存消息不完整，请联网重新读取');return data}
   const data=await getMobileMessages(p.token!,p.projectId,page,filter)
   if(!Array.isArray(data.items)||!Number.isInteger(data.total)||!Number.isInteger(data.unread)||data.total<0||data.unread<0||data.items.some(m=>m.project_id!==p.projectId||typeof m.id!=='string'||!m.payload||typeof m.payload!=='object'))throw Error('消息数据或项目归属异常')
   if(page===1&&!filter){try{localStorage.setItem(key,JSON.stringify(data))}catch{/* cache is optional */}}
   return data
  };load().then(data=>{if(!alive)return;setItems(old=>page===1?data.items:[...old,...data.items]);setTotal(data.total);setUnread(p.online||demo?data.unread:null);p.onUnread(p.online||demo?data.unread:null)}).catch(e=>{if(alive){setError(e instanceof Error?e.message:'读取消息失败');setUnread(null);p.onUnread(null)}}).finally(()=>{if(alive)setLoading(false)});return()=>{alive=false}
 },[p.token,p.userId,p.projectId,p.online,page,filter,revision])
 const mark=async(m?:MobileMessage)=>{if(busy)return;setBusy(true);setError('');try{
  if(!demo&&!p.online)throw Error('离线无法标记已读，请联网后重试')
  if(demo){const read=JSON.parse(localStorage.getItem(key+':read')||'[]') as string[];localStorage.setItem(key+':read',JSON.stringify([...new Set([...read,...(m?[m.id]:demoMessages(p.projectId).map(x=>x.id))])]))}
  else if(m)await readMobileMessage(p.token!,p.projectId,m.id);else await readAllMobileMessages(p.token!,p.projectId)
  if(!aliveRef.current)return;setPage(1);setRevision(v=>v+1)
  if(m)await p.onOpen(m)
 }catch(e){if(aliveRef.current)setError(e instanceof Error?e.message:'操作失败，请重试')}finally{if(aliveRef.current)setBusy(false)}}
 const groups=new Map<string,MobileMessage[]>();items.forEach(m=>{const raw=m.created_at, date=raw?new Date(/Z$|[+-]\d\d:\d\d$/.test(raw)?raw:raw+'Z'):null, today=new Date(),yesterday=new Date();yesterday.setDate(today.getDate()-1);const group=!date||isNaN(date.getTime())?'时间未记录':date.toDateString()===today.toDateString()?'今天':date.toDateString()===yesterday.toDateString()?'昨天':date.toLocaleDateString('zh-CN');groups.set(group,[...(groups.get(group)||[]),m])})
 const str=(v:unknown,fallback='')=>typeof v==='string'?v:fallback
 return <section className="mn-page" aria-label="消息中心"><header className="mn-heading"><button aria-label="返回我的" onClick={p.onBack}><MessageIcon name="back"/></button><h1>消息中心</h1><button disabled={busy||loading||!unread||(!demo&&!p.online)} onClick={()=>void mark()}>全部已读</button></header><nav aria-label="消息筛选">{[false,true].map(v=><button key={String(v)} disabled={busy} aria-pressed={filter===v} onClick={()=>{setFilter(v);setPage(1)}}>{v?'未读':'全部'}{v&&unread!==null&&unread>0&&<b>{unread}</b>}</button>)}</nav>{demo&&<p className="mn-note">示例消息 · 已读仅保存在本机，不改变事项状态</p>}{!p.online&&!demo&&<p role="status" className="mn-note">离线记录，状态待联网核实</p>}{error&&<div className="mn-error" role="alert">{error}<button disabled={busy} onClick={()=>setRevision(v=>v+1)}>重新读取</button></div>}
 {[...groups].map(([group,rows])=><section className="mn-group" key={group}><button className="mn-date" aria-expanded={!collapsed.includes(group)} onClick={()=>setCollapsed(old=>old.includes(group)?old.filter(g=>g!==group):[...old,group])}>{group}（{rows.length}）<span className={collapsed.includes(group)?'':'mn-up'}><MessageIcon name="down"/></span></button>{!collapsed.includes(group)&&<div className="mn-list">{rows.map(m=>{const kind=str(m.payload.kind,m.payload.issue_id?'issue':m.payload.daily_log_id?'daily':'notice'),title=str(m.payload.title,'现场工作通知'),isReturn=str(m.payload.action).includes('return')||title.includes('退回'),color=isReturn?'orange':title.includes('通过')?'green':'blue';return <button className="mn-row" key={m.id} disabled={busy} onClick={()=>void mark(m)}><span className={'mn-type '+color}><MessageIcon name={kind==='issue'?'shield':kind==='daily'?'note':kind==='image'?'photo':'bell'}/></span><span className="mn-content"><strong>{title}</strong><span>{str(m.payload.part,str(m.payload.location))}</span><span className="mn-body">{str(m.payload.body,str(m.payload.reason,'查看原事项，核对详细信息。'))}</span></span><span className="mn-end"><time>{m.created_at?new Date(/Z$|[+-]\d\d:\d\d$/.test(m.created_at)?m.created_at:m.created_at+'Z').toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'}):'时间未记录'}{!m.read_at&&<i aria-label="未读"/>}</time><span>{kind==='issue'?'查看事项':kind==='daily'?'查看日报':kind==='image'?'查看资料':'查看详情'}<MessageIcon name="right"/></span></span></button>})}</div>}</section>)}
 {loading&&<p className="mn-empty" role="status">正在读取消息…</p>}{!loading&&!error&&!items.length&&<p className="mn-empty">{filter?'暂无未读消息':'暂无消息'}</p>}{!loading&&!error&&total!==null&&items.length<total&&<button className="secondary-button" onClick={()=>setPage(v=>v+1)}>加载更多消息</button>}{!loading&&!error&&items.length>0&&items.length===total&&<p className="mn-footer">已显示全部消息<br/><small>已读不代表已办理</small></p>}</section>
}
