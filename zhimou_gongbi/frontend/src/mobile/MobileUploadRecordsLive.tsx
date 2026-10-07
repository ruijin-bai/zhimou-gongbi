import {useCallback,useEffect,useState} from 'react'
import MobileUploadRecords from './MobileUploadRecords'
import {getImageRecords,type ImageRecord,type RecordFilter} from './api'
import {ProtectedMobileImage} from './MobileIssueWorkbench'
import {MobileSheet} from './MobileWorkbench'
import type {MobileDiaryEntry} from './MobileDailyLog'
import type {WorkpointLeaf} from './types'

export default function MobileUploadRecordsLive(p:{token:string;userId:string;projectId:string;project:string;workpoints:WorkpointLeaf[];online:boolean;canCapture:boolean;onBack:()=>void;onCapture:()=>void;onDiary:(entry:MobileDiaryEntry)=>void;onIssue:(id:string)=>void}) {
 const [filter,setFilter]=useState<RecordFilter>({query:'',kind:'全部',days:'all',ascending:false}),[page,setPage]=useState(1),[revision,setRevision]=useState(0),[rows,setRows]=useState<ImageRecord[]>([]),[total,setTotal]=useState<number>(),[more,setMore]=useState(false),[loading,setLoading]=useState(true),[error,setError]=useState(''),[usage,setUsage]=useState<ImageRecord|null>(null)
 const onFilter=useCallback((next:RecordFilter)=>{setFilter(old=>JSON.stringify(old)===JSON.stringify(next)?old:next);setPage(1)},[])
 useEffect(()=>{let alive=true;setLoading(true);setError('');if(page===1){setRows([]);setTotal(undefined);setMore(false)}
   const timer=setTimeout(()=>{if(!p.online){setLoading(false);setError('当前离线，无法核实完整上传记录；本机待传资料仍保留。');return}
   getImageRecords(p.token,p.projectId,page,filter).then(data=>{if(!alive)return;if(data.items.some(i=>i.project_id!==p.projectId||i.uploaded_by!==p.userId))throw Error('上传记录归属异常，请刷新');setRows(old=>page===1?data.items:[...old,...data.items.filter(i=>!old.some(o=>o.id===i.id))]);setTotal(data.total);setMore(data.has_more)}).catch(e=>{if(alive)setError(e instanceof Error?e.message:'读取上传记录失败')}).finally(()=>{if(alive)setLoading(false)})},250)
   return()=>{alive=false;clearTimeout(timer)}
 },[p.token,p.projectId,p.userId,p.online,page,filter,revision])
 const status:Record<string,string>={draft:'草稿',pending_review:'待复核',submitted:'已批准',returned:'已退回',closed:'已闭合',resolved:'待复查',rectifying:'整改中',dispatched:'已派发',voided:'已作废'}
 return <><MobileUploadRecords remote project={p.project} online={p.online} loading={loading} total={total} hasMore={more} onMore={()=>setPage(v=>v+1)} onFilter={onFilter} error={error} onRefresh={()=>{setPage(1);setRevision(v=>v+1)}} onBack={p.onBack} onCapture={p.onCapture} records={rows.map(i=>({id:i.id,name:i.original_filename||'现场影像',location:p.workpoints.find(w=>w.id===i.workpoint_id)?.path||'施工部位未记录',time:i.created_at,kinds:i.kinds,
   usage:i.logs.length||i.issues.length?`已关联 ${i.logs.length} 份日报 · ${i.issues.length} 项问题`:'已核实：尚未关联日报或问题',image:i.file_type?.startsWith("video")||/\.(mp4|mov|avi|webm)$/i.test(i.original_filename||"")?<div className="mw-image-placeholder">视频资料 · 在现场圈点击预览</div>:<ProtectedMobileImage token={p.token} id={i.id}/>,
   onUsage:i.logs.length||i.issues.length?()=>setUsage(i):undefined,onDiary:p.canCapture&&i.workpoint_id?()=>p.onDiary({workpointId:i.workpoint_id,date:(i.capture_time||i.created_at).slice(0,10),imageIds:[i.id]}):undefined}))}/>
   {usage&&<MobileSheet title="影像关联去向" onClose={()=>setUsage(null)}><p>引用与上传不代表事项已提交或闭合。</p>{usage.logs.map(log=><button className="mw-record-row" key={log.id} onClick={()=>{setUsage(null);p.onDiary({logId:log.id,workpointId:log.workpoint_id,taskId:log.task_id||undefined,date:log.date,imageIds:[usage.id]})}}>{log.date} 日报 · {status[log.status]||log.status}</button>)}{usage.issues.map(issue=><button className="mw-record-row" key={issue.id} onClick={()=>{setUsage(null);p.onIssue(issue.id)}}>{issue.title} · {status[issue.status]||issue.status}</button>)}</MobileSheet>}
 </>
}
