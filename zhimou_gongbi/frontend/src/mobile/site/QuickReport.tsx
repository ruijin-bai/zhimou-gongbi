/** 现场快报：说一句/写一句/拍一张 → AI 整理成结构化草稿 → 只确认必要信息 → 提交复核 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { siteApi, SiteApiError } from './siteApi'
import { newClientId, siteStore, type QuickDraft, type StoredPhoto } from './siteStore'

interface Props { token: string; userId: string; projectId: string; online: boolean; onQueued: () => void }

type Phase = 'input' | 'analyzing' | 'confirm' | 'submitting' | 'done'

const CONF_TEXT: Record<string, string> = { high: '把握较大', medium: '请确认', low: '把握不足，请选择', none: '未找到候选' }

function useSpeech(onText: (t: string, final: boolean) => void) {
  const recRef = useRef<any>(null)
  const [listening, setListening] = useState(false)
  const Ctor = typeof window !== 'undefined' ? ((window as any).SpeechRecognition || (window as any).webkitSpeechRecognition) : null
  const start = () => {
    if (!Ctor) return false
    const rec = new Ctor()
    rec.lang = 'zh-CN'
    rec.interimResults = true
    rec.continuous = false
    rec.onresult = (e: any) => {
      let text = ''
      let final = false
      for (let i = e.resultIndex; i < e.results.length; i += 1) { text += e.results[i][0].transcript; final = final || e.results[i].isFinal }
      onText(text, final)
    }
    rec.onend = () => setListening(false)
    rec.onerror = () => setListening(false)
    recRef.current = rec
    rec.start()
    setListening(true)
    return true
  }
  const stop = () => { recRef.current?.stop(); setListening(false) }
  return { supported: !!Ctor, listening, start, stop }
}

export default function QuickReport({ token, userId, projectId, online, onQueued }: Props) {
  const key = `${userId}:${projectId}`
  const [draft, setDraft] = useState<QuickDraft | null>(null)
  const [phase, setPhase] = useState<Phase>('input')
  const [server, setServer] = useState<any>(null)
  const [form, setForm] = useState<Record<string, any>>({})
  const [confirmQty, setConfirmQty] = useState(false)
  const [msg, setMsg] = useState<{ type: 'ok' | 'err' | 'info'; text: string } | null>(null)
  const [dups, setDups] = useState<any[] | null>(null)
  const [dupReason, setDupReason] = useState('')
  const [result, setResult] = useState<any>(null)
  const [previews, setPreviews] = useState<string[]>([])
  const baseText = useRef('')
  const [todo, setTodo] = useState<{ work_task_id: string; label: string; unit: string }[]>([])
  useEffect(() => {
    siteApi.fieldBoard(token, projectId).then((d) => setTodo(d.unreported_today || [])).catch(() => setTodo([]))
  }, [token, projectId, phase === 'done'])

  const fresh = useCallback((): QuickDraft => ({ key, clientDraftId: newClientId(), projectId, text: '', channel: 'text', photos: [], updatedAt: Date.now() }), [key, projectId])
  useEffect(() => {
    siteStore.getDraft(key).then((d) => setDraft(d || fresh())).catch(() => setDraft(fresh()))
  }, [key, fresh])
  useEffect(() => { if (draft) siteStore.saveDraft(draft).catch(() => undefined) }, [draft])
  useEffect(() => {
    if (!draft) return undefined
    const urls = draft.photos.map((p) => URL.createObjectURL(p.blob))
    setPreviews(urls)
    return () => urls.forEach((u) => URL.revokeObjectURL(u))
  }, [draft?.photos.length])

  const speech = useSpeech((t, final) => {
    setDraft((d) => d && ({ ...d, channel: 'voice', text: (baseText.current ? baseText.current + '，' : '') + t }))
    if (final) baseText.current = ''
  })

  if (!draft) return <div className="site-card">加载中…</div>

  const addPhotos = (files: FileList | null) => {
    if (!files) return
    const add: StoredPhoto[] = Array.from(files).map((f) => ({ name: f.name || 'photo.jpg', type: f.type || 'image/jpeg', blob: f }))
    setDraft({ ...draft, photos: [...draft.photos, ...add].slice(0, 6), channel: draft.text ? draft.channel : 'photo' })
  }

  const uploadPhotos = async (d: QuickDraft) => {
    const photos = [...d.photos]
    for (let i = 0; i < photos.length; i += 1) {
      if (photos[i].uploadedId) continue
      const up = await siteApi.uploadPhoto(token, projectId, photos[i].blob, photos[i].name, `${d.clientDraftId}-p${i}`)
      photos[i] = { ...photos[i], uploadedId: up.id }
    }
    const next = { ...d, photos }
    setDraft(next)
    return next
  }

  const analyze = async () => {
    if (!draft.text.trim() && !draft.photos.length) { setMsg({ type: 'err', text: '请说一句、写一句或拍一张' }); return }
    setMsg(null); setPhase('analyzing')
    try {
      const d = await uploadPhotos(draft)
      const res = await siteApi.analyze(token, { project_id: projectId, client_draft_id: d.clientDraftId, text: d.text, channel: d.channel, image_ids: d.photos.map((p) => p.uploadedId).filter(Boolean) })
      setServer(res)
      setDraft({ ...d, serverDraftId: res.id })
      const f = res.parse?.fields || {}
      const top = res.parse?.candidates?.[0]
      const defaults = res.parse?.defaults || {}
      setForm({
        work_task_id: res.parse?.attribution_confidence === 'low' || res.parse?.attribution_confidence === 'none' ? '' : top?.work_task_id || '',
        quantity: f.quantity && top && top.unit && f.quantity.unit === top.unit ? f.quantity.value : (f.quantity?.value || ''),
        occurrence_date: f.occurrence_date?.value || new Date().toISOString().slice(0, 10),
        personnel_count: f.personnel_count?.value ?? defaults.personnel_count ?? '',
        machinery_count: f.machinery_count?.value ?? defaults.machinery_count ?? '',
      })
      setConfirmQty(false)
      setPhase('confirm')
    } catch (e) {
      const err = e as SiteApiError
      if (err.offline) {
        setMsg({ type: 'info', text: '当前无网络：原话和照片已保存在本机，联网后可继续整理（不会丢失）。' })
      } else setMsg({ type: 'err', text: err.message })
      setPhase('input')
    }
  }

  const candidates: any[] = server?.parse?.candidates || []
  const chosen = candidates.find((c) => c.work_task_id === form.work_task_id)
  const qField = server?.parse?.fields?.quantity
  const unitMismatch = chosen && qField && chosen.unit && qField.unit !== chosen.unit

  const confirmedPayload = (d: QuickDraft) => ({
    work_task_id: form.work_task_id, quantity: String(form.quantity), unit: chosen?.unit,
    occurrence_date: form.occurrence_date, personnel_count: form.personnel_count === '' ? null : Number(form.personnel_count),
    machinery_count: form.machinery_count === '' ? null : Number(form.machinery_count),
    machinery: server?.parse?.fields?.machinery?.value, image_ids: d.photos.map((p) => p.uploadedId).filter(Boolean),
    confirm_quantity: confirmQty,
  })

  const submit = async (allowDuplicate = false) => {
    setMsg(null); setPhase('submitting')
    let d = draft
    try { d = await uploadPhotos(draft) } catch { /* 离线：照片原件随离线包保存 */ }
    const confirmed = confirmedPayload(d)
    try {
      const res = await siteApi.submit(token, d.serverDraftId!, { confirmed, allow_duplicate: allowDuplicate, duplicate_reason: allowDuplicate ? dupReason : undefined })
      setResult(res); setPhase('done'); setDups(null)
      await siteStore.clearDraft(key)
    } catch (e) {
      const err = e as SiteApiError
      if (err.status === 409 && err.data?.duplicates) { setDups(err.data.duplicates); setPhase('confirm'); return }
      if (err.offline) {
        await siteStore.putOutbox({ clientDraftId: d.clientDraftId, userId, projectId, text: d.text, channel: d.channel,
          photos: d.photos, confirmed, allowDuplicate, duplicateReason: allowDuplicate ? dupReason : undefined, createdAt: Date.now(), attempts: 0 })
        await siteStore.clearDraft(key)
        onQueued()
        setResult({ queued: true }); setPhase('done')
        return
      }
      setMsg({ type: 'err', text: err.message }); setPhase('confirm')
    }
  }

  const restart = () => { setDraft(fresh()); setServer(null); setResult(null); setPhase('input'); setMsg(null); setDups(null) }

  if (phase === 'done') return (
    <div className="site-card" data-testid="qr-done">
      {result?.queued ? <>
        <h3>已存入离线待发</h3>
        <p>网络恢复后自动提交；同一条快报重复发送也只会生成一份日报。</p>
      </> : <>
        <h3>✅ 已提交复核</h3>
        <p>{result?.replayed ? '此快报之前已提交，返回原记录。' : '已生成日报并进入审核队列。审批人批准后才计入实绩账本。'}</p>
        <p className="muted">日报编号 {result?.draft?.daily_log_id?.slice(0, 8)}｜{result?.draft?.corrections?.length ? `你修正了 ${result.draft.corrections.length} 处AI建议（已记录）` : 'AI建议未被修改'}</p>
        {result?.audit?.flags && Object.keys(result.audit.flags).length > 0 && <p className="warn">数据审核员提示：{Object.values(result.audit.flags).flat().join('、')}（审核人会看到）</p>}
        {result?.hints?.length > 0 && <p className="warn">原话涉及安全情况，已提示安全巡检员。</p>}
      </>}
      <button className="site-btn primary" onClick={restart}>再报一条</button>
    </div>
  )

  return (
    <div>
      {phase !== 'confirm' && phase !== 'submitting' && (
        <div className="site-card">
          <div className="site-title">今天干了什么？</div>
          {todo.length > 0 ? <>
            <p className="muted small">今日待报（点一下开头，再补数量）：</p>
            <div className="chips">{todo.slice(0, 6).map((u) => (
              <button key={u.work_task_id} className="chip" data-testid="qr-todo-chip"
                onClick={() => setDraft({ ...draft, text: `${u.label}，完成 ` + draft.text })}>{u.label}</button>))}</div>
          </> : <p className="muted">例："K3+200到K3+450路基填筑1200方，15个人，挖掘机2台压路机1台"。不用选清单。</p>}
          <textarea className="site-text" data-testid="qr-text" rows={4} value={draft.text} placeholder="说一句或写一句"
            onChange={(e) => setDraft({ ...draft, text: e.target.value, channel: draft.channel === 'voice' ? 'voice' : 'text' })} />
          <div className="site-row">
            <button className={`site-btn ${speech.listening ? 'danger' : ''}`} data-testid="qr-mic" disabled={!speech.supported}
              onClick={() => { if (speech.listening) speech.stop(); else { baseText.current = draft.text; speech.start() } }}>
              {speech.listening ? '■ 停止' : '🎤 按一下说话'}
            </button>
            <label className="site-btn">📷 拍照<input type="file" accept="image/*" capture="environment" multiple hidden data-testid="qr-photo" onChange={(e) => addPhotos(e.target.files)} /></label>
          </div>
          {!speech.supported && <p className="muted small">此浏览器不支持语音识别，可用输入法语音键或直接打字。</p>}
          {previews.length > 0 && <div className="site-thumbs">{previews.map((u, i) => (
            <div key={i} className="thumb"><img src={u} alt="" /><button onClick={() => setDraft({ ...draft, photos: draft.photos.filter((_, j) => j !== i) })}>×</button></div>))}</div>}
          <button className="site-btn primary big" data-testid="qr-analyze" disabled={phase === 'analyzing'} onClick={analyze}>
            {phase === 'analyzing' ? '整理中…' : online ? 'AI 整理' : '离线保存（联网后整理）'}
          </button>
          {msg && <p className={msg.type === 'err' ? 'err' : 'muted'}>{msg.text}</p>}
        </div>
      )}
      {(phase === 'confirm' || phase === 'submitting') && server && (
        <div className="site-card" data-testid="qr-confirm">
          <div className="site-title">请确认 <span className="tag">{server.parse?.engine?.startsWith('rules') ? '规则整理' : server.parse?.engine}</span></div>
          <p className="muted small">"{draft.text}"</p>
          <div className="field">
            <label>归属施工任务 <span className="tag">{CONF_TEXT[server.parse?.attribution_confidence] || ''}</span></label>
            <div className="choices">
              {candidates.slice(0, 3).map((c) => (
                <button key={c.work_task_id} data-testid="qr-candidate" className={`choice ${form.work_task_id === c.work_task_id ? 'on' : ''}`} onClick={() => setForm({ ...form, work_task_id: c.work_task_id })}>
                  <b>{c.label}</b><span>{c.unit}{!c.has_price ? '｜缺单价' : ''}｜{c.score}分</span>
                </button>
              ))}
            </div>
            {chosen && <details className="small muted"><summary>为什么推荐这个</summary>{chosen.reasons.map((r: any, i: number) => <div key={i}>{r.points > 0 ? '+' : ''}{r.points} {r.factor}：{r.detail}</div>)}</details>}
          </div>
          <div className="field">
            <label>完成数量（{chosen?.unit || '—'}）{qField && <span className="muted small">　原话：“{qField.span}”</span>}</label>
            <input className="site-input" data-testid="qr-qty" inputMode="decimal" value={form.quantity} onChange={(e) => setForm({ ...form, quantity: e.target.value })} />
            {unitMismatch && <p className="warn small">原话单位 {qField.unit} 与任务单位 {chosen.unit} 不同，请按 {chosen.unit} 填写（系统不自动换算）。</p>}
          </div>
          <div className="grid2">
            <div className="field"><label>日期</label><input className="site-input" type="date" value={form.occurrence_date} onChange={(e) => setForm({ ...form, occurrence_date: e.target.value })} /></div>
            <div className="field"><label>人数{server.parse?.fields?.personnel_count ? '' : server.parse?.defaults?.personnel_count != null ? '（沿用上次）' : ''}</label><input className="site-input" data-testid="qr-personnel" inputMode="numeric" value={form.personnel_count} onChange={(e) => setForm({ ...form, personnel_count: e.target.value })} /></div>
            <div className="field"><label>机械台数{server.parse?.fields?.machinery_count ? '' : server.parse?.defaults?.machinery_count != null ? '（沿用上次）' : ''}</label><input className="site-input" data-testid="qr-machinery" inputMode="numeric" value={form.machinery_count} onChange={(e) => setForm({ ...form, machinery_count: e.target.value })} /></div>
            <div className="field"><label>照片</label><div className="site-row">{draft.photos.length} 张
              <label className="site-btn small">＋拍照<input type="file" accept="image/*" capture="environment" hidden data-testid="qr-photo2" onChange={async (e) => { addPhotos(e.target.files) }} /></label></div></div>
          </div>
          {server.parse?.hints?.map((h: any, i: number) => <p key={i} className="warn small">⚠ {h.text}</p>)}
          {!draft.photos.length && <p className="warn small">审批需要至少1张现场照片作佐证。</p>}
          {dups && (
            <div className="dup" data-testid="qr-dup">
              <b>疑似重复报量</b>：同一任务同一天已有 {dups.length} 条相同数量的记录。
              <input className="site-input" placeholder="如确为另一班次/作业面，请写明理由" value={dupReason} onChange={(e) => setDupReason(e.target.value)} />
              <button className="site-btn" data-testid="qr-dup-continue" disabled={!dupReason.trim()} onClick={() => submit(true)}>不是重复，继续提交</button>
            </div>
          )}
          <label className="check"><input type="checkbox" data-testid="qr-confirm-check" checked={confirmQty} onChange={(e) => setConfirmQty(e.target.checked)} /> 我确认数量和归属无误（AI整理值不会自动作为工程量）</label>
          <div className="site-row">
            <button className="site-btn" onClick={() => setPhase('input')}>返回修改原话</button>
            <button className="site-btn primary" data-testid="qr-submit" disabled={!confirmQty || !form.work_task_id || !form.quantity || phase === 'submitting'}
              onClick={() => submit(false)}>
              {phase === 'submitting' ? '提交中…' : '提交复核'}
            </button>
          </div>
          {msg && <p className={msg.type === 'err' ? 'err' : 'muted'}>{msg.text}</p>}
          <p className="muted small">{server.parse?.boundary}</p>
        </div>
      )}
    </div>
  )
}
