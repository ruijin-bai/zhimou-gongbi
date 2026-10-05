/** 安全随手拍：拍照→安全巡检员找疑似隐患（或人工登记）；我的整改任务：拍整改照片→提交复查 */
import { useEffect, useState } from 'react'
import { siteApi, SiteApiError } from './siteApi'

interface Props { token: string; userId: string; projectId: string }

function Thumb({ token, id }: { token: string; id: string }) {
  const [url, setUrl] = useState('')
  useEffect(() => {
    let u = ''
    siteApi.imageBlobUrl(token, id).then((x) => { u = x; setUrl(x) }).catch(() => undefined)
    return () => { if (u) URL.revokeObjectURL(u) }
  }, [token, id])
  return url ? <img src={url} alt="" className="snap-img" /> : <div className="snap-img" />
}

export default function SafetySnap({ token, userId, projectId }: Props) {
  const [images, setImages] = useState<any[]>([])
  const [busy, setBusy] = useState('')
  const [result, setResult] = useState<any>(null)
  const [manual, setManual] = useState<{ imageId: string; title: string; risk: string } | null>(null)
  const [issues, setIssues] = useState<any[]>([])
  const [rect, setRect] = useState<{ issue: any; note: string; file: File | null } | null>(null)
  const [msg, setMsg] = useState('')
  const [allPhotos, setAllPhotos] = useState(false)
  const load = () => {
    siteApi.myImages(token, projectId, userId).then(setImages).catch(() => undefined)
    siteApi.myIssues(token, projectId).then((rows) => setIssues(rows.filter((i) => i.owner_id === userId && ['dispatched', 'rectifying'].includes(i.status)))).catch(() => undefined)
  }
  useEffect(load, [token, projectId, userId])

  const snap = async (files: FileList | null) => {
    if (!files?.[0]) return
    setBusy('upload'); setMsg('')
    try {
      const up = await siteApi.uploadPhoto(token, projectId, files[0], files[0].name || 'safety.jpg', `safety-${Date.now()}`)
      await analyze(up.id)
      load()
    } catch (e) { setMsg((e as Error).message) } finally { setBusy('') }
  }
  const analyze = async (imageId: string) => {
    setBusy(imageId); setResult(null)
    try {
      const r = await siteApi.runSafety(token, projectId, imageId)
      setResult({ ...r, imageId })
    } catch (e) { setResult({ error: (e as SiteApiError).message, imageId }) } finally { setBusy('') }
  }
  const submitManual = async () => {
    if (!manual) return
    try {
      await siteApi.createIssue(token, { project_id: projectId, title: manual.title, category: '安全', risk_level: manual.risk, discovery_image_id: manual.imageId })
      setManual(null); setMsg('已人工登记安全问题，等待安全员派发')
    } catch (e) { setMsg((e as Error).message) }
  }
  const submitRect = async () => {
    if (!rect?.file) return
    setBusy('rect')
    try {
      let issue = rect.issue
      if (issue.status === 'dispatched') issue = await siteApi.transition(token, issue.id, { action: 'start', expected_version: issue.version })
      const up = await siteApi.uploadPhoto(token, projectId, rect.file, rect.file.name || 'rect.jpg', `rect-${issue.id}-${issue.version}`)
      await siteApi.transition(token, issue.id, { action: 'submit_review', expected_version: issue.version, rectification_note: rect.note, rectification_image_id: up.id })
      setRect(null); setMsg('整改已提交，等待安全员复查'); load()
    } catch (e) { setMsg((e as Error).message) } finally { setBusy('') }
  }

  return (
    <div>
      <div className="site-card">
        <div className="site-title">安全随手拍</div>
        <p className="muted small">照片交安全巡检员找疑似隐患，由安全员确认后才形成整改单。照片里的机械只作观察，不计台数。</p>
        <label className="site-btn primary big">📷 拍隐患照片<input type="file" accept="image/*" capture="environment" hidden onChange={(e) => snap(e.target.files)} /></label>
        {busy === 'upload' && <p className="muted">上传并分析中…</p>}
        {result && (
          <div className="snap-result" data-testid="snap-result">
            {result.error ? <p className="err">{result.error}</p> : <>
              <p><b>{result.run?.status === 'failed' ? '未能自动识别' : `发现疑似隐患 ${result.hazards?.length || 0} 项`}</b> <span className="tag">{result.run?.engine === 'sim-annotation' ? '仿真标注（非模型识别）' : result.run?.engine}</span></p>
              {result.run?.status === 'failed' && <p className="muted small">{result.run.error}</p>}
              {result.hazards?.map((h: any, i: number) => <p key={i}>⚠ {h.category}：{h.description}（{({ low: '低', medium: '中', high: '高', critical: '严重' } as Record<string, string>)[h.severity] || h.severity}风险）</p>)}
              {result.hazards?.length > 0 && <p className="muted small">已推送给安全员确认。</p>}
              {result.equipment_observed?.length > 0 && <p className="muted small">观察到：{result.equipment_observed.map((e: any) => e.name).join('、')}（仅观察）</p>}
            </>}
            <button className="site-btn small" onClick={() => setManual({ imageId: result.imageId, title: '', risk: 'medium' })}>我自己描述隐患</button>
          </div>
        )}
        {manual && (
          <div className="snap-result">
            <input className="site-input" placeholder="隐患描述" value={manual.title} onChange={(e) => setManual({ ...manual, title: e.target.value })} />
            <select className="site-input" value={manual.risk} onChange={(e) => setManual({ ...manual, risk: e.target.value })}>
              <option value="low">低</option><option value="medium">中</option><option value="high">高</option><option value="critical">严重</option>
            </select>
            <button className="site-btn primary" disabled={!manual.title.trim()} onClick={submitManual}>登记</button>
          </div>
        )}
        <div className="site-subtitle">我最近的照片</div>
        <div className="snap-grid">
          {images.slice(0, allPhotos ? images.length : 6).map((img) => (
            <div key={img.id} className="snap-item">
              <Thumb token={token} id={img.id} />
              <span className="snap-meta">{img.source_kind === 'synthetic' ? <span className="tag warn">仿真</span> : null}
                {img.remark ? <span className="muted small" title={img.remark}>{String(img.remark).slice(0, 12)}</span> : null}</span>
              <button className="site-btn small" data-testid="snap-analyze" disabled={!!busy} onClick={() => analyze(img.id)}>{busy === img.id ? '分析中…' : 'AI找隐患'}</button>
            </div>
          ))}
        </div>
        {images.length > 6 && !allPhotos && <button className="site-btn small" onClick={() => setAllPhotos(true)}>更多照片（{images.length}）</button>}
      </div>
      <div className="site-card">
        <div className="site-title">我的整改任务（{issues.length}）</div>
        {issues.map((i) => (
          <div key={i.id} className="todo-row">
            <div><b>{i.title}</b><div className="muted small">期限 {i.deadline || '—'}｜{i.status === 'dispatched' ? '待整改' : '整改中'}</div></div>
            <button className="site-btn small" data-testid="m-rectify" onClick={() => setRect({ issue: i, note: '', file: null })}>登记整改</button>
          </div>
        ))}
        {issues.length === 0 && <p className="muted">暂无</p>}
        {rect && (
          <div className="snap-result">
            <p><b>{rect.issue.title}</b></p>
            <textarea className="site-text" rows={2} placeholder="整改说明" value={rect.note} onChange={(e) => setRect({ ...rect, note: e.target.value })} />
            <label className="site-btn">📷 整改后照片{rect.file ? '（已选）' : ''}<input type="file" accept="image/*" capture="environment" hidden onChange={(e) => setRect({ ...rect, file: e.target.files?.[0] || null })} /></label>
            <button className="site-btn primary" disabled={!rect.note.trim() || !rect.file || busy === 'rect'} onClick={submitRect}>提交复查</button>
          </div>
        )}
      </div>
      {msg && <div className="site-toast">{msg}</div>}
    </div>
  )
}
