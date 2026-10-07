import { useSearchParams } from 'react-router-dom'
import React, { useEffect, useRef, useState } from 'react'
import { Dialog, DialogTitle, DialogContent, DialogActions, Button } from '@mui/material'
import { WorkbenchIcon } from '../home/WorkbenchIcon'
import { useProject } from '../../store/ProjectContext'
import { useUIContext } from '../../store/UIContext'
import { demoFields, demoOptions, demoParts, demoObservation, newDemoDraft, perceptionEvidence, type DemoDraft, type DemoDecision, type DemoEvidence } from './perceptionDemo'
import './PerceptionDemoWorkbench.css'
import { Photo } from './DemoPhoto'
import { CaptureDemoPage, ObservationDemoPage } from './PerceptionParallelPages'

type View = 'all' | 'unassigned' | 'failed' | 'review' | 'unused'
const views: [View, string][] = [['all', '全部'], ['unassigned', '未指定分项'], ['failed', '识别失败'], ['review', '待人工核对'], ['unused', '未引用']]
function matches(row: DemoEvidence, view: View) { return view === 'all' || view === 'unassigned' && !row.part || view === 'failed' && row.recognition === '识别失败' || view === 'review' && row.recognition === '已识别' && row.review !== '已确认' || view === 'unused' && !row.log }
function Badge({ text }: { text: string }) { const tone = text === '识别失败' ? 'red' : ['待核对', '待识别', '草稿'].includes(text) ? 'amber' : ['已指定', '确认可见'].includes(text) ? 'teal' : ['已识别', '已确认'].includes(text) ? 'blue' : 'neutral'; return <span className={`pd-badge ${tone}`}>{text}</span> }

