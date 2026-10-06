import { useEffect, useRef, useState } from 'react'
import type { Issue, IssueAction, IssueHistory } from '../api/issues'
import { getMobileIssue, getMobileIssueHistory, getMobileIssues, getMobileImageUrl, transitionMobileIssue } from './api'
import type { SiteImage, UserBrief, WorkpointLeaf } from './types'
import { MobileSheet } from './MobileWorkbench'
import { VoiceInput } from './VoiceInput'
import { MobileIcon } from './WorkbenchIcon'

const statuses: Record<string, string> = {open:'待派发',dispatched:'待整改',rectifying:'整改中',resolved:'待独立复查',closed:'已闭合',voided:'已作废'}
export function ProtectedMobileImage({token, id, onZoom}: {token: string; id: string | null; onZoom?: () => void}) {
 const [url, setUrl] = useState(''), [error, setError] = useState(false)
 useEffect(() => {let alive = true, owned = ''; setUrl(''); setError(false); if (id) getMobileImageUrl(token,id).then(value => {owned = value; if (alive) setUrl(value); else URL.revokeObjectURL(value)}).catch(() => {if (alive) setError(true)}); return () => {alive = false; if (owned) URL.revokeObjectURL(owned)}}, [token,id])
 if (!id) return <div className="mw-image-placeholder">暂无影像引用</div>
 if (!url) return <div className="mw-image-placeholder">{error ? '影像读取失败' : '正在读取影像…'}</div>
 return onZoom ? <button type="button" className="mw-photo-button" onClick={onZoom} aria-label="放大证据影像"><img src={url} alt="当前事项证据影像"/></button> : <img className="mw-full-image" src={url} alt="当前事项证据影像"/>
}
export default function MobileIssueWorkbench({token,user,projectId,online,images,workpoints,initialId,onCapture,onDone,onBusyChange}: {token: string; user: UserBrief; projectId: string; online: boolean; images: SiteImage[]; workpoints: WorkpointLeaf[]; initialId: string | null; onCapture: (issue: Issue) => void; onDone: () => void; onBusyChange: (busy: boolean) => void}) {
 const [items,setItems] = useState<Issue[]>([]), [issue,setIssue] = useState<Issue | null>(null), [history,setHistory] = useState<IssueHistory[]>([])
 const [error,setError] = useState(''), [notice,setNotice] = useState(''), [loading,setLoading] = useState(false), [busy,setBusy] = useState(false), [filter,setFilter] = useState('待我办理')
 const [note,setNote] = useState(''), [evidence,setEvidence] = useState(''), [confirmed,setConfirmed] = useState(false), [zoom,setZoom] = useState<string | null>(null)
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
 const visible = items.filter(item => filter === '全部问题' || (reviewer ? item.status === 'resolved' && item.owner_id !== user.id && item.review_submitted_by !== user.id : item.owner_id === user.id && ['dispatched','rectifying'].includes(item.status)))
 return <section className="mw-page mw-issues">
  <div className="mw-local-tabs">{['待我办理','全部问题'].map(label => <button type="button" key={label} aria-pressed={label === filter} onClick={() => {setFilter(label); setIssue(null); selected.current = null}} disabled={busy}>{label}</button>)}</div>
  {error && <p className="message error" role="alert">{error}</p>}{notice && <p className="message success" role="status">{notice}</p>}
  {loading && <p className="mw-empty">正在读取办理依据…</p>}
  {!issue && !loading && (!visible.length ? <p className="mw-empty">暂无可办理的问题</p> : visible.map(item => <button key={item.id} type="button" className="mw-record-row" onClick={() => void load(item.id)}><MobileIcon name="shield"/><span><b>{item.title}</b><small>{statuses[item.status]} · {item.deadline || '期限未设置'}</small></span><MobileIcon name="chevron"/></button>))}
  {issue && <><section className="mw-form-card"><span className="mw-badge blue">{statuses[issue.status]}</span><h2>{issue.title}</h2><p>位置：{workpoints.find(point => point.id === issue.workpoint_id)?.path || '未关联施工部位'}</p><p>要求：{issue.control_measures || '未填写整改要求'}</p><p>责任：{issue.responsibility || (issue.owner_id === user.id ? '本人责任事项' : '查看原办理记录')}</p><p>期限：{issue.deadline || '未设置'} · 第{issue.round}轮 · 版本{issue.version}</p><div className="mw-evidence-pair"><div><strong>原问题影像</strong><ProtectedMobileImage token={token} id={issue.discovery_image_id} onZoom={() => setZoom(issue.discovery_image_id)}/></div><div><strong>整改证据</strong><ProtectedMobileImage token={token} id={issue.rectification_image_id} onZoom={() => setZoom(issue.rectification_image_id)}/></div></div><p className="mw-muted">AI信息仅作参考；本页不生成AI通过结论。</p></section>
   {(mayRectify || mayReview) ? <section className="mw-form-card"><h2>{mayReview ? '独立复查' : '责任人整改'}</h2>
    {mayReview && <p className="mw-info">独立复查需本人核验。原责任人与提交人不能复查自己的事项；关联处置决定的事项按原决定入口办理。</p>}
    <label>{mayReview ? '复查结论或退回原因' : '整改说明'}<textarea aria-label={mayReview ? '复查结论' : '整改说明'} value={note} maxLength={2000} rows={4} disabled={busy} onChange={event => edit(event.target.value)}/></label>
    <VoiceInput label={mayReview ? '语音补充复查说明' : '语音说明整改'} disabled={busy} onConfirm={text => edit([note,text].filter(Boolean).join('\n').slice(0,2000))}/>
    <label>{mayReview ? '复查影像' : '整改影像'}<select aria-label="办理证据" value={evidence} disabled={busy} onChange={event => edit(note,event.target.value)}><option value="">请选择本人已上传的对应部位影像</option>{eligible.map(image => <option key={image.id} value={image.id}>{image.original_filename || image.id}</option>)}</select></label>
    <button type="button" className="secondary-button" disabled={busy} onClick={() => onCapture(issue)}><MobileIcon name="camera"/>拍照补证据</button>
    <label className="mw-checkbox"><input type="checkbox" checked={confirmed} disabled={busy} onChange={event => setConfirmed(event.target.checked)}/>我已核对说明与证据，并承担本次办理责任</label>
    <div className="mw-form-actions">{issue.status === 'dispatched' ? <button type="button" className="primary-button" disabled={busy || !online} onClick={() => void act('start')}>开始整改</button> : mayReview ? <><button type="button" className="secondary-button" disabled={busy || !online || !confirmed || !note.trim()} onClick={() => void act('return_review')}>退回整改</button><button type="button" className="primary-button" disabled={busy || !online || !confirmed || !note.trim() || !evidence || !issue.review_submitted_by || !issue.review_submitted_at || !issue.rectification_image_id} onClick={() => void act('close')}>确认复查并校验闭合</button></> : <button type="button" className="primary-button" disabled={busy || !online || !confirmed || !note.trim() || !evidence} onClick={() => void act('submit_review')}>提交独立复查</button>}</div>
   </section> : <p className="mw-info">当前事项只读。办理权限、责任归属与独立复查要求沿用电脑端。</p>}
   <button type="button" className="secondary-button" disabled={busy || !online} onClick={() => void load(issue.id)}>刷新并核对事项</button>
   <section className="mw-form-card"><h2>办理记录</h2>{history.length ? history.map(record => <div className="mw-history-row" key={record.id}><strong>{({dispatch:'派发整改',start:'开始整改',submit_review:'提交独立复查',close:'规则校验闭合',return:'退回整改',return_review:'退回整改',reopen:'重新办理',void:'作废'})[record.action] || record.action}</strong><p>{record.detail.reason || '未填写说明'}</p><small>{record.detail.actor_name || '办理人未记录'} · {record.created_at || '时间未记录'}</small></div>) : <p className="mw-muted">暂无可读取的办理记录</p>}</section>
  </>}
  {zoom && <MobileSheet title="证据影像" onClose={() => setZoom(null)}><ProtectedMobileImage token={token} id={zoom}/></MobileSheet>}
 </section>
}
