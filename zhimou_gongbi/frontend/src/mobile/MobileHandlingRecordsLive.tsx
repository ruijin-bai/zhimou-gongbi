import {useEffect,useRef,useState} from 'react'
import MobileHandlingRecords,{type HandlingRecord} from './MobileHandlingRecords'
import {getMobileHandlingRecords} from './api'
import {ProtectedMobileImage} from './MobileIssueWorkbench'
function RecordThumbnail(p:{token:string;id:string}){
 const node=useRef<HTMLDivElement>(null),[visible,setVisible]=useState(false)
 useEffect(()=>{if(!node.current)return;const observer=new IntersectionObserver(entries=>{if(entries.some(e=>e.isIntersecting)){setVisible(true);observer.disconnect()}},{rootMargin:'120px'});observer.observe(node.current);return()=>observer.disconnect()},[])
 return <div ref={node}>{visible?<ProtectedMobileImage token={p.token} id={p.id}/>:<span>证据缩略图</span>}</div>
}
const actions:Record<string,string>={dispatch:'派发整改',start:'开始整改',submit_review:'提交整改',close:'独立复查通过',return_review:'退回整改',reopen:'重新打开',void:'作废'}
export default function MobileHandlingRecordsLive(p:{token:string;userId:string;projectId:string;project:string;onBack:()=>void;onOpen:(id:string)=>void}){
 const [items,setItems]=useState<HandlingRecord[]>([]),[error,setError]=useState(''),[loading,setLoading]=useState(true),[revision,setRevision]=useState(0),[page,setPage]=useState(1),[more,setMore]=useState(false)
 useEffect(()=>{let alive=true;if(page===1)setItems([]);setError('');setLoading(true);(async()=>{const data=await getMobileHandlingRecords(p.token,p.projectId,page);if(!Array.isArray(data.items)||!Number.isInteger(data.total)||data.total<0||typeof data.has_more!=='boolean')throw Error('办理记录分页数据不完整');const result:HandlingRecord[]=[];for(const {issue,latest,return_reason} of data.items){if(issue.project_id!==p.projectId||latest.actor_id!==p.userId)throw Error('办理记录归属异常');const ended=['closed','voided'].includes(issue.status),needs=issue.owner_id===p.userId&&issue.status==='rectifying',status=ended?'ended':needs?'supplement':'feedback';result.push({id:issue.id,title:issue.title,location:issue.workpoint_id?'施工部位见原事项':'未关联施工部位',status,statusText:ended?issue.status==='closed'?'已闭合':'已作废':needs?'需补充':issue.status==='resolved'?'待复查':'办理中',action:actions[latest.action]||'办理操作',time:latest.created_at?new Date(latest.created_at).toLocaleString('zh-CN'):'办理时间未记录',date:latest.created_at||undefined,reason:needs?return_reason||issue.control_measures||undefined:ended?issue.review_note||undefined:undefined,image:issue.rectification_image_id?<RecordThumbnail token={p.token} id={issue.rectification_image_id}/>:undefined,canContinue:needs,onOpen:()=>p.onOpen(issue.id)})}if(alive){setItems(old=>page===1?result:[...old,...result]);setMore(data.has_more)}})().catch(e=>{if(alive)setError(e instanceof Error?e.message:'读取办理记录失败')}).finally(()=>{if(alive)setLoading(false)});return()=>{alive=false}},[p.token,p.userId,p.projectId,revision,page])
 return <MobileHandlingRecords project={p.project} items={items} loading={loading} error={error} onRetry={()=>setRevision(v=>v+1)} onBack={p.onBack} hasMore={more} onMore={()=>setPage(v=>v+1)}/>
}
