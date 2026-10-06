import { useEffect, useState } from 'react'
import { Dialog, DialogTitle, DialogContent, DialogActions, Button } from '@mui/material'
import { CaptureIcon } from './CaptureIcon'
import './CaptureReference.css'
import { Photo } from './DemoPhoto'
import { demoParts, perceptionEvidence, type DemoEvidence } from './perceptionDemo'
import { useUIContext } from '../../store/UIContext'
import './PerceptionParallelPages.css'
import './ObservationReference.css'

type CommonProps = { hidden: boolean; projectKey: string; onDirty: (dirty: boolean) => void }
type UploadRow = { id: string; filename: string; asset: number; time: string; part: string; location: string; note: string; individual: boolean; status: '待上传' | '上传成功' | '上传失败' }
const initialUpload = (): UploadRow[] => perceptionEvidence.map((r, i) => ({ id: `capture-demo-${i + 1}`, filename: r.filename, asset: r.asset, time: [2, 4].includes(i) ? '' : `2026-10-06T${r.time}`, part: i === 1 ? demoParts[1] : '', location: '', note: '', individual: i === 1, status: '待上传' }))
const fields = ['工序', '可见机械', '可见人员', '工程量']
type Review = { selected: boolean[]; decisions: string[]; notes: string; confirmed: boolean; savedAt?: string }
const initialReview = (): Review => ({ selected: [true, false, false, false], decisions: ['确认工序', '待核对', '无法判断', '待补依据'], notes: '', confirmed: false })
const groups = [
  { id: 'road', title: '路基填筑', location: 'K12+300', range: '08:42—09:10', assets: [0, 3, 5], files: ['IMG_1006_0842.jpg', 'IMG_1006_0855.jpg', 'IMG_1006_0910.jpg'], process: '疑似路基填筑' },
  { id: 'bridge', title: '桥梁钢筋', location: 'K15+200', range: '10:15—10:30', assets: [1, 2], files: ['IMG_1006_1015.jpg', 'IMG_1006_1030.jpg'], process: '疑似钢筋安装' },
]

