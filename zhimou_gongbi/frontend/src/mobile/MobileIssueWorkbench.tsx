import { useEffect, useRef, useState } from 'react'
import type { Issue, IssueAction, IssueHistory } from '../api/issues'
import { getMobileIssue, getMobileIssueHistory, getMobileIssues, getMobileImageUrl, transitionMobileIssue } from './api'
import type { SiteImage, UserBrief, WorkpointLeaf } from './types'
import MobileIssueDetail from './MobileIssueDetail'
import SceneReferences from './SceneReferences'
import MobileIssueList, {type IssueListItem} from './MobileIssueList'

const statuses: Record<string, string> = {open:'待派发',dispatched:'待整改',rectifying:'整改中',resolved:'待独立复查',closed:'已闭合',voided:'已作废'}
export function ProtectedMobileImage({token, id, onZoom, video=false}: {token: string; id: string | null; onZoom?: () => void; video?:boolean}) {
 const [url, setUrl] = useState(''), [error, setError] = useState(false), [play,setPlay]=useState(false)
 useEffect(() => {let alive = true, owned = ''; setUrl(''); setError(false); if (id && (!video||play)) getMobileImageUrl(token,id).then(value => {owned = value; if (alive) setUrl(value); else URL.revokeObjectURL(value)}).catch(() => {if (alive) setError(true)}); return () => {alive = false; if (owned) URL.revokeObjectURL(owned)}}, [token,id,video,play])
 if (!id) return <div className="mw-image-placeholder">暂无影像引用</div>
 if(video&&!play)return <button type="button" className="secondary-button" onClick={()=>setPlay(true)}>视频资料 · 点击加载预览</button>
 if(video&&url)return <div><video className="mw-full-image" src={url} controls playsInline preload="metadata" onError={()=>setError(true)}/>{error&&<p role="alert">浏览器无法播放此视频格式，请在电脑端查看原资料；这不表示文件损坏。</p>}</div>
 if (!url) return <div className="mw-image-placeholder">{error ? '影像读取失败' : '正在读取影像…'}</div>
 return onZoom ? <button type="button" className="mw-photo-button" onClick={onZoom} aria-label="放大证据影像"><img src={url} alt="当前事项证据影像"/></button> : <img className="mw-full-image" src={url} alt="当前事项证据影像"/>
}
export default function MobileIssueWorkbench({token,user,projectId,online,images,workpoints,initialId,onCapture,onDone,onBusyChange}: {token: string; user: UserBrief; projectId: string; online: boolean; images: SiteImage[]; workpoints: WorkpointLeaf[]; initialId: string | null; onCapture: (issue: Issue) => void; onDone: () => void; onBusyChange: (busy: boolean) => void}) {
 const [items,setItems] = useState<Issue[]>([]), [issue,setIssue] = useState<Issue | null>(null), [history,setHistory] = useState<IssueHistory[]>([])
 const [error,setError] = useState(''), [notice,setNotice] = useState(''), [loading,setLoading] = useState(false), [busy,setBusy] = useState(false), [filter,setFilter] = useState('待我办理')
 const [note,setNote] = useState(''), [evidence,setEvidence] = useState(''), [confirmed,setConfirmed] = useState(false)
 const epoch = useRef(0), actionBusy = useRef(false), selected = useRef<string | null>(null)
 const reviewer = ['admin','manager','project_manager'].includes(user.role), rectifier = ['admin','manager','project_manager','technician'].includes(user.role)
 const mayReview = !!issue && reviewer && issue.status === 'resolved' && issue.owner_id !== user.id && issue.review_submitted_by !== user.id
 const mayRectify = !!issue && rectifier && issue.owner_id === user.id && ['dispatched','rectifying'].includes(issue.status)
 const eligible = images.filter(image => image.project_id === projectId && image.uploaded_by === user.id && (!issue?.workpoint_id || image.workpoint_id === issue.workpoint_id))
 const key = issue ? `zhimou:mobile:issue-draft:v1:${JSON.stringify([user.id,projectId,issue.id,issue.round,issue.version])}` : ''
 useEffect(() => {onBusyChange(busy); return () => onBusyChange(false)}, [busy,onBusyChange])
 useEffect(() => {const value = ++epoch.current; let alive = true; setItems([]); setIssue(null); selected.current = null; setError(''); setLoading(true)
  if (!online) {setLoading(false); setError('当前离线，问题状态尚未核实；联网后读取。'); return}
  getMobileIssues(token,projectId).then(rows => {if (alive && value === epoch.current) {if (rows.some(row => row.project_id !== projectId)) throw new Error('问题项目归属异常'); setItems(rows)}}).catch(err => {if (alive) setError(err instanceof Error ? err.message : '读取失败')}).finally(() => {if (alive) setLoading(false)})
  return () => {alive = false; epoch.current++}
 }, [token,user.id,projectId,online])
 const load = async (id: string) => {
  if (actionBusy.current) return
  const value = epoch.current; selected.current = id; setLoading(true); setError(''); setNotice('')
  try {
   const [item, records] = await Promise.all([getMobileIssue(token,id),getMobileIssueHistory(token,id)])
   if (value !== epoch.current || selected.current !== id) return
   if (item.project_id !== projectId) throw new Error('事项不属于当前项目')
   setIssue(item); setHistory(records); setConfirmed(false)
   const draftKey = `zhimou:mobile:issue-draft:v1:${JSON.stringify([user.id,projectId,item.id,item.round,item.version])}`
   let saved: {note?: string; evidence?: string} = {}
   try {saved = JSON.parse(localStorage.getItem(draftKey) || '{}')} catch { /* Invalid local draft is ignored. */ }
   setNote(typeof saved?.note === 'string' ? saved.note : item.status === 'resolved' ? '' : item.rectification_note || '')
   setEvidence(typeof saved?.evidence === 'string' ? saved.evidence : item.status === 'resolved' ? '' : item.rectification_image_id || '')
  } catch(err) {if (value === epoch.current) setError(err instanceof Error ? err.message : '事项读取失败')}
  finally {if (value === epoch.current) setLoading(false)}
 }
 useEffect(() => {if (initialId && online) void load(initialId)}, [initialId,projectId,online]) // Current scope checked in load.
 const edit = (text: string, image = evidence) => {setNote(text); setEvidence(image); setConfirmed(false); if (key) try {localStorage.setItem(key,JSON.stringify({note:text,evidence:image}))} catch {setError('本机草稿未能保存，请保持页面并完成办理。')} }
 const act = async (action: IssueAction) => {
  if (!issue || actionBusy.current || !online) return
  if ((action === 'close' || action === 'return_review') && !mayReview) return
  if ((action === 'start' || action === 'submit_review') && !mayRectify) return
  if (action !== 'start' && (!note.trim() || !confirmed)) {setError('请填写说明并完成人工核对。'); return}
  if ((action === 'close' || action === 'submit_review') && (!eligible.some(image => image.id === evidence) || !issue.discovery_image_id)) {setError('请选用当前账号、项目及部位的已上传证据，并核实原问题影像。'); return}
  if (action === 'close' && (!issue.rectification_image_id || !issue.review_submitted_by || !issue.review_submitted_at)) {setError('原整改证据或提交复查记录缺失，请返回原办理流程核对。'); return}
  const value = epoch.current; actionBusy.current = true; setBusy(true); setError('')
  try {
   const data = await transitionMobileIssue(token,issue.id,{action,expected_version:issue.version,...(action === 'submit_review' ? {rectification_note:note.trim(),rectification_image_id:evidence} : action === 'close' ? {review_note:note.trim(),review_image_id:evidence} : action === 'return_review' ? {reason:note.trim()} : {})})
   if (value !== epoch.current) return
   if (data.project_id !== projectId) throw new Error('办理结果归属异常，请重新读取')
   setIssue(data); setItems(rows => rows.map(row => row.id === data.id ? data : row)); setConfirmed(false)
   setNotice(action === 'submit_review' ? '已提交独立复查，尚未闭合。' : action === 'close' ? '独立复查提交成功，系统已按规则闭合。' : action === 'return_review' ? '已退回整改，需责任人补充证据后重新提交。' : '已开始整改。')
   if (key) {try {localStorage.removeItem(key)} catch {setNotice('服务端办理已成功，本机旧草稿暂未清除。')}}
   onDone()
   getMobileIssueHistory(token,data.id).then(rows => {if (value === epoch.current) setHistory(rows)}).catch(() => {})
  } catch(err) {if (value === epoch.current) setError(`${err instanceof Error ? err.message : '办理失败'}；说明保留，刷新并核对后重试。`)}
  finally {actionBusy.current = false; if (value === epoch.current) setBusy(false)}
 }
 return <section className="mw-page mw-issues">

  {!issue && filter==='全部问题' && <button type="button" className="secondary-button mi-back" onClick={()=>setFilter('待我办理')}>返回我的问题</button>}
  {error && <p className="message error" role="alert">{error}</p>}{notice && <p className="message success" role="status">{notice}</p>}
  {loading && <p className="mw-empty">正在读取办理依据…</p>}
  {!issue && !loading && <MobileIssueList key={`${user.id}:${projectId}:${filter}`} scope={`${user.id}:${projectId}`} all={filter==='全部问题'} role={reviewer?'整改 / 独立复查':'责任人'} onAll={()=>setFilter('全部问题')} items={(filter==='全部问题'?items:items.filter(item=>item.owner_id===user.id||(reviewer&&item.status==='resolved'&&item.owner_id!==user.id&&item.review_submitted_by!==user.id))).map(item=>{
   const actionable=(rectifier&&item.owner_id===user.id&&['dispatched','rectifying'].includes(item.status))||(reviewer&&item.status==='resolved'&&item.owner_id!==user.id&&item.review_submitted_by!==user.id)
   return {id:item.id,title:item.title,category:item.category==='quality'?'质量':item.category==='safety'?'安全':'其他',status:statuses[item.status],group:(['closed','voided'].includes(item.status)?'done':actionable?'todo':'progress') as IssueListItem['group'],overdue:item.overdue,deadline:item.deadline||'期限未设置',location:workpoints.find(point=>point.id===item.workpoint_id)?.path||'未关联施工部位',detail:item.status==='resolved'?'已提交整改，需独立人工核验':!item.rectification_image_id?'待补充：整改证据；请核对原事项要求':item.control_measures||'请查看原事项要求',image:item.discovery_image_id?<ProtectedMobileImage token={token} id={item.discovery_image_id}/>:undefined,action:actionable?(item.status==='resolved'?'进行复查':'进入整改'):'查看详情',onOpen:()=>void load(item.id)}
  })}/>}
  {issue && <MobileIssueDetail references={<SceneReferences token={token} projectId={projectId} issueId={issue.id} online={online}/>} title={issue.title} status={statuses[issue.status]} location={workpoints.find(point=>point.id===issue.workpoint_id)?.path||'未关联施工部位'} owner={issue.owner_id===user.id?'本人':issue.responsibility||'查看原记录'} deadline={issue.deadline||'期限未设置'} overdue={issue.overdue} requirement={issue.control_measures||'请核对原事项整改要求'} original={<><ProtectedMobileImage token={token} id={issue.discovery_image_id}/>{issue.rectification_image_id&&<ProtectedMobileImage token={token} id={issue.rectification_image_id}/>}</>} evidenceItems={(!(mayRectify||mayReview)&&issue.rectification_image_id?[{id:issue.rectification_image_id,original_filename:'已提交整改证据',created_at:issue.review_submitted_at}]:eligible).map(image=>({id:image.id,name:image.original_filename||image.id,time:image.created_at||undefined,image:<ProtectedMobileImage token={token} id={image.id}/>}))} evidence={mayRectify||mayReview?evidence:issue.rectification_image_id||''} note={note} confirmed={confirmed} editable={mayRectify||mayReview} review={mayReview} busy={busy} online={online} missingOriginal={!issue.discovery_image_id} canSubmit={!busy&&online&&(issue.status==='dispatched'||(confirmed&&!!note.trim()&&!!issue.discovery_image_id&&eligible.some(image=>image.id===evidence)&&(!mayReview||!!(issue.review_submitted_by&&issue.review_submitted_at&&issue.rectification_image_id))))} submitLabel={issue.status==='dispatched'?'开始整改':mayReview?'确认复查并校验闭合':'提交独立复查'} onEvidence={id=>edit(note,id)} onNote={text=>edit(text)} onConfirm={setConfirmed} onCapture={()=>onCapture(issue)} onSave={()=>{try{localStorage.setItem(key,JSON.stringify({note,evidence}));setNotice('本机草稿已保存，尚未提交办理。')}catch{setError('本机草稿保存失败，输入仍保留，请勿关闭页面。')}}} onSubmit={()=>void act(issue.status==='dispatched'?'start':mayReview?'close':'submit_review')} onReturn={mayReview?()=>void act('return_review'):undefined} canReturn={online&&confirmed&&!!note.trim()} onBack={()=>{if(!busy){setIssue(null);selected.current=null}}} readOnlyMessage="当前事项只读。办理权限、责任归属与独立复查要求沿用电脑端。" onRefresh={()=>void load(issue.id)} history={history.length?history.map(record=><div className="mw-history-row" key={record.id}><strong>{record.action}</strong><p>{record.detail.reason||'未填写说明'}</p><small>{record.detail.actor_name||'办理人未记录'} · {record.created_at||'时间未记录'}</small></div>):<p>暂无可读取的办理记录</p>}/>}
 </section>
}
