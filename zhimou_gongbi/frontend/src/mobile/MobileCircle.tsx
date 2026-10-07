import {useEffect,useRef,useState} from 'react'
import MobileCircleMoments from './MobileCircleMoments'
import MobileImageSocial from './MobileImageSocial'
import {getCircleImages} from './api'
import {ProtectedMobileImage} from './MobileIssueWorkbench'
import {MobileSheet} from './MobileWorkbench'
import {MobileIcon} from './WorkbenchIcon'
import type {SiteImage,WorkpointLeaf} from './types'
export type CircleRecord = SiteImage & {demoUrl?:string}
export default function MobileCircle({token,projectId,userId,workpointId,workpoints=[],demoRecords,onCapture,onIssue,mine=false,canWrite=false}: {canWrite?:boolean;mine?:boolean;token?:string;projectId:string;userId:string;workpointId?:string;workpoints?:WorkpointLeaf[];demoRecords?:CircleRecord[];onCapture?:()=>void;onIssue?:()=>void}) {
 const [filter,setFilter]=useState(mine?'我上传的':'全部'),[items,setItems]=useState<CircleRecord[]>([]),[page,setPage]=useState(1),[total,setTotal]=useState<number|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[retry,setRetry]=useState(0),[detail,setDetail]=useState<CircleRecord|null>(null)
 const epoch=useRef(0),seen=useRef(new Set<string>())
 const reset=()=>{setItems([]);setTotal(null);setPage(1);seen.current.clear();setDetail(null)}
 useEffect(()=>{reset()},[projectId,userId,token,filter,workpointId])
 useEffect(()=>{
  const current=++epoch.current;setError('')
  if(demoRecords){setItems(demoRecords.filter(item=>filter==='全部'||(filter==='本部位'?item.workpoint_id===workpointId:item.uploaded_by===userId)));setBusy(false);return}
  if(!token||!projectId){setItems([]);setTotal(null);setBusy(false);return}
  if(filter==='本部位'&&!workpointId){setItems([]);setBusy(false);return}
  setBusy(true)
  getCircleImages(token,projectId,page,filter==='本部位'?workpointId:undefined,filter==='我上传的'?userId:undefined).then(data=>{
   if(epoch.current!==current)return
   const ids=new Set<string>();for(const item of data.items){if(ids.has(item.id)||(page>1&&seen.current.has(item.id)))throw new Error('分页影像重复，请重新加载');ids.add(item.id)}
   if(!data.items.length&&page>1&&seen.current.size<data.total)throw new Error('影像分页不完整，请重试')
   if(page===1)seen.current.clear();ids.forEach(id=>seen.current.add(id));setItems(old=>page===1?data.items:[...old,...data.items]);setTotal(data.total)
  }).catch(reason=>{if(epoch.current===current)setError(reason instanceof Error?reason.message:'影像读取失败，请重试')}).finally(()=>{if(epoch.current===current)setBusy(false)})
  return ()=>{epoch.current++}
 },[token,projectId,userId,workpointId,filter,page,retry,demoRecords])
 const isVideo=(item:CircleRecord)=>!!(item.file_type?.startsWith('video')||/\.(mp4|mov|avi|webm)$/i.test(item.original_filename||''))
 const photo=(item:CircleRecord)=>item.demoUrl?<img src={item.demoUrl} alt={item.original_filename||'现场影像'}/>:<ProtectedMobileImage token={token!} id={item.id} video={isVideo(item)}/>
 const part=(item:CircleRecord)=>workpoints.find(point=>point.id===item.workpoint_id)?.path||'施工部位未记录'
 const time=(item:CircleRecord)=>{const date=new Date(item.capture_time||item.created_at);return Number.isNaN(date.getTime())?'时间未记录':date.toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'})}
 if(demoRecords) return <MobileCircleMoments mine={mine} projectId={projectId} records={demoRecords} workpointId={workpointId} workpoints={workpoints} onCapture={onCapture} onIssue={onIssue}/>
 return <section aria-label="现场圈影像列表"><p className="mf-intro">查看当前项目现场影像，复用已上传资料。点赞与评论用于现场交流，不改变原事项状态。{demoRecords?'当前为本机模拟记录。':''}</p><div className="mf-filters" aria-label="筛选现场影像">{['全部','本部位','我上传的'].map(name=><button type="button" key={name} aria-pressed={filter===name} onClick={()=>{if(name!==filter){reset();setFilter(name)}}}>{name}</button>)}</div>
 {filter==='本部位'&&!workpointId?<p className="mf-status">尚未选择施工部位，请先在采集页选择部位。</p>:<>{items.map(item=><article className="mf-card" key={item.id}><header className="mf-meta"><span className="mf-avatar"><MobileIcon name="user"/></span><div><strong>{item.uploader_name||(item.uploaded_by===userId?'我':'上传人未记录')}</strong><small>{time(item)} · {demoRecords?'模拟上传':'已上传影像'}</small></div></header>{isVideo(item)?<div className="mf-photo">{photo(item)}</div>:<button type="button" className="mf-photo" aria-label={`查看影像 ${item.original_filename||item.id}`} onClick={()=>setDetail(item)}>{photo(item)}</button>}<div className="mf-body"><h2>{item.original_filename||'现场影像'}</h2><p><MobileIcon name="pin"/> {part(item)}</p>{item.remark&&<p>{item.remark}</p>}<button type="button" className="mf-detail" onClick={()=>setDetail(item)}>查看来源与原图</button></div><MobileImageSocial token={token!} imageId={item.id} userId={userId} canWrite={canWrite}/></article>)}{!busy&&!error&&!items.length&&<p className="mf-status">当前筛选下暂无已上传影像，待上传草稿不会出现在这里。</p>}{busy&&<p className="mf-status" role="status">正在读取影像…</p>}{error&&<div className="mf-status" role="alert">{error}<button type="button" className="mf-detail" onClick={()=>setRetry(value=>value+1)}>重新加载</button></div>}{!demoRecords&&total!==null&&items.length<total&&!busy&&!error&&<button type="button" className="secondary-button mf-more" onClick={()=>setPage(value=>value+1)}>加载更多影像</button>}</>}
 {detail&&<MobileSheet title="现场影像来源" onClose={()=>setDetail(null)}>{photo(detail)}<p>{detail.original_filename||'现场影像'}</p><p>施工部位：{part(detail)}</p><p>{detail.capture_time?'采集时间':'上传时间'}：{time(detail)}</p><p>备注：{detail.remark||'未填写'}</p><p className="mw-muted">来源：{demoRecords?'本机模拟上传':'系统已上传影像'} · 原办理流程保持不变。</p></MobileSheet>}</section>
}