export function CaptureDemoPage({ hidden, projectKey, onDirty, onReceived, onImages, onObserve }: CommonProps & { onReceived: (rows: DemoEvidence[]) => void; onImages: () => void; onObserve: () => void }) {
  const { showSnackbar } = useUIContext()
  const [rows, setRows] = useState(initialUpload)
  const [active, setActive] = useState('capture-demo-1')
  const [selected, setSelected] = useState<string[]>(['capture-demo-1'])
  const [part, setPart] = useState('')
  const [location, setLocation] = useState('')
  const [dirty, setDirty] = useState(false)
  const [autoRecognize, setAutoRecognize] = useState(false)
  const [simulateFailure, setSimulateFailure] = useState(false)
  const [modal, setModal] = useState(false)
  const row = rows.find(r => r.id === active) || rows[0]
  useEffect(() => { onDirty(dirty) }, [dirty, onDirty])
  function patch(p: Partial<UploadRow>) { setRows(rs => rs.map(r => r.id === row.id ? { ...r, ...p } : r)); setDirty(true) }
  function apply(p = part, l = location) { setPart(p); setLocation(l); setRows(rs => rs.map(r => !r.individual && r.status === '待上传' ? { ...r, part: p, location: l } : r)); setDirty(true) }
  function add() { const n = rows.length + 1; const item: UploadRow = { ...initialUpload()[0], id: `capture-demo-${n}`, filename: `IMG_DEMO_${n}.jpg`, asset: (n - 1) % 6, part, location }; setRows(rs => [...rs, item]); setActive(item.id); setDirty(true); showSnackbar('已添加模拟影像，未读取或上传本机文件', 'info') }
  function upload(retry = false) {
    const targets = rows.filter(r => r.status === (retry ? '上传失败' : '待上传'))
    const success = targets.filter((_, i) => !simulateFailure || retry || i !== targets.length - 1)
    setRows(rs => rs.map(r => targets.some(t => t.id === r.id) ? { ...r, status: success.some(t => t.id === r.id) ? '上传成功' : '上传失败' } : r))
    onReceived(success.map(r => ({ id: r.id, filename: r.filename, asset: r.asset, time: r.time ? r.time.slice(11) : '未知', part: r.part, recognition: autoRecognize ? '已识别' : '待识别', review: autoRecognize ? '待核对' : '无观察记录', log: false })))
    setDirty(false); showSnackbar(`模拟接收${success.length}张${success.length < targets.length ? '，失败项可单独重试' : ''}，未上传文件或调用模型`, 'info')
  }
  function save() { try { localStorage.setItem(`${projectKey}:capture-draft`, JSON.stringify({ rows, part, location })); setDirty(false); showSnackbar('模拟采集草稿已保存到本机', 'success') } catch { showSnackbar('本机保存失败，请重试', 'error') } }
  function restore() { try { const stored = JSON.parse(localStorage.getItem(`${projectKey}:capture-draft`) || 'null'); const value = stored?.rows as UploadRow[] | null; if (!Array.isArray(value) || !value.length || !value.every(r => typeof r.filename === 'string' && typeof r.part === 'string' && typeof r.time === 'string' && typeof r.location === 'string' && typeof r.note === 'string' && typeof r.individual === 'boolean' && typeof r.id === 'string' && Number.isInteger(r.asset) && r.asset >= 0 && r.asset < 6 && ['待上传','上传成功','上传失败'].includes(r.status))) { showSnackbar('尚无有效本机草稿', 'info'); return }; setRows(value); setPart(typeof stored.part === 'string' ? stored.part : ''); setLocation(typeof stored.location === 'string' ? stored.location : ''); setActive(value[0].id); setDirty(false) } catch { showSnackbar('无法读取本机草稿', 'error') } }
  const pending = rows.filter(r => r.status === '待上传').length
  const failures = rows.filter(r => r.status === '上传失败').length
  return <section hidden={hidden} className="pp-page pp-capture" aria-label="模拟采集上传页面">
    <div className="pp-title"><h2>采集上传</h2><p>批量补充共同信息，只处理单张差异。</p></div>
    <div className="pp-capture-grid">
      <section className="pp-card pp-batch">
        <div className="pp-drop"><span><CaptureIcon name="cloud"/>添加示例照片，体验采集整理</span><button onClick={add}><CaptureIcon name="photo"/>添加影像</button><button onClick={() => setModal(true)}><CaptureIcon name="phone"/>手机采集</button></div>
        <div className="pp-reuse"><span>上一批示例设置：<b>路基填筑 · K12+300</b></span><button onClick={() => apply(demoParts[0], 'K12+300')}>沿用上一批</button><small>跨项目不沿用</small></div>
        <h3>本批公共信息</h3><div className="pp-fields"><label>施工分项<select aria-label="本批施工分项" value={part} onChange={e => { setPart(e.target.value); setDirty(true) }}><option value="">未指定</option>{demoParts.map(p => <option key={p}>{p}</option>)}</select></label><label>施工位置<input aria-label="本批施工位置" placeholder="选填，如桩号、部位" value={location} onChange={e => { setLocation(e.target.value); setDirty(true) }}/></label><span className="pc-help" title="批量设置不覆盖单独设置的资料"><CaptureIcon name="info"/></span><button onClick={() => apply()}><CaptureIcon name="file"/>应用到未单独设置的资料</button></div>
        <div className="pp-row-heading"><h3>本批资料 · {rows.length}张 · {pending ? '待上传' : '接收结果'}</h3><span>{pending ? `${pending}张待上传` : '模拟接收完成'}{failures ? ` · ${failures}张失败` : ''}</span></div>
        <div className="pp-table-scroll"><table className="pp-upload-table"><colgroup><col style={{width:'4%'}}/><col style={{width:'4%'}}/><col style={{width:'12%'}}/><col style={{width:'23%'}}/><col style={{width:'17%'}}/><col style={{width:'14%'}}/><col style={{width:'15%'}}/><col style={{width:'11%'}}/></colgroup><thead><tr><th><input type="checkbox" aria-label="选择本批全部资料" checked={selected.length === rows.length} onChange={e => setSelected(e.target.checked ? rows.map(r => r.id) : [])}/></th><th>#</th><th>缩略图</th><th>文件名</th><th>拍摄时间</th><th>施工分项</th><th>信息提示</th><th>操作</th></tr></thead><tbody>{rows.map((r, index) => <tr key={r.id} className={row.id === r.id ? 'selected' : ''}><td><input type="checkbox" aria-label={`选择采集资料 ${r.filename}`} checked={selected.includes(r.id)} onChange={e => setSelected(s => e.target.checked ? [...s, r.id] : s.filter(id => id !== r.id))}/></td><td>{index + 1}</td><td><button className="pp-file" aria-label={`预览 ${r.filename}`} onClick={() => setActive(r.id)}><Photo asset={r.asset}/></button></td><td><button className="pc-file-name" onClick={() => setActive(r.id)}>{r.filename}</button></td><td>{r.time ? `10月6日 ${r.time.slice(11)}` : '未知'}</td><td>{r.part || '未指定'}</td><td><span className={`pp-status ${r.status === '上传失败' ? 'error' : r.individual ? 'teal' : !r.time ? 'amber' : ''}`}>{r.status === '上传失败' || (!r.time && r.status === '待上传' && !r.individual) ? <CaptureIcon name="alert"/> : null}{r.status !== '待上传' ? r.status : r.individual ? '单独设置' : !r.time ? '时间待补' : '—'}</span></td><td><button className="pd-link" onClick={() => setActive(r.id)}><CaptureIcon name="edit"/>编辑</button></td></tr>)}</tbody></table></div>
        <div className="pp-batch-tools"><span>已选{selected.length}张</span><button disabled={!selected.length || !pending} onClick={() => { setRows(rs => rs.map(r => selected.includes(r.id) && r.status === '待上传' ? { ...r, part, location, individual: true } : r)); setDirty(true) }}>应用设置到所选</button><button disabled={!selected.length || !pending} onClick={() => { const remaining = rows.filter(r => !selected.includes(r.id) || r.status !== '待上传'); if (!remaining.length) { showSnackbar('请至少保留一张模拟资料', 'info'); return }; setRows(remaining); setSelected([]); setDirty(true) }}>移除所选待传资料</button></div>
      </section>
      <aside className="pp-right">
        <section className="pp-card"><div className="pp-row-heading"><h3>单张差异 · 按需修改</h3><div className="pc-navigation"><button aria-label="上一张采集资料" disabled={rows.indexOf(row) === 0} onClick={() => setActive(rows[rows.indexOf(row) - 1].id)}><CaptureIcon name="left"/></button><span>{rows.indexOf(row) + 1}/{rows.length}</span><button aria-label="下一张采集资料" disabled={rows.indexOf(row) === rows.length - 1} onClick={() => setActive(rows[rows.indexOf(row) + 1].id)}><CaptureIcon name="right"/></button></div></div><h3 className="pp-filename">{row.filename}</h3><Photo asset={row.asset} className="pp-upload-photo"/><details className="pc-time-meta"><summary><span>来源：电脑上传　拍摄时间：{row.time ? `${row.time.slice(5,10).replace('-','月')}日 ${row.time.slice(11)}（已读取）` : '未知'}</span><span className="pc-correct">修正</span></summary><label>拍摄时间<input type="datetime-local" aria-label="单张拍摄时间" disabled={row.status !== '待上传'} value={row.time} onChange={e => patch({ time: e.target.value })}/></label></details>
          <div className="pp-single-fields"><label>施工分项<select aria-label="单张施工分项" disabled={row.status !== '待上传'} value={row.part} onChange={e => patch({ part: e.target.value, individual: true })}><option value="">未指定</option>{demoParts.map(p => <option key={p}>{p}</option>)}</select></label><label>施工位置<input aria-label="单张施工位置" disabled={row.status !== '待上传'} value={row.location} onChange={e => patch({ location: e.target.value, individual: true })}/></label></div>
          <details><summary>添加现场说明（选填）</summary><textarea aria-label="单张现场说明" disabled={row.status !== '待上传'} value={row.note} onChange={e => patch({ note: e.target.value })}/></details><div className="pp-row-heading"><small className="pc-note"><CaptureIcon name="info"/>无差异无需逐张编辑。</small><button className="pd-primary" onClick={save}>保存本机草稿</button></div>
        </section>
        <section className="pp-card pp-check"><h3>检查摘要</h3><p>已读取时间 <b>{rows.filter(r => r.time).length}张</b> · 时间未知 {rows.filter(r => !r.time).length}张</p><p>分项已指定 <b>{rows.filter(r => r.part).length}张</b> · 未指定 {rows.filter(r => !r.part).length}张</p><small><CaptureIcon name="alert"/>时间未知可稍后补充。</small><small><CaptureIcon name="alert"/>未指定分项可在核对前补充。</small></section>
      </aside>
    </div>
    <footer className="pp-card pp-upload-footer"><div className="pp-row-heading"><b>未知信息保留，不自动补齐</b><label><input type="checkbox" checked={autoRecognize} onChange={e => setAutoRecognize(e.target.checked)}/>上传成功后提交模拟识别</label>{pending > 0 && <button className="pd-primary" onClick={() => upload()}><CaptureIcon name="upload"/>模拟上传{pending}张资料</button>}{failures > 0 && <button onClick={() => upload(true)}>重试失败项</button>}{rows.some(r => r.status === '上传成功') && <><button onClick={onImages}>查看现场影像</button><button onClick={onObserve}>前往AI观察</button></>}</div><details><summary>最近采集记录 / 模拟异常设置</summary><label><input type="checkbox" checked={simulateFailure} onChange={e => setSimulateFailure(e.target.checked)}/>模拟本批最后一张上传失败</label><p>本次成功{rows.filter(r => r.status === '上传成功').length}张，失败{failures}张 · 非服务器接收记录。</p><button onClick={restore}>恢复本机采集草稿</button></details><small>手机离线照片仅在本机；本页面模拟上传不发送文件、不写业务库。</small></footer>
    <Dialog open={modal} onClose={() => setModal(false)}><DialogTitle>手机采集 · 模拟入口</DialogTitle><DialogContent>当前为模拟展示。可添加示例资料体验整理流程；离线待传照片尚未进入服务器。</DialogContent><DialogActions><Button onClick={() => setModal(false)}>关闭</Button><Button onClick={() => { add(); setModal(false) }}>添加模拟采集资料</Button></DialogActions></Dialog>
  </section>
}

