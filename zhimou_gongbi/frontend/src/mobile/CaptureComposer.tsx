import { useEffect, useRef, useState } from 'react'
import { captureApi, CaptureApiError } from '../api/captureRecords'
import type { CaptureCandidate, CaptureItemInput, LocalCaptureDraft, CaptureRecord } from '../types/capture'
import { captureDrafts } from './offlineQueue'
import { submitCapture } from './captureFlow'
import CaptureReview from './CaptureReview'
import { adaptLegacy, legacyDraft } from './legacyCapture'
import './capture.css'

interface Props { token: string; user: { id: string; role: string }; project: { id: string; name: string; timezone?: string | null }; online: boolean; initial?: { date: string; imageIds: string[]; workpointId?: string } }
const uuid = () => crypto.randomUUID()
function projectToday(timezone?: string | null) {
  if (timezone) {
    const parts = new Intl.DateTimeFormat('en-CA', { timeZone: timezone, year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(new Date())
    const part = (key: string) => parts.find(item => item.type === key)?.value
    return `${part('year')}-${part('month')}-${part('day')}`
  }
  const now = new Date()
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
}
function fresh(props: Props): LocalCaptureDraft {
  return { id: uuid(), schema: 1, ownerId: props.user.id, projectId: props.project.id, clientRecordId: uuid(),
    date: props.initial?.date || projectToday(props.project.timezone), rawText: '',
    items: [{ kind: 'activity_note', description: '', workpoint_id: props.initial?.workpointId || null }], imageIds: props.initial?.imageIds || [],
    savedAt: new Date().toISOString(), status: 'local_draft' }
}
export default function CaptureComposer(props: Props) {
  const { token, user, project, online } = props
  const [draft, setDraft] = useState(() => fresh(props))
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [storage, setStorage] = useState('尚未保存')
  const [error, setError] = useState('')
  const [candidates, setCandidates] = useState<CaptureCandidate[]>([])
  const [candidateError, setCandidateError] = useState('')
  const [serverReadback, setServerReadback] = useState<CaptureRecord | null>(null)
  const [history, setHistory] = useState<LocalCaptureDraft[]>([])
  const writes = useRef(Promise.resolve())
  const currentDraft = useRef(draft); currentDraft.current = draft
  const alive = useRef(true)
  const busyRef = useRef(false)
  const canWrite = ['admin', 'manager', 'project_manager', 'technician'].includes(user.role)
  const locked = busy || draft.status === 'accepted' || draft.status === 'pending_receipt' || draft.status === 'archived' || !canWrite
  const persist = async (value: LocalCaptureDraft) => {
    const task = writes.current.catch(() => {}).then(() => captureDrafts.put(value)).then(() => {})
    writes.current = task
    await task
    if (alive.current) {
      setStorage('本机已保存')
      setHistory(previous => [value, ...previous.filter(item => item.id !== value.id)])
    }
  }
  useEffect(() => {
    alive.current = true
    captureDrafts.list(user.id, project.id).then(items => {
      if (!alive.current) return
      setHistory(items)
      const previous = items.find(item => !['accepted', 'archived'].includes(item.status))
      if (previous && !props.initial) setDraft(previous)
      else if (!props.initial) {
        const adapted = adaptLegacy(legacyDraft(user.id, project.id, key => localStorage.getItem(key)), items, uuid)
        if (adapted) setDraft(adapted)
      }
      setLoading(false)
    }).catch(() => { if (alive.current) { setStorage('本机保存不可用'); setError('本机存储不可用，请保持页面打开；服务端回执确认前不显示成功'); setLoading(false) } })
    return () => { alive.current = false }
  }, [user.id, project.id]) // component is keyed by account/project
  useEffect(() => {
    if (loading || !canWrite) return
    setStorage('正在保存本机')
    const timeout = window.setTimeout(() => persist(draft).catch(() => { if (alive.current) setStorage('本机保存失败，输入仍在当前页面') }), 200)
    return () => window.clearTimeout(timeout)
  }, [draft, loading, canWrite]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!online || !canWrite) return
    let active = true
    captureApi.candidates(token, project.id, props.initial?.workpointId).then(rows => {
      if (!active) return
      setCandidates(rows.slice(0, 3)); setCandidateError('')
      const assigned = rows.filter(row => row.assigned)
      if (assigned.length === 1) setDraft(previous => previous.status === 'local_draft' && !previous.record && !previous.items[0]?.work_task_id && !previous.items[0]?.description
        ? { ...previous, items: previous.items.map((item, index) => index === 0 ? { ...item, work_task_id: assigned[0].id, workpoint_id: assigned[0].workpoint_id, process: assigned[0].name, unit: assigned[0].unit } : item) } : previous)
    }).catch(() => { if (active) setCandidateError('任务候选暂不可用，可以先受理，后台再关联') })
    return () => { active = false }
  }, [token, project.id, online, canWrite])
  useEffect(() => {
    if (draft.status === 'accepted' || storage === '本机已保存') return
    const guard = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = '' }
    window.addEventListener('beforeunload', guard)
    return () => window.removeEventListener('beforeunload', guard)
  }, [draft.status, storage])
  const change = (patch: Partial<LocalCaptureDraft>) => { setError(''); setDraft(previous => ({ ...previous, ...patch, savedAt: new Date().toISOString() })) }
  const changeItem = (index: number, patch: Partial<CaptureItemInput>) => change({ items: draft.items.map((item, i) => i === index ? { ...item, ...patch } : item) })
  const run = async () => {
    if (busyRef.current || !canWrite || ['accepted', 'archived'].includes(draft.status)) return
    setError('')
    if (!draft.items.every(item => item.description.trim())) { setError('请填写每项现场情况'); return }
    busyRef.current = true; setBusy(true)
    const snapshot = structuredClone(draft)
    try {
      await persist(snapshot)
      if (!online) return
      const result = await submitCapture(snapshot, token, captureApi, async value => {
        await persist(value)
        if (alive.current) { currentDraft.current = value; setDraft(value) }
      }, () => alive.current, uuid)
      if (alive.current) {
        setDraft(result)
        if (result.status === 'accepted' && result.legacyKey && result.record) {
          try {
            const original = JSON.parse(localStorage.getItem(result.legacyKey) || 'null')
            if (original?.ownerId === user.id && original.projectId === project.id && !original.logId)
              localStorage.setItem(result.legacyKey, JSON.stringify({ ...original, captureRecordId: result.record.id, status: 'capture_accepted', viewOnly: true }))
          } catch { /* Accepted receipt is durable in IndexedDB and server; original draft stays intact. */ }
        }
      }
    } catch (err) {
      if (alive.current) {
        setError(`${err instanceof Error ? err.message : '未确认受理状态'}；输入已保留`)
        if (err instanceof CaptureApiError && [400, 403, 422].includes(err.status)) {
          const recoverable = { ...currentDraft.current, status: currentDraft.current.record ? 'server_draft' as const : 'local_draft' as const, submitAttempt: undefined, createAttempt: undefined }
          setDraft(recoverable); await persist(recoverable).catch(() => {})
        }
      }
    } finally { if (alive.current) { busyRef.current = false; setBusy(false) } }
  }
  const readback = async () => {
    if (busyRef.current) return
    busyRef.current = true; setBusy(true)
    try {
      const result = await captureApi.byClientId(token, project.id, draft.clientRecordId)
      if (alive.current) setServerReadback(result)
    } catch (err) { if (alive.current) setError(err instanceof Error ? err.message : '回读失败') }
    finally { if (alive.current) { busyRef.current = false; setBusy(false) } }
  }
  const useReadback = async () => {
    if (!serverReadback || busyRef.current) return
    busyRef.current = true; setBusy(true)
    try {
      // Preserve local input separately before explicitly loading server content.
      await persist({ ...draft, id: uuid(), status: 'archived', savedAt: new Date().toISOString() })
      const value: LocalCaptureDraft = { ...draft, record: serverReadback, status: serverReadback.items.some(item => ['draft', 'confirmed'].includes(item.state)) ? 'server_draft' : 'accepted',
        date: serverReadback.occurrence_date, rawText: serverReadback.raw_text || '', items: serverReadback.items,
        imageIds: serverReadback.image_ids || [], createAttempt: undefined, submitAttempt: undefined, savedAt: new Date().toISOString() }
      await persist(value)
      if (alive.current) { setDraft(value); setServerReadback(null); setError('') }
    } catch (err) { if (alive.current) setError(err instanceof Error ? err.message : '本机保存失败，未替换输入') }
    finally { if (alive.current) { busyRef.current = false; setBusy(false) } }
  }
  if (loading) return <p>正在恢复本机草稿…</p>
  return <section className="capture-composer" aria-label="现场简填">
    <h2>现场简填</h2>
    <p className="meta-line">填写现场情况；可用手机输入法语音转成文字。照片与附件可选。</p>
    <p role="status">{draft.status === 'accepted' ? '服务端已受理' : draft.status === 'archived' ? '旧本机输入（未重新提交）' : draft.status === 'pending_receipt' ? '受理回执待确认，请重试核对' : online ? '尚未提交' : '离线 · 尚未同步'} · {storage}</p>
    {!!history.filter(item => item.items.some(row => row.description.trim() || row.quantity != null)).length && <details><summary>本机草稿与受理记录</summary>
      <select aria-label="本机记录" disabled={busy} value={draft.id} onChange={event => { const item = history.find(row => row.id === event.target.value); if (item) { setDraft(item); setError(''); setServerReadback(null) } }}>
        {!history.some(item => item.id === draft.id) && <option value={draft.id}>当前输入</option>}
        {history.filter(item => item.id === draft.id || item.items.some(row => row.description.trim() || row.quantity != null)).map(item => <option key={item.id} value={item.id}>{item.date} · {item.status === 'accepted' ? '已受理' : item.status === 'archived' ? '旧输入' : '未同步完成'} · {item.items[0]?.description.slice(0, 24)}</option>)}
      </select></details>}
    {error && <p className="capture-error" role="alert">{error}</p>}
    {error && online && <button type="button" disabled={busy} onClick={() => void readback()}>回读服务器当前状态</button>}
    {serverReadback && <><CaptureReview record={serverReadback} /><button type="button" disabled={busy} onClick={() => void useReadback()}>载入服务器当前内容</button></>}
    {!canWrite && <p>当前岗位只读，可查看已发布记录。</p>}
    {draft.status !== 'accepted' && <>
      <label>施工日期<input aria-label="施工日期" type="date" value={draft.date} disabled={locked || (!!draft.record && draft.record.status !== 'draft')} onChange={e => change({ date: e.target.value })} /></label>
      {draft.items.map((item, index) => <fieldset key={index} disabled={locked || (!!item.state && !['draft', 'confirmed'].includes(item.state))}>
        <legend>第 {index + 1} 项</legend>
        <label>现场情况<textarea aria-label={`现场情况 ${index + 1}`} rows={3} value={item.description} onChange={e => changeItem(index, { description: e.target.value })} /></label>
        <div className="capture-fields"><label>完成工程量（可空）<input aria-label={`完成工程量 ${index + 1}`} inputMode="decimal" value={item.quantity || ''} disabled={['safety_clue', 'quality_clue'].includes(item.kind)} onChange={e => changeItem(index, { quantity: e.target.value || null, kind: e.target.value ? 'quantity_report' : 'activity_note' })} /></label>
          <label>单位<input aria-label={`单位 ${index + 1}`} value={item.unit || ''} onChange={e => changeItem(index, { unit: e.target.value })} /></label></div>
        <label>位置（可空）<input aria-label={`位置 ${index + 1}`} value={item.location_text || ''} onChange={e => changeItem(index, { location_text: e.target.value })} /></label>
        <label>施工任务<select aria-label={`施工任务 ${index + 1}`} value={item.work_task_id || ''} onChange={e => {
          const task = candidates.find(row => row.id === e.target.value)
          changeItem(index, { work_task_id: task?.id || null, workpoint_id: task?.workpoint_id || null, process: task?.name || null, ...(task?.unit ? { unit: task.unit } : {}) })
        }}><option value="">未匹配 · 先受理，后台关联</option>{candidates.map(task => <option key={task.id} value={task.id}>{task.name} · {task.reason}</option>)}</select></label>
        <label>记录类型<select aria-label={`记录类型 ${index + 1}`} value={item.kind} onChange={e => changeItem(index, { kind: e.target.value as CaptureItemInput['kind'], ...(e.target.value !== 'quantity_report' ? { quantity: null } : {}) })}>
          <option value="activity_note">情况记录</option><option value="quantity_report">工程量上报</option><option value="safety_clue">安全线索</option><option value="quality_clue">质量线索</option></select></label>
      </fieldset>)}
      {candidateError && <p className="meta-line">{candidateError}</p>}
      {!!draft.imageIds.length && <p>已选可选照片 {draft.imageIds.length} 张</p>}
      <div className="capture-actions"><button type="button" disabled={locked || !!draft.record} onClick={() => change({ items: [...draft.items, { kind: 'activity_note', description: '' }] })}>再记一项</button>
        <button type="button" className="capture-submit" disabled={busy || !canWrite || draft.status === 'archived'} onClick={() => void run()}>{busy ? '正在核对受理…' : online ? draft.status === 'pending_receipt' ? '重试并核对回执' : '提交' : '保存本机草稿'}</button></div>
    </>}
    {draft.record && draft.status === 'accepted' && <><CaptureReview record={draft.record} /><button type="button" onClick={() => setDraft(fresh(props))}>记下一条</button></>}
  </section>
}