export default function PerceptionDemoWorkbench({ onOpenReal }: { onOpenReal: () => void }) {
  const [entryParams] = useSearchParams()
  const { currentProject } = useProject()
  const { showSnackbar, setUnsavedChanges } = useUIContext()
  const storageKey = `gongbi:perception-demo:v1:${currentProject?.id || 'preview'}`
  const [rows, setRows] = useState(perceptionEvidence)
  const [drafts, setDrafts] = useState<Record<string, DemoDraft>>(() => {
    try { const value = JSON.parse(localStorage.getItem(storageKey) || '{}'); return Object.fromEntries(Object.entries(value).filter(([id, item]) => perceptionEvidence.some(row => row.id === id) && !!item && typeof item === 'object' && typeof (item as DemoDraft).part === 'string' && (item as DemoDraft).decisions?.length === 4 && (item as DemoDraft).decisions.every(decision => demoOptions.includes(decision)))) as Record<string, DemoDraft> } catch { return {} }
  })
  const [dirty, setDirty] = useState<Set<string>>(new Set())
  const [selected, setSelected] = useState(new Set(['perception-demo-1', 'perception-demo-2']))
  const [activeId, setActiveId] = useState(()=>perceptionEvidence.some(x=>x.id===entryParams.get('demo_image'))?entryParams.get('demo_image')!:'perception-demo-1')
  const [view, setView] = useState<View>('all')
  const [grid, setGrid] = useState(false)
  const [open, setOpen] = useState(true)
  const [partFilter, setPartFilter] = useState('')
  const [personFilter, setPersonFilter] = useState('')
  const [dateFilter, setDateFilter] = useState('')
  const [applied, setApplied] = useState({ part: '', person: '', date: '' })
  const [page, setPage] = useState(1)
  const [size, setSize] = useState(10)
  const [ratio, setRatio] = useState(49)
  const [region, setRegion] = useState<'A' | 'B' | null>(null)
  const [dialog, setDialog] = useState<'photo' | 'upload' | 'mobile' | 'handoff' | 'log' | null>(null)
  const [tab, setTab] = useState(()=>['images','upload','ai'].includes(entryParams.get('demo_tab')||'')?entryParams.get('demo_tab')!:'images')
  const [captureDirty, setCaptureDirty] = useState(false)
  const [observeDirty, setObserveDirty] = useState(false)
  const workspace = useRef<HTMLDivElement>(null)
  const busyDragging = useRef(false)
  const selectAll = useRef<HTMLInputElement>(null)
  const inspector = useRef<HTMLElement>(null)
  const active = rows.find(row => row.id === activeId) || rows[0]
  const draft = drafts[active.id] || newDemoDraft(active)
  const observations = demoObservation(active)
  const filtered = rows.filter(row => matches(row, view) && (!applied.part || row.part === applied.part) && (!applied.date || applied.date === '2026-10-06') && (!applied.person || applied.person === 'demo'))
  const count = Math.max(1, Math.ceil(filtered.length / size))
  const visible = filtered.slice((Math.min(page, count) - 1) * size, Math.min(page, count) * size)
  const allSelected = visible.length > 0 && visible.every(row => selected.has(row.id))
  const partialSelected = visible.some(row => selected.has(row.id)) && !allSelected
  const decided = active.recognition === '已识别' ? draft.decisions.filter(value => value !== '待核对').length : 0

  useEffect(() => { document.body.dataset.perceptionDemo = 'true'; return () => { delete document.body.dataset.perceptionDemo } }, [])
  useEffect(() => { setUnsavedChanges(dirty.size > 0 || captureDirty || observeDirty, undefined, { message: '模拟核对草稿尚未保存。离开会丢失本轮未保存的选择；已保存的本机草稿会保留。' }); return () => setUnsavedChanges(false) }, [dirty, captureDirty, observeDirty, setUnsavedChanges])
  useEffect(() => { if (selectAll.current) selectAll.current.indeterminate = partialSelected }, [partialSelected])
  useEffect(() => {
    const move = (e: PointerEvent) => { if (!busyDragging.current || !workspace.current) return; const bounds = workspace.current.getBoundingClientRect(); setRatio(Math.max(39, Math.min(62, (e.clientX - bounds.left) / bounds.width * 100))) }
    const end = () => { busyDragging.current = false }
    window.addEventListener('pointermove', move); window.addEventListener('pointerup', end); window.addEventListener('pointercancel', end)
    return () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', end); window.removeEventListener('pointercancel', end) }
  }, [])

  function updateDraft(patch: Partial<DemoDraft>) { setDrafts(previous => ({ ...previous, [active.id]: { ...draft, ...patch } })); setDirty(previous => new Set(previous).add(active.id)) }
  function save() {
    const saved = { ...drafts, [active.id]: { ...draft, savedAt: new Date().toLocaleString('zh-CN', { hour12: false }) } }
    try { const previousSaved = JSON.parse(localStorage.getItem(storageKey) || '{}'); localStorage.setItem(storageKey, JSON.stringify({ ...previousSaved, [active.id]: saved[active.id] })); setDrafts(saved); setDirty(previous => { const next = new Set(previous); next.delete(active.id); return next }); showSnackbar('模拟核对草稿已保存到本机，未提交业务确认', 'success') }
    catch { showSnackbar('浏览器无法保存草稿，请保留当前页面后重试', 'error') }
  }
  function activate(id: string) { setActiveId(id); setOpen(true); setRegion(null); if (window.innerWidth < 1200) requestAnimationFrame(() => inspector.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })) }
  function toggle(id: string) { setSelected(previous => { const next = new Set(previous); next.has(id) ? next.delete(id) : next.add(id); return next }) }
  function recognize() {
    setRows(previous => previous.map(row => selected.has(row.id) && row.recognition !== '识别失败' ? { ...row, recognition: '已识别', review: '待核对' } : row))
    const failures = rows.filter(row => selected.has(row.id) && row.recognition === '识别失败')
    setSelected(new Set(failures.map(row => row.id)))
    showSnackbar(`模拟识别完成：${selected.size - failures.length}张完成${failures.length ? `，${failures.length}张模拟失败，保留选择` : ''}。未调用模型`, failures.length ? 'warning' : 'success')
  }
  function addDemo() {
    const n = rows.length + 1
    const row: DemoEvidence = { id: `perception-demo-${n}`, filename: `IMG_DEMO_${String(n).padStart(4, '0')}.jpg`, time: '17:45', part: '', asset: (n - 1) % 6, recognition: '待识别', review: '无观察记录', log: false }
    setRows(previous => [...previous, row]); setView('all'); setApplied({ part: '', person: '', date: '' }); setPage(1); activate(row.id); setDialog(null); setTab('images'); showSnackbar('已添加一条模拟采集资料，仅本次页面展示', 'success')
  }
  const activeIndex = rows.findIndex(row => row.id === active.id)
  const rowCells = (row: DemoEvidence) => <><td><input type="checkbox" aria-label={`选择模拟影像 ${row.filename}`} checked={selected.has(row.id)} onChange={() => toggle(row.id)} /></td><td><button className="pd-evidence" onClick={() => activate(row.id)}><Photo asset={row.asset}/><span><strong>{row.filename}</strong><small>手机 · 示例技术员</small></span></button></td><td>10月6日<small>{row.time}</small></td><td><Badge text={row.part ? '已指定' : '未指定'}/></td><td><Badge text={row.recognition}/></td><td>{drafts[row.id]?.savedAt ? <Badge text="草稿已保存"/> : <Badge text={row.review}/>}</td><td>{row.log ? <button className="pd-link" onClick={() => { activate(row.id); setDialog('log') }}>查看日报</button> : '未引用'}</td></>

  return <div className="perception-demo">
    <header className="pd-heading"><div><h1>现场感知</h1><p>汇集现场采集资料，核对施工事实，为施工日报提供可追溯依据。</p></div><div className="pd-heading-actions"><button className="pd-primary" onClick={() => setTab('upload')}><WorkbenchIcon name="photo"/>上传现场影像</button><button onClick={() => setDialog('mobile')}><WorkbenchIcon name="camera"/>手机采集</button></div></header>
    <div className="pd-top-row"><nav aria-label="现场感知模拟工作区">{[['images', '现场影像'], ['upload', '采集上传'], ['ai', 'AI观察']].map(([value, label]) => <button key={value} aria-pressed={tab === value} className={tab === value ? 'active' : ''} onClick={() => { setTab(value) }}>{label}</button>)}</nav><div className="pd-process">{['查找资料', '核对观察', '保存核对', '交接日报'].map((step, i) => <React.Fragment key={step}>{i > 0 && <span className="pd-arrow">→</span>}<span><b>{i + 1}</b>{step}</span></React.Fragment>)}</div></div>
    <div className="pd-mode-line" role="note" aria-label="数据与保存范围"><span><Badge text="模拟展示"/> 固定示例；模拟上传与识别不传文件、不调用模型。保存仅存本机，不确认业务事实；清理浏览器数据后可能丢失。</span><button className="pd-link" onClick={onOpenReal}>查看真实资料</button></div>
    <div hidden={tab !== 'images'} ref={workspace} className={`pd-workspace ${open ? '' : 'is-collapsed'}`} style={open ? { gridTemplateColumns: `minmax(0, ${ratio}fr) 12px minmax(0, ${100 - ratio}fr)` } : undefined}>
      <section className="pd-summary" aria-label="模拟现场资料汇总">
        <div className="pd-panel-heading"><h2>现场资料汇总</h2><div className="pd-view-switch"><button className={!grid ? 'active' : ''} aria-pressed={!grid} onClick={() => setGrid(false)}><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M6 5h11M6 10h11M6 15h11M2 5h1M2 10h1M2 15h1"/></svg>列表</button><button className={grid ? 'active' : ''} aria-pressed={grid} onClick={() => setGrid(true)}><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M2 2h6v6H2Zm10 0h6v6h-6ZM2 12h6v6H2Zm10 0h6v6h-6Z"/></svg>网格</button></div><small>示例资料 · 各状态独立</small></div>
        <div className="pd-filters"><label>施工分项<select aria-label="模拟施工分项筛选" value={partFilter} onChange={e => setPartFilter(e.target.value)}><option value="">请选择</option>{demoParts.map(part => <option key={part}>{part}</option>)}</select></label><label>上传人<select aria-label="模拟上传人筛选" value={personFilter} onChange={e => setPersonFilter(e.target.value)}><option value="">请选择</option><option value="demo">示例技术员</option></select></label><label>拍摄日期<input type="date" aria-label="模拟拍摄日期筛选" value={dateFilter} onChange={e => setDateFilter(e.target.value)}/></label><button className="pd-teal" onClick={() => { setApplied({ part: partFilter, person: personFilter, date: dateFilter }); setPage(1); setSelected(new Set()) }}>筛选</button>{(applied.part || applied.date || applied.person) && <button onClick={() => { setPartFilter(''); setDateFilter(''); setPersonFilter(''); setApplied({ part: '', person: '', date: '' }); setPage(1) }}>重置</button>}</div>
        <div className="pd-quick-filters">{views.map(([value, label]) => <button key={value} aria-pressed={view === value} className={view === value ? 'active' : ''} onClick={() => { setView(value); setPage(1); setSelected(new Set()) }}>{label}（{rows.filter(row => matches(row, value)).length}）</button>)}</div>
        <div className="pd-selection"><strong>已选 {selected.size} 张 · 仅本页</strong><label><input ref={selectAll} type="checkbox" aria-label="选择本页模拟影像" checked={allSelected} disabled={!visible.length} onChange={e => setSelected(e.target.checked ? new Set(visible.map(row => row.id)) : new Set())}/>选择本页</label><button className="pd-primary" disabled={!selected.size} onClick={recognize}>批量识别</button><button disabled={!selected.size} onClick={() => setSelected(new Set())}>取消选择</button>{!open && <button onClick={() => setOpen(true)}>展开核对区</button>}</div>
        {!filtered.length ? <div className="pd-empty"><WorkbenchIcon name="photo"/><h3>暂无匹配的模拟资料</h3><p>调整筛选条件，或选择“全部”查看示例。</p></div> : grid ? <div className="pd-grid">{visible.map(row => <article key={row.id} className={active.id === row.id ? 'selected' : ''}><button onClick={() => activate(row.id)}><Photo asset={row.asset}/><strong>{row.filename}</strong><small>10月6日 {row.time} · 手机</small></button><div><input type="checkbox" aria-label={`选择模拟影像 ${row.filename}`} checked={selected.has(row.id)} onChange={() => toggle(row.id)}/><Badge text={row.recognition}/><Badge text={row.review}/></div></article>)}</div> : <div className="pd-table-scroll"><table className="pd-list"><colgroup><col style={{width:'5%'}}/><col style={{width:'34%'}}/><col style={{width:'12%'}}/><col style={{width:'12%'}}/><col style={{width:'12%'}}/><col style={{width:'14%'}}/><col style={{width:'11%'}}/></colgroup><thead><tr><th><span className="pd-sr-only">选择</span></th>{['影像', '拍摄时间', '工程归属', 'AI识别', '人工核对', '日报引用'].map(label => <th key={label}>{label}</th>)}</tr></thead><tbody>{visible.map(row => <tr key={row.id} className={active.id === row.id ? 'is-active' : selected.has(row.id) ? 'is-selected' : ''}>{rowCells(row)}</tr>)}</tbody></table></div>}
        <footer className="pd-list-footer"><span>无观察记录的影像，也可直接 <button className="pd-link" onClick={() => setDialog('handoff')}>人工记录</button>。</span><div><button aria-label="上一页模拟影像" disabled={page <= 1} onClick={() => { setPage(page - 1); setSelected(new Set()) }}>‹</button>{Array.from({ length: count }, (_, i) => <button key={i} aria-label={`模拟影像第${i + 1}页`} aria-current={page === i + 1 ? 'page' : undefined} className={page === i + 1 ? 'active' : ''} onClick={() => { setPage(i + 1); setSelected(new Set()) }}>{i + 1}</button>)}<button aria-label="下一页模拟影像" disabled={page >= count} onClick={() => { setPage(page + 1); setSelected(new Set()) }}>›</button><select aria-label="模拟影像每页数量" value={size} onChange={e => { setSize(Number(e.target.value)); setPage(1); setSelected(new Set()) }}><option value={10}>10 条/页</option><option value={3}>3 条/页</option><option value={20}>20 条/页</option></select></div></footer>
      </section>
      {open && <><div role="separator" tabIndex={0} aria-label="调整资料与核对区宽度" aria-orientation="vertical" aria-valuemin={39} aria-valuemax={62} aria-valuenow={ratio} className="pd-divider" onPointerDown={e => { busyDragging.current = true; e.currentTarget.setPointerCapture(e.pointerId); e.preventDefault() }} onKeyDown={e => { if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); setRatio(Math.max(39, Math.min(62, ratio + (e.key === 'ArrowLeft' ? -2 : 2)))) } }}><span/></div>
      <section ref={inspector} className="pd-inspector" aria-label="模拟影像核对">
        <div className="pd-panel-heading"><h2>影像核对</h2><button disabled={activeIndex === 0} onClick={() => activate(rows[activeIndex - 1].id)}>← 上一张</button><button disabled={activeIndex === rows.length - 1} onClick={() => activate(rows[activeIndex + 1].id)}>下一张 →</button><button className="pd-collapse" onClick={() => setOpen(false)}>‹ 收起核对区</button></div>
        <div className="pd-inspector-body"><h3 className="pd-filename">{active.filename}</h3><Photo asset={active.asset} className="pd-main-photo">{active.asset === 0 && active.recognition === '已识别' && <>{(['A', 'B'] as const).map(letter => <button key={letter} aria-label={`查看区域${letter}`} className={`pd-region region-${letter} ${region === letter ? 'highlight' : ''}`} onClick={() => setRegion(region === letter ? null : letter)}><span>{letter} {letter === 'A' ? '挖掘机' : '运输车辆'}</span></button>)}</>}</Photo>
          <div className="pd-photo-caption"><span>拍摄 10月6日 {active.time} · 手机 · 示例影像</span><button className="pd-link" onClick={() => setDialog('photo')}><WorkbenchIcon name="photo"/>查看原图</button></div>
          <label className="pd-attribution">施工分项<select aria-label="模拟影像施工分项" value={draft.part} onChange={e => updateDraft({ part: e.target.value })}><option value="">请选择施工分项</option>{demoParts.map(part => <option key={part}>{part}</option>)}</select></label>
          <div className="pd-observation-title"><h3>结构化观察</h3><Badge text={active.recognition === '已识别' ? '待人工核对' : '无观察记录'}/><span>已决定 <b>{decided}/4 项</b><small>仅表示字段核对进度</small></span><small>候选工序：{observations[0].replace('疑似','')}（AI推断）</small></div>
          {active.recognition === '已识别' ? <table className="pd-observations"><colgroup><col style={{width:'16%'}}/><col style={{width:'48%'}}/><col style={{width:'36%'}}/></colgroup><thead><tr><th>字段</th><th>AI观察与依据</th><th>人工决定</th></tr></thead><tbody>{demoFields.map((field, index) => <tr key={field}><th scope="row">{field}</th><td>{observations[index]}{index === 0 && <details><summary>展开依据</summary><p>示意影像中的施工区域与可见对象可作为工序线索；实际工序仍需结合现场记录核对。</p></details>}{index === 1 && active.asset === 0 && <div className="pd-evidence-links">{(['A','B'] as const).map(letter => <button aria-pressed={region === letter} className={region === letter ? 'active' : ''} key={letter} onClick={() => setRegion(letter)}>查看区域{letter}</button>)}</div>}</td><td><div className="pd-decision"><select aria-label={`模拟${field}人工决定`} value={draft.decisions[index]} onChange={e => { const next = [...draft.decisions]; next[index] = e.target.value as DemoDecision; updateDraft({ decisions: next }) }}>{demoOptions.map(option => <option key={option}>{option}</option>)}</select>{draft.decisions[index] !== '待核对' && <Badge text="草稿"/>}</div></td></tr>)}</tbody></table> : <div className="pd-no-observation"><h4>{active.recognition === '识别失败' ? '模拟识别失败' : '尚无观察记录'}</h4><p>{active.recognition === '识别失败' ? '示例回执：图片信息不足；此原因仅为模拟。' : '可选用AI辅助，也可直接人工记录施工事实。'}</p><button onClick={() => { setRows(previous => previous.map(row => row.id === active.id ? { ...row, recognition: '已识别', review: '待核对' } : row)); showSnackbar('已显示模拟观察，未调用真实模型', 'info') }}>显示模拟观察</button><button onClick={() => setDialog('handoff')}>直接人工记录</button></div>}
          <div className="pd-review-note"><span><WorkbenchIcon name="warning"/>可见机械不等于实际投入；可见人员不等于当天出勤。</span><small>{draft.savedAt && !dirty.has(active.id) ? '草稿已存本机；尚未提交确认' : '核对草稿未保存；尚未提交确认'}</small></div>
          <div className="pd-disclosures"><details><summary>识别记录与核对历史</summary><p>模拟识别来源 · 固定示例观察 · 未执行真实模型。</p><p>{draft.savedAt ? `本机模拟草稿保存：${draft.savedAt}。非人工确认或审批记录。` : '尚无本机保存记录。'}</p></details><details><summary>日报引用 · {active.log ? '示例日报' : '暂无引用'}</summary><p>{active.log ? '模拟日报 · 2026-10-06；不对应真实业务记录。' : '尚未建立日报引用；模拟交接只展示预览。'}</p>{active.log && <button className="pd-link" onClick={() => setDialog('log')}>查看模拟日报</button>}</details></div>
          <div className="pd-inspector-actions"><button className="pd-primary" onClick={save}><WorkbenchIcon name="note"/>保存本机模拟草稿</button><button onClick={() => setDialog('handoff')}><WorkbenchIcon name="report"/>{draft.part ? '预览交接日报' : '补充分项后交接日报'}</button></div>
          <div className="pd-handoff-note"><span>交接时仅带入影像；已确认字段需在日报中核对使用。</span><span><WorkbenchIcon name="info"/>待核对字段不会自动成为确认事实。</span></div>
        </div>
      </section></>}
    </div>
    <CaptureDemoPage hidden={tab !== 'upload'} projectKey={storageKey} onDirty={setCaptureDirty} onReceived={received => setRows(previous => [...previous, ...received.filter(row => !previous.some(item => item.id === row.id))])} onImages={() => setTab('images')} onObserve={() => setTab('ai')}/>
    <ObservationDemoPage hidden={tab !== 'ai'} projectKey={storageKey} onDirty={setObserveDirty}/>
    <footer className="pd-page-footer"><span>所有照片为AI生成示意素材，模拟资料与草稿不进入业务库。</span><span>模拟展示 · 非真实试点或审批记录</span></footer>
    <Dialog open={!!dialog} onClose={() => setDialog(null)} fullWidth maxWidth={dialog === 'photo' ? 'md' : 'sm'}><DialogTitle>{dialog === 'photo' ? '示意原图' : dialog === 'upload' ? '模拟采集上传' : dialog === 'mobile' ? '手机采集 · 模拟说明' : dialog === 'log' ? '模拟日报引用' : '模拟日报交接预览'}</DialogTitle><DialogContent>{dialog === 'photo' ? <><Photo asset={active.asset} className="pd-dialog-photo"/><p>AI生成展示素材，不是真实现场原件。</p></> : dialog === 'upload' || dialog === 'mobile' ? <><p>当前为模拟展示。添加一条示例资料可体验采集后的整理流程，不上传文件、不写业务库。</p><p>真实手机端位于 /mobile/，上传成功后与网页端共用项目影像库；离线待传文件仍保留在手机。</p></> : dialog === 'log' ? <><p>示例日报 · 2026-10-06 · {active.part || '分项待核对'}</p><p>当前仅为模拟引用展示，不对应真实日报或审批。</p></> : <><p>影像：{active.filename}</p><p>分项：{draft.part || '尚未指定，请先返回补充分项'}</p><p>已决定 {decided}/4 项；决定仍为模拟草稿，不能当作确认事实。</p><p>真实流程在日报中核对日期、任务、工程量与实际投入。本预览不会创建日报或发布实绩。</p>{dirty.has(active.id) && <p>当前有未保存的本机模拟草稿。</p>}</>}</DialogContent><DialogActions><Button onClick={() => setDialog(null)}>关闭</Button>{(dialog === 'upload' || dialog === 'mobile') && <Button variant="contained" onClick={addDemo}>添加模拟采集记录</Button>}{dialog === 'handoff' && <Button variant="contained" disabled={!draft.part} onClick={() => { setDialog(null); showSnackbar('模拟交接预览已完成，未创建日报、确认事实或审批记录', 'success') }}>完成模拟交接预览</Button>}</DialogActions></Dialog>
  </div>
}