export function ObservationDemoPage({ hidden, projectKey, onDirty }: CommonProps) {
  const { showSnackbar } = useUIContext()
  const [reviews, setReviews] = useState<Record<string, Review>>({ road: initialReview(), bridge: initialReview() })
  const [activeId, setActiveId] = useState('road')
  const [photo, setPhoto] = useState(0)
  const [view, setView] = useState('pending')
  const [date, setDate] = useState('2026-10-06')
  const [part, setPart] = useState('')
  const [errors, setErrors] = useState(['上传失败', '识别失败'])
  const [dirtyIds, setDirtyIds] = useState<string[]>([])
  const [region, setRegion] = useState('')
  const [preview, setPreview] = useState(false)
  const [original, setOriginal] = useState<number | null>(null)
  const [editField, setEditField] = useState<number | null>(null)
  const group = groups.find(g => g.id === activeId)!
  const review = reviews[activeId]
  const matches = groups.filter(g => (!part || g.id === part) && date === '2026-10-06')
  const visible = matches.filter(g => view === 'done' ? reviews[g.id].confirmed : view === 'pending' ? !reviews[g.id].confirmed : false)
  const used = fields.map((_, i) => i).filter(i => review.selected[i])
  const ready = used.length > 0 && used.every(i => !['待核对', '待补依据'].includes(review.decisions[i]))
  useEffect(() => { onDirty(dirtyIds.length > 0) }, [dirtyIds, onDirty])
  function activate(id: string) { setActiveId(id); setPhoto(0); setRegion(''); setEditField(null) }
  function update(p: Partial<Review>) { setReviews(rs => ({ ...rs, [activeId]: { ...review, ...p, confirmed: false } })); setDirtyIds(ids => ids.includes(activeId) ? ids : [...ids, activeId]) }
  function save(confirm = false) {
    const saved = { ...review, confirmed: confirm, savedAt: new Date().toLocaleString('zh-CN', { hour12: false }) }
    try { const previous = JSON.parse(localStorage.getItem(`${projectKey}:group-review`) || '{}'); localStorage.setItem(`${projectKey}:group-review`, JSON.stringify({ ...previous, [activeId]: saved })); setReviews(rs => ({ ...rs, [activeId]: saved })); setDirtyIds(ids => ids.filter(id => id !== activeId)); showSnackbar(confirm ? '所选字段已模拟确认，仅存本机，不是业务事实或审批' : '分组核对草稿已存本机', 'success'); if (confirm) { const next = visible.find(g => g.id !== activeId); if (next) activate(next.id); else setView('done') } } catch { showSnackbar('本机保存失败，请重试', 'error') }
  }
  function restore() { try { const saved = JSON.parse(localStorage.getItem(`${projectKey}:group-review`) || '{}'); const valid = Object.fromEntries(Object.entries(saved).filter(([id, r]) => groups.some(g => g.id === id) && !!r && typeof r === 'object' && Array.isArray((r as Review).selected) && (r as Review).selected.length === 4 && (r as Review).selected.every(v => typeof v === 'boolean') && Array.isArray((r as Review).decisions) && (r as Review).decisions.length === 4 && (r as Review).decisions.every(v => ['待核对','确认工序','确认可见','无法判断','不采纳','待补依据'].includes(v)) && typeof (r as Review).notes === 'string' && typeof (r as Review).confirmed === 'boolean')) as Record<string, Review>; setReviews(rs => ({ ...rs, ...valid })); setDirtyIds([]); showSnackbar('已恢复本机模拟核对记录', 'info') } catch { showSnackbar('无法读取核对记录', 'error') } }
  const observations = [group.process, group.id === 'road' ? '挖掘机1台、运输车辆1辆（影像1可见）' : '无法可靠判断机械投入', '遮挡，无法可靠计数', '单张影像无法确定工程量，缺少测量依据']
  return <section hidden={hidden} className="pp-page pp-observe" aria-label="模拟AI观察页面">
    <div className="pp-observe-grid"><aside className="pp-card pp-groups"><h2>资料组</h2><div className="pp-fields"><label>日期<input aria-label="资料组日期" type="date" value={date} onChange={e => setDate(e.target.value)}/></label><label>施工分项<select aria-label="资料组分项" value={part} onChange={e => setPart(e.target.value)}><option value="">全部</option>{groups.map(g => <option value={g.id} key={g.id}>{g.title}</option>)}</select></label></div><div className="pp-chips">{[['pending', `待核对(${matches.filter(g => !reviews[g.id].confirmed).length}组)`], ['errors', `异常待办(${errors.length}项)`], ['done', `已处理(${matches.filter(g => reviews[g.id].confirmed).length}组)`]].map(([id, label]) => <button key={id} aria-pressed={view === id} className={view === id ? 'active' : ''} onClick={() => { setView(id); const next = matches.find(g => id === 'done' ? reviews[g.id].confirmed : !reviews[g.id].confirmed); if (next) activate(next.id) }}>{label}</button>)}</div>
      {visible.map(g => <button key={g.id} className={`pp-group ${g.id === activeId ? 'selected' : ''}`} onClick={() => activate(g.id)}><Photo asset={g.assets[0]}/><span><b>{g.title} · {g.location}</b><small>{g.range} · {g.assets.length}张影像</small><span className="pp-status teal">{reviews[g.id].confirmed ? '模拟确认所选字段' : reviews[g.id].savedAt ? '草稿已保存' : g.id === 'road' ? '核对草稿' : '未开始'}</span></span><span><CaptureIcon name="right"/></span></button>)}
      {!visible.length && view !== 'errors' && <p className="pp-empty">当前筛选暂无资料组。</p>}
      <details className="pp-error-list" open><summary>异常待办 · {errors.length}项</summary>{errors.map(error => <div className="pp-row-heading" key={error}><span className={`pp-status ${error === '上传失败' ? 'error' : 'amber'}`}><CaptureIcon name="alert"/>{error}<small>1项</small></span><button className="pd-link" onClick={() => { setErrors(es => es.filter(e => e !== error)); showSnackbar(`${error}模拟重试完成，未执行上传或识别`, 'info') }}>模拟重试</button></div>)}{!errors.length && <small>模拟异常已处理。</small>}</details><div className="pp-group-footer"><small>当前筛选{visible.length}组 · 分组依据：分项/位置/日期</small><button className="pd-link" onClick={restore}>恢复本机记录</button></div>
    </aside>
    <section className="pp-card pp-group-review">{view === 'errors' || !visible.some(g => g.id === activeId) ? <div className="pp-empty"><h2>{view === 'errors' ? '集中处理异常' : '暂无待查看资料组'}</h2><p>选择资料组开始核对。重试仅作用于模拟待办。</p></div> : <>
      <div className="pp-row-heading"><div><h2>{group.title} · {group.location}</h2><p>本组{group.assets.length}张 · 逐条结论可追溯原图</p></div><button disabled={visible.length < 2} onClick={() => activate(visible[(visible.findIndex(g => g.id === activeId) + 1) % visible.length].id)}>下一组 <CaptureIcon name="arrow"/></button></div>
      <Photo asset={group.assets[photo]} className="pp-group-photo">{group.id === 'road' && photo === 0 && ['A','B'].map(letter => <button key={letter} className={`pd-region region-${letter} ${region === letter ? 'highlight' : ''}`} aria-label={`资料组区域${letter}`} onClick={() => setRegion(letter)}><span>{letter} {letter === 'A' ? '挖掘机' : '运输车辆'}</span></button>)}<span className="pp-photo-name">{group.files[photo]}</span></Photo>
      <div className="pp-filmstrip">{group.assets.map((asset, i) => <div className="po-film-item" key={i}><button aria-label={`选择来源影像${i + 1}`} aria-pressed={photo === i} className={photo === i ? 'selected' : ''} onClick={() => { setPhoto(i); setRegion('') }}><Photo asset={asset}/><b>{group.files[i]}</b><small>影像{i + 1} · AI生成示意素材</small></button><button className="pd-link po-original" onClick={() => setOriginal(i)}><CaptureIcon name="photo"/>查看原图</button></div>)}</div>
      <div className="pp-use"><b>日报使用范围</b>{fields.map((f, i) => <label key={f}><input type="checkbox" aria-label={`日报选用${f}`} checked={review.selected[i]} onChange={e => update({ selected: review.selected.map((v, n) => n === i ? e.target.checked : v) })}/>{f}</label>)}<small>按需选用，不使用的字段保留原观察。</small></div>
      <h3>本次核对 · {used.map(i => fields[i]).join(' / ') || '尚未选用字段'}</h3><div className="pp-table-scroll"><table className="pp-review-table"><thead><tr><th>AI观察与依据</th><th>人工决定</th><th>使用状态</th></tr></thead><tbody>{used.map(i => <tr key={i}><td><b>{fields[i]}：{observations[i]}</b><div className="pp-source">依据：<button onClick={() => setPhoto(0)}>影像1</button>{i === 0 && <button onClick={() => setPhoto(1)}>影像2</button>}{i === 1 && group.id === 'road' && ['A','B'].map(l => <button key={l} onClick={() => { setPhoto(0); setRegion(l) }}>区域{l}</button>)}</div><details><summary>展开依据</summary><p>{i === 3 ? '需独立测量记录；本页面不生成或确认工程数量。' : '仅为模拟可见对象与作业线索，须结合原图及现场记录核对。'}</p></details></td><td><div className="po-decision"><select id={`po-decision-${i}`} aria-label={`资料组${fields[i]}人工决定`} value={review.decisions[i]} onChange={e => update({ decisions: review.decisions.map((v, n) => n === i ? e.target.value : v) })}>{(i === 0 ? ['待核对','确认工序','无法判断','不采纳'] : i === 3 ? ['待补依据','无法判断','不采纳'] : ['待核对','确认可见','无法判断','不采纳']).map(o => <option key={o}>{o}</option>)}</select><button className="pd-link po-edit" aria-label={`修改${fields[i]}决定`} onClick={() => { setEditField(i); document.getElementById(`po-decision-${i}`)?.focus() }}><CaptureIcon name="edit"/>修改</button><span className="pp-status amber">{review.confirmed ? '本机模拟确认' : '核对草稿'}</span></div>{editField === i && <small className="po-edit-hint">选择决定后，可在下方补充依据。</small>}</td><td>{review.decisions[i] === '不采纳' ? '不带入日报' : review.decisions[i] === '无法判断' ? '仅作待补事项' : '拟选入日报'}</td></tr>)}</tbody></table></div>
      <details><summary>其他观察（本次不使用）</summary>{fields.filter((_, i) => !review.selected[i]).map(f => <p key={f}>{f}：{observations[fields.indexOf(f)]}</p>)}</details><details><summary>人工补充与识别历史</summary><textarea aria-label="资料组人工补充" placeholder="填写修正内容或补充依据（选填）" value={review.notes} onChange={e => update({ notes: e.target.value })}/><p>固定模拟观察 · 原AI意见保留。{review.savedAt ? `本机保存：${review.savedAt}` : '尚未保存本机记录'}</p></details>
      <div className="pp-review-summary"><CaptureIcon name="info"/><span>本次{review.confirmed ? '已模拟确认' : '拟处理'}{used.length}项；其余字段保留，不带入日报。可见机械不等于实际投入。</span></div><div className="pp-review-actions"><small>确认仅作用于所选字段；非业务事实或审批。</small><button onClick={() => save()}><CaptureIcon name="save"/>保存草稿</button><button className="pd-primary" disabled={!ready || review.confirmed} onClick={() => save(true)}><CaptureIcon name="check"/>确认所选项并下一组</button><button onClick={() => setPreview(true)}><CaptureIcon name="eye"/>预览日报交接</button></div>
    </>}</section></div>
    <Dialog open={original !== null} onClose={() => setOriginal(null)} fullWidth maxWidth="md"><DialogTitle>示意原图 · {group.files[original ?? 0]}</DialogTitle><DialogContent><Photo asset={group.assets[original ?? 0]} className="po-original-photo"/><p>AI生成展示素材，非真实现场原件。</p></DialogContent><DialogActions><Button onClick={() => setOriginal(null)}>关闭原图</Button></DialogActions></Dialog>
    <Dialog open={preview} onClose={() => setPreview(false)} fullWidth><DialogTitle>模拟日报交接预览</DialogTitle><DialogContent><p>{group.title} · {group.location} · {group.files.length}张示意影像</p><h3>{review.confirmed && !dirtyIds.includes(activeId) ? '本机模拟确认字段' : '未提交确认 · 仅展示草稿'}</h3>{used.map(i => <p key={i}>{fields[i]}：{review.decisions[i]}{['待核对','待补依据','无法判断'].includes(review.decisions[i]) ? '（待补事项）' : review.decisions[i] === '不采纳' ? '（不带入）' : ''}</p>)}<p>未选字段不带入；不创建真实日报、不发布实绩。</p></DialogContent><DialogActions><Button onClick={() => setPreview(false)}>关闭预览</Button></DialogActions></Dialog>
  </section>
}
