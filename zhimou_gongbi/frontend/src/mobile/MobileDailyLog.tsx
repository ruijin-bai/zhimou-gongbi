import { useEffect, useRef, useState } from 'react'
import {
  bindMobileImages, createMobileDailyLog, getMobileDailyLog, getMobileDailyLogs,
  getMobileReadiness, getMobileTasks, getUploadedImage, submitMobileDailyLog, updateMobileDailyLog,
} from './api'
import type { MobileDailyLogRecord, MobileWorkTask, SiteImage, UserBrief, WorkpointLeaf } from './types'
import { VoiceInput } from './VoiceInput'
import {linkScene,readScenes,sceneDocumentUrl,type ServerSceneRecord} from './sceneRecordApi'

export interface MobileDiaryEntry { workpointId: string; date: string; imageIds: string[]; sceneIds?:string[]; logId?: string; taskId?: string }
type Values = Record<'process' | 'completion' | 'issues' | 'quantity_done' | 'quantity_unit' | 'personnel_count' | 'machinery_count', string>
interface Draft extends MobileDiaryEntry {
  v: 1; ownerId: string; projectId: string; taskId: string; values: Values
  logId?: string; serverUpdatedAt?: string; status: string; savedAt: string
  authorId?: string; viewOnly?: boolean
}
interface Props {
  token: string; user: UserBrief; projectId: string; online: boolean
  workpoints: WorkpointLeaf[]; images: SiteImage[]; initial?: MobileDiaryEntry
  onCapture?: (entry:MobileDiaryEntry) => void
  onBusyChange?: (busy: boolean) => void
}
const labels: Record<string, string> = { draft: '草稿', returned: '已退回', pending_review: '待复核', submitted: '已批准' }
const normalize = (id?: string | null) => (id || '').replace(/-/g, '').toLowerCase()
const same = (a?: string | null, b?: string | null) => !!a && !!b && normalize(a) === normalize(b)
const imageDate = (image: SiteImage) => (image.capture_time || image.created_at || '').slice(0, 10)
const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` }
const emptyValues = (): Values => ({ process: '', completion: '', issues: '', quantity_done: '', quantity_unit: '', personnel_count: '', machinery_count: '' })
const draftKey = (draft: Pick<Draft, 'ownerId' | 'projectId' | 'workpointId' | 'date' | 'taskId'>) => `zhimou:mobile:daily:${JSON.stringify([draft.ownerId, draft.projectId, draft.workpointId, draft.date, draft.taskId])}`
const lastKey = (ownerId: string, projectId: string) => `zhimou:mobile:daily-last:${JSON.stringify([ownerId, projectId])}`
function restore(seed: Draft): Draft {
  try {
    const item = JSON.parse(localStorage.getItem(draftKey(seed)) || 'null') as Draft | null
    if (item?.v !== 1 || item.ownerId !== seed.ownerId || item.projectId !== seed.projectId || item.workpointId !== seed.workpointId || item.date !== seed.date || item.taskId !== seed.taskId) return seed
    const values = Object.fromEntries(Object.keys(emptyValues()).map(key => [key, typeof item.values?.[key as keyof Values] === 'string' ? item.values[key as keyof Values] : ''])) as Values
    return { ...item, values, imageIds: Array.isArray(item.imageIds) ? item.imageIds.filter(id => typeof id === 'string') : [] }
  } catch { return seed }
}
function writeDraft(draft: Draft) {
  if (!draft.workpointId || !draft.date || draft.viewOnly || (draft.authorId && !same(draft.authorId, draft.ownerId))) return
  localStorage.setItem(draftKey(draft), JSON.stringify({ ...draft, savedAt: new Date().toISOString() }))
  localStorage.setItem(lastKey(draft.ownerId, draft.projectId), JSON.stringify({ workpointId: draft.workpointId, date: draft.date, taskId: draft.taskId }))
}
const valuesFrom = (record: MobileDailyLogRecord): Values => Object.fromEntries(Object.keys(emptyValues()).map(key => [key, (record as unknown as Record<string, unknown>)[key] == null ? '' : String((record as unknown as Record<string, unknown>)[key])])) as Values

export default function MobileDailyLog({ token, user, projectId, online, workpoints, images, initial, onBusyChange, onCapture }: Props) {
  const canWrite = ['technician', 'project_manager', 'manager', 'admin'].includes(user.role)
  const seed = (entry: MobileDiaryEntry, taskId = entry.taskId || ''): Draft => ({ v: 1, ownerId: user.id, projectId, ...entry, taskId, values: emptyValues(), status: 'draft', savedAt: '' })
  const [draft, setDraft] = useState(() => {
    try {
      const last = JSON.parse(localStorage.getItem(lastKey(user.id, projectId)) || 'null') as { workpointId: string; date: string; taskId: string } | null
      const matching = last && (!initial || (same(last.workpointId, initial.workpointId) && last.date === initial.date))
      const restored = restore(seed(initial || (matching ? { workpointId: last.workpointId, date: last.date, imageIds: [] } : { workpointId: '', date: today(), imageIds: [] }), initial?.taskId ?? (matching ? last.taskId : '')))
      return initial ? { ...restored, imageIds: [...new Set([...restored.imageIds, ...initial.imageIds])],sceneIds:[...new Set([...(restored.sceneIds||[]),...(initial.sceneIds||[])])] } : restored
    } catch { return seed(initial || { workpointId: '', date: today(), imageIds: [] }) }
  })
  const [tasks, setTasks] = useState<MobileWorkTask[]>([])
  const [records, setRecords] = useState<MobileDailyLogRecord[]>([])
  const [record, setRecord] = useState<MobileDailyLogRecord | null>(null)
  const [sources,setSources]=useState<ServerSceneRecord[]>([])
  useEffect(()=>{if(!record?.id||!online){setSources([]);return}let alive=true;void (async()=>{const rows:ServerSceneRecord[]=[];for(let page=1;;page++){const r=await readScenes(token,projectId,page,{daily_log_id:record.id});rows.push(...r.items);if(rows.length>=r.total)break;if(!r.items.length)throw new Error('现场引用列表不完整')}if(alive)setSources(rows)})().catch(e=>{if(alive)setError(e.message)});return()=>{alive=false}},[record?.id,token,projectId,online])
  const [taskError, setTaskError] = useState('')
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [dirty, setDirty] = useState(false)
  useEffect(() => {onBusyChange?.(busy); return () => onBusyChange?.(false)}, [busy, onBusyChange])
  const busyRef = useRef(false)
  const epoch = useRef(0)
  const readEpoch = useRef(0)
  const scope = JSON.stringify([token, user.id, projectId, draft.workpointId, draft.date, draft.taskId, draft.logId || ''])
  const scopeRef = useRef(scope)
  scopeRef.current = scope
  const latest = useRef(draft)
  latest.current = draft
  const locked = !canWrite || !['draft', 'returned'].includes(record?.status || draft.status) || (!!record && !same(record.created_by, user.id)) || (!!draft.authorId && !same(draft.authorId, user.id))
  const chosenTask = tasks.find(task => same(task.id, draft.taskId))
  const eligibleImages = images.filter(image => same(image.project_id, projectId) && same(image.uploaded_by, user.id) && (!image.workpoint_id || same(image.workpoint_id, draft.workpointId)) && imageDate(image) === draft.date)
  const persist = (next: Draft) => { try { writeDraft(next); return true } catch { setError('本机草稿存储失败，请保持页面打开并联网保存；输入仍在当前页面。'); return false } }
  const change = (next: Draft) => { const editable = { ...next, viewOnly: false }; setDraft(editable); setDirty(true); setNotice(''); persist(editable) }
  const changeContext = (workpointId: string, date: string) => {
    if (busyRef.current) return
    persist(draft)
    setDraft(restore(seed({ workpointId, date, imageIds: [] }))); setRecord(null); setDirty(false); setError(''); setNotice('')
  }
  const changeTask = (taskId: string) => {
    persist(draft)
    const next = restore({ ...draft, taskId, logId: undefined, serverUpdatedAt: undefined, status: 'draft', authorId: user.id, viewOnly: false })
    setDraft(next); setRecord(null); setDirty(true); persist(next); setNotice('任务已变更，原草稿保留；数量和单位须由你核对，不自动替换。')
  }
  useEffect(() => () => { epoch.current += 1; try { writeDraft(latest.current) } catch { /* 原输入留在页面，失败提示由写入动作提供。 */ } }, [])
  useEffect(() => {
    if (!dirty) return
    const warn = (event: BeforeUnloadEvent) => { try { writeDraft(latest.current) } catch { event.preventDefault(); event.returnValue = '' } }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])
  useEffect(() => {
    const key = scope, currentEpoch = epoch.current, readToken = ++readEpoch.current
    let alive = true
    const current = () => alive && key === scopeRef.current && currentEpoch === epoch.current && readToken === readEpoch.current
    setTaskError(''); setTasks([]); setRecords([])
    if (online && draft.workpointId) getMobileTasks(token, projectId, draft.workpointId).then(items => {
      if (current()) setTasks(items.filter(task => same(task.project_id, projectId) && same(task.workpoint_id, draft.workpointId)))
    }).catch(() => { if (current()) setTaskError('施工任务未能核实；可暂存本机，联网后重新核对。') })
    if (online && draft.workpointId) getMobileDailyLogs(token, projectId, draft.workpointId, draft.date).then(items => {
      if (current()) setRecords(items.filter(item => same(item.project_id, projectId) && (!draft.workpointId || same(item.workpoint_id, draft.workpointId)) && item.date === draft.date))
    }).catch(() => { if (current()) setRecords([]) })
    if (online && draft.logId) getMobileDailyLog(token, draft.logId).then(item => {
      if (!current()) return
      if (!same(item.project_id, projectId) || !same(item.workpoint_id, draft.workpointId) || item.date !== draft.date || normalize(item.work_task_id) !== normalize(draft.taskId)) { setError('服务端记录归属已变化，已保留本机输入，请重新选择记录。'); return }
      setRecord(item)
      if (!['draft', 'returned'].includes(item.status)) setDraft(previous => ({ ...previous, values: valuesFrom(item), status: item.status, viewOnly: true }))
    }).catch(() => { if (current()) setError('服务器状态暂时无法核对，本机草稿保留；请联网刷新状态后再提交。') })
    return () => { alive = false }
  }, [scope, online]) // eslint-disable-line react-hooks/exhaustive-deps

  const payload = () => {
    const numeric = (key: keyof Values, integer = false) => {
      const text = draft.values[key].trim()
      if (!text) return null
      const value = Number(text)
      if (!Number.isFinite(value) || value < 0 || (integer && !Number.isInteger(value))) throw new Error('数量、人数和机械须为非负数字，人数和机械须为整数')
      return value
    }
    return { date: draft.date, workpoint_id: draft.workpointId, work_task_id: draft.taskId || null,
      construction_part: workpoints.find(point => same(point.id, draft.workpointId))?.path || null,
      process: draft.values.process.trim() || null, completion: draft.values.completion.trim() || null, issues: draft.values.issues.trim() || null,
      quantity_done: numeric('quantity_done'), quantity_unit: draft.values.quantity_unit.trim() || null,
      personnel_count: numeric('personnel_count', true), machinery_count: numeric('machinery_count', true),
    }
  }
  const saveOnline = async (start: Draft, current: () => boolean): Promise<MobileDailyLogRecord | null> => {
    if (!start.workpointId || !start.date || !workpoints.some(point => same(point.id, start.workpointId))) throw new Error('请选择当前项目的施工部位和施工日期')
    const body = payload()
    if (body.quantity_done !== null && !start.taskId) throw new Error('填写工程量须明确选择施工任务')
    if (!start.imageIds.length&&!start.sceneIds?.length) throw new Error('请选择已上传的现场影像；待上传队列不能用于提交日报')
    const verified = await Promise.all(start.imageIds.map(id => getUploadedImage(token, id)))
    if (!current()) return null
    if (verified.some(image => !same(image.uploaded_by, user.id) || !same(image.project_id, projectId) || (image.workpoint_id && !same(image.workpoint_id, start.workpointId)) || imageDate(image) !== start.date)) throw new Error('所选影像的账号、项目、部位或日期不一致，未写入日报')
    if (start.taskId) {
      const available = await getMobileTasks(token, projectId, start.workpointId)
      if (!current()) return null
      setTasks(available.filter(task => same(task.project_id, projectId) && same(task.workpoint_id, start.workpointId))); setTaskError('')
      if (!available.some(task => same(task.id, start.taskId) && same(task.project_id, projectId) && same(task.workpoint_id, start.workpointId) && task.status === 'open')) throw new Error('所选施工任务已失效或关闭，请重新选择；人工输入已保留')
    }
    let existing: MobileDailyLogRecord | null = null
    if (start.logId) existing = await getMobileDailyLog(token, start.logId)
    else {
      const items = await getMobileDailyLogs(token, projectId, start.workpointId, start.date)
      if (!current()) return null
      const matches = items.filter(item => same(item.created_by, user.id) && same(item.project_id, projectId) && same(item.workpoint_id, start.workpointId) && item.date === start.date && normalize(item.work_task_id) === normalize(start.taskId))
      if (matches.length > 1) throw new Error('本任务同日有多份日报，请先在状态列表明确打开一份，输入已保留')
      if (matches[0]) existing = await getMobileDailyLog(token, matches[0].id)
    }
    if (!current()) return null
    if (existing && (!same(existing.created_by, user.id) || !same(existing.project_id, projectId) || !same(existing.workpoint_id, start.workpointId) || existing.date !== start.date || normalize(existing.work_task_id) !== normalize(start.taskId))) throw new Error('原日报与当前账号、项目、部位、日期或任务不一致')
    if (existing && !['draft', 'returned'].includes(existing.status)) throw new Error(`同任务日报已${labels[existing.status] || existing.status}，请打开原记录查看状态`)
    if (existing && start.serverUpdatedAt && existing.updated_at !== start.serverUpdatedAt) throw new Error('服务端版本已变化，请先刷新状态核对；本机输入未覆盖')
    const saved = existing ? await updateMobileDailyLog(token, existing.id, body) : await createMobileDailyLog(token, { ...body, image_ids: start.imageIds })
    const stored = { ...start, logId: saved.id, serverUpdatedAt: saved.updated_at, status: saved.status }
    try { writeDraft(stored) } catch { /* 服务端已保存；当前作用域会明确提示本机写入失败。 */ }
    if (!current()) return null
    if (existing) {
      const missing = start.imageIds.filter(id => !existing!.images?.some(image => same(image.id, id)))
      if (missing.length) await bindMobileImages(token, saved.id, missing)
    }
    if (!current()) return null
    for(const sceneId of start.sceneIds||[]){await linkScene(token,sceneId,'daily',saved.id);if(!current())return null}
    const result = await getMobileDailyLog(token, saved.id)
    if (!current()) return null
    setDraft({ ...stored, serverUpdatedAt: result.updated_at, status: result.status }); setRecord(result); setDirty(false); persist({ ...stored, serverUpdatedAt: result.updated_at, status: result.status })
    return result
  }
  const run = async (submit: boolean) => {
    if (busyRef.current || locked) return
    const start = { ...draft, values: { ...draft.values }, imageIds: [...draft.imageIds], viewOnly: false, authorId: user.id }
    setError(''); setNotice('')
    const locallySaved = persist(start)
    setDraft(start)
    if (!online) { if (locallySaved) setNotice('离线：草稿已暂存在本机，尚未提交复核。联网后核对已上传影像并保存。'); return }
    const key = scope, currentEpoch = epoch.current
    readEpoch.current += 1
    const current = () => key === scopeRef.current && currentEpoch === epoch.current
    busyRef.current = true; setBusy(true)
    try {
      const saved = await saveOnline(start, current)
      if (!saved) return
      // 保存改变本地 logId，后续动作按原账号/项目及组件生命周期守护。
      const sameEditor = () => epoch.current === currentEpoch && latest.current.ownerId === start.ownerId && latest.current.projectId === start.projectId && latest.current.workpointId === start.workpointId && latest.current.date === start.date && latest.current.taskId === start.taskId
      if (submit) {
        const readiness = await getMobileReadiness(token, saved.id)
        if (!sameEditor()) return
        if (!readiness.ready) throw new Error(`尚不能提交：${readiness.missing.join('、')}`)
        const submitted = await submitMobileDailyLog(token, saved.id)
        readEpoch.current += 1
        const finalDraft = { ...start, logId: saved.id, serverUpdatedAt: submitted.updated_at, status: submitted.status }
        try { writeDraft(finalDraft) } catch { /* 已提交事实以服务端状态为准。 */ }
        if (!sameEditor()) return
        setDraft(finalDraft); setRecord(submitted); setRecords(items => [...items.filter(item => item.id !== submitted.id), submitted]); setDirty(false); setNotice('已提交复核，等待复核人核对；未批准数量不进入正式实绩。')
      } else setNotice('服务端草稿已保存，尚未提交复核。')
    } catch (err) { if (epoch.current === currentEpoch) setError(`${err instanceof Error ? err.message : '操作失败'}；人工输入已保留。`) }
    finally { if (epoch.current === currentEpoch) { busyRef.current = false; setBusy(false) } }
  }
  const openRecord = async (id: string) => {
    if (busyRef.current || !online) return
    persist(draft)
    const key = scope, currentEpoch = epoch.current
    try {
      const item = await getMobileDailyLog(token, id)
      if (key !== scopeRef.current || epoch.current !== currentEpoch) return
      if (!same(item.project_id, projectId)) throw new Error('日报不属于当前项目')
      const next = { ...seed({ workpointId: item.workpoint_id, date: item.date, imageIds: item.images?.map(image => image.id) || [] }, item.work_task_id || ''), values: valuesFrom(item), logId: item.id, status: item.status, serverUpdatedAt: item.updated_at, authorId: item.created_by, viewOnly: true }
      setDraft(next); setRecord(item); setDirty(false); setError(''); setNotice('已载入服务器日报。之前的本机输入仍保留。')
    } catch (err) { if (key === scopeRef.current && epoch.current === currentEpoch) setError(err instanceof Error ? err.message : '日报状态读取失败') }
  }
  useEffect(() => {if (initial?.logId && online) void openRecord(initial.logId)}, [initial?.logId])
  const updateValue = (key: keyof Values, value: string) => change({ ...draft, values: { ...draft.values, [key]: value } })
  return <section className="list-page mobile-diary" aria-label="手机施工日报">
    <div className="page-title"><div><h2>施工日报</h2><p>人工核对事实，保存草稿后提交复核；影像上传与日报提交分开。</p></div></div>
    {error && <div className="message error" role="alert">{error}</div>}
    {notice && <div className="message info" role="status">{notice}</div>}
    {!canWrite && <div className="message info">当前账号只读，可查看日报状态与退回原因。</div>}
    <section className="form-section">
      <label>施工日期<input type="date" value={draft.date} disabled={busy} onChange={event => changeContext(draft.workpointId, event.target.value)} /></label>
      <label>施工部位<select aria-label="施工部位" value={draft.workpointId} disabled={busy} onChange={event => changeContext(event.target.value, draft.date)}><option value="">请选择当前项目分项</option>{workpoints.map(point => <option key={point.id} value={point.id}>{point.path}</option>)}</select></label>
      <label>施工任务<select aria-label="施工任务" value={draft.taskId} disabled={busy || locked || !draft.workpointId} onChange={event => changeTask(event.target.value)}><option value="">请明确选择施工任务</option>{draft.taskId && !chosenTask && <option value={draft.taskId}>原任务未核实</option>}{tasks.map(task => <option key={task.id} value={task.id} disabled={task.status !== 'open'}>{task.process_name || task.process_code}{task.status !== 'open' ? '（已关闭）' : ''}</option>)}</select></label>
      {taskError && <p className="inline-error">{taskError}</p>}
      {chosenTask && <p className="meta-line">P6 {chosenTask.plans.map(plan => plan.task_code).join('、') || '未关联'} · 单位 {chosenTask.unit || '未知'} · 目标 {chosenTask.target_quantity ?? '未知'}；不会改写已填数量或单位。</p>}
      <fieldset className="diary-evidence" disabled={busy || locked}><legend>已上传影像（同账号、项目、部位及日期）</legend>
        {!eligibleImages.length && <p className="meta-line">暂无符合条件的已上传影像。请先完成上传；待上传队列不能提交日报。</p>}
        {eligibleImages.map(image => <label key={image.id}><input type="checkbox" checked={draft.imageIds.includes(image.id)} onChange={event => change({ ...draft, imageIds: event.target.checked ? [...new Set([...draft.imageIds, image.id])] : draft.imageIds.filter(id => id !== image.id) })} />{image.original_filename || '现场影像'}</label>)}
        <p className="meta-line">已选 {draft.imageIds.length} 份，联网保存前逐份核验服务端归属。</p>
      </fieldset>
    </section>
    <section className="form-section"><h3>人工确认事实</h3>
      <div className="diary-facts">{([['quantity_done', '完成工程量'], ['quantity_unit', '工程量单位'], ['personnel_count', '现场人数'], ['machinery_count', '机械台数']] as const).map(([key, label]) => <label key={key}>{label}<input aria-label={label} type={key === 'quantity_unit' ? 'text' : 'number'} min={0} step={key === 'quantity_done' ? 'any' : 1} disabled={busy || locked} value={draft.values[key]} onChange={event => updateValue(key, event.target.value)} /></label>)}</div>
      {!locked && <VoiceInput label="语音填写施工记录" disabled={busy} onConfirm={text => updateValue('process', [draft.values.process,text].filter(Boolean).join('\n').slice(0,2000))}/>}
      <label>工序内容<textarea aria-label="工序内容" rows={3} disabled={busy || locked} value={draft.values.process} onChange={event => updateValue('process', event.target.value)} /></label>
      <label>完成情况<textarea aria-label="完成情况" rows={3} disabled={busy || locked} value={draft.values.completion} onChange={event => updateValue('completion', event.target.value)} /></label>
      <label>现场问题<textarea aria-label="现场问题" rows={2} disabled={busy || locked} value={draft.values.issues} onChange={event => updateValue('issues', event.target.value)} /></label>
      {!!draft.sceneIds?.length&&<p className="meta-line">已选 {draft.sceneIds.length} 条服务器现场记录，保存时建立附件引用；不自动提交。</p>}
      {!!sources.length&&<section className="capture-card"><h3>引用的现场记录与资料</h3>{sources.map(r=><div key={r.id}><b>{r.title}</b><p>{r.note}</p><small>原记录日期：{r.record_date} · 影像{r.images.length}份</small>{r.documents.map(d=><button type="button" key={d.id} onClick={()=>void sceneDocumentUrl(token,r.id,d.id).then(url=>{const a=document.createElement('a');a.href=url;a.download=d.name;a.click();setTimeout(()=>URL.revokeObjectURL(url),60000)}).catch(e=>setError(e.message))}>{d.name} · 下载原资料</button>)}</div>)}</section>}
      {canWrite && !locked && onCapture && <button className="secondary-button" disabled={busy || !draft.workpointId || !draft.date} onClick={() => onCapture({workpointId:draft.workpointId,date:draft.date,imageIds:draft.imageIds,logId:draft.logId,taskId:draft.taskId})}>拍照补充本日报材料</button>}
      <p className="meta-line">本页支持人工填报，不生成 AI 结论或自动认价。</p>
      <p className="diary-status">{online ? '当前服务器状态' : '上次已知状态（离线未核实）'}：{labels[record?.status || draft.status] || record?.status || draft.status}{draft.logId ? '' : ' · 尚未保存到服务器'}</p>
      {record?.last_return?.reason && <div className="message error">退回原因：{record.last_return.reason}</div>}
      {locked && <p className="meta-line">当前记录只读；待复核与已批准内容不能在本页编辑。</p>}
      {canWrite && !locked && <div className="capture-actions"><button className="secondary-button" disabled={busy || !draft.workpointId} onClick={() => void run(false)}>{busy ? '处理中…' : online ? '保存草稿' : '保存本机草稿'}</button><button className="primary-button" disabled={busy || !online || !draft.imageIds.length} onClick={() => void run(true)}>提交复核</button></div>}
      {draft.logId && <button className="text-button" disabled={busy || !online} onClick={() => void openRecord(draft.logId!)}>刷新日报状态</button>}
    </section>
    <section className="form-section"><h3>所选日期的日报状态</h3>{!records.length ? <p className="meta-line">暂无已核实的服务器日报；本机草稿不等于已提交。</p> : records.map(item => <button className="diary-record" key={item.id} disabled={busy || !online} onClick={() => void openRecord(item.id)}><span>{labels[item.status] || item.status} · {item.process || '未填工序'}</span><small>{same(item.created_by, user.id) ? '本人编制' : '其他编制人 · 只读'}</small></button>)}</section>
  </section>
}
