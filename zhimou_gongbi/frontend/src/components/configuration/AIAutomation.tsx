import { useEffect, useState } from 'react'
import Drawer from '@mui/material/Drawer'
import { WorkbenchIcon } from '../home/WorkbenchIcon'
import { useProject } from '../../store/ProjectContext'
import { useUIContext } from '../../store/UIContext'
import { AutomationIcon, AutomationStatusIcon } from './AutomationIcon'
import { automationTasks, initialConfigs, configErrors, simulateTask, canEnable, validConfigs, samples } from './automationDemo'
import type { TaskId, TaskConfig, TrialRecord, Sample } from './automationDemo'
import './AIAutomation.css'
import ApprovedAutomation from './ApprovedAutomation'

export type AutomationSummary = { ready: number; waiting: number; failed: number }
export type AutomationActions = { save: () => void; validate: () => void; changes: () => void; services: () => void; filter: (value: string) => void }
type Mode = 'enabled' | 'paused' | 'draft'
type Modes = Record<TaskId, Mode>
const initialModes: Modes = { capture: 'enabled', matching: 'enabled', daily: 'draft', period: 'enabled', analysis: 'enabled', evidence: 'paused' }
const statusLabels = { success: '示例检查通过', waiting: '等待人工', failed: '示例检查失败', stale: '过期结果已隔离' }
const stageNames = ['资料到达', '合并本批', '提取与关联', '来源检查', '更新草稿']
const stageDescriptions = ['按配置事件触发；同一来源重复到达不重复执行。', '按批次合并时间整理，保留资料ID及版本。', 'AI形成结构化建议与候选关联，不能推断未知数量。', '规则核查来源、单位、版本和人工修改，冲突交人工处理。', '仅更新被允许的待核对草稿，保留原文；审批发布沿用原流程。']

export default function AIAutomation({ actionsRef, onSummary, onCategory }: {
  actionsRef: { current: AutomationActions | null }; onSummary: (value: AutomationSummary) => void; onCategory: (name: string) => void
}) {
  const { currentProject } = useProject()
  const [formal, setFormal] = useState(false)
  const [formalDirty, setFormalDirty] = useState(false)
  const closeFormal = () => { if (!formalDirty || window.confirm('正式策略编辑尚未保存，关闭后放弃这些输入？')) setFormal(false) }
  const { setUnsavedChanges } = useUIContext()
  const project = currentProject?.id || 'unselected'
  const [configs, setConfigs] = useState(initialConfigs)
  const [saved, setSaved] = useState(initialConfigs)
  const [modes, setModes] = useState<Modes>(initialModes)
  const [records, setRecords] = useState<TrialRecord[]>([])
  const [selected, setSelected] = useState<TaskId>('daily')
  const [filter, setFilter] = useState('全部')
  const [tab, setTab] = useState('执行配置')
  const [panel, setPanel] = useState('')
  const [notice, setNotice] = useState('')
  const [advanced, setAdvanced] = useState(false)
  const [checked, setChecked] = useState<Partial<Record<TaskId, string>>>({})
  const [impact, setImpact] = useState(false)
  const [sample, setSample] = useState<Sample>('正常资料')
  const [recordId, setRecordId] = useState('')
  const [connectionScenario, setConnectionScenario] = useState('连接成功')
  const [activeVersions, setActiveVersions] = useState<Partial<Record<TaskId, string>>>({})
  const task = automationTasks.find(t => t.id === selected)!
  const c = configs[selected]
  const fingerprint = JSON.stringify(c)
  const dirty = JSON.stringify(configs) !== JSON.stringify(saved)
  const errors = configErrors(c)
  const latest = records.find(r => r.taskId === selected)
  const allowed = !dirty && canEnable(c, saved[selected], checked[selected] || '', latest, impact)

  useEffect(() => {
    let restored = initialConfigs(); let restoredModes = initialModes; let restoredRecords: TrialRecord[] = []; let versions = {}
    try {
      const data = JSON.parse(localStorage.getItem('ai-automation-demo:' + project) || 'null')
      if (data?.schema === 1 && validConfigs(data.configs)) {
        restored = data.configs
        if (automationTasks.every(t => ['enabled', 'paused', 'draft'].includes(data.modes?.[t.id]))) restoredModes = data.modes
        if (Array.isArray(data.records)) restoredRecords = data.records.filter((r: TrialRecord) => r && typeof r.id === 'string' && automationTasks.some(t => t.id === r.taskId) && typeof r.time === 'string' && typeof r.sample === 'string' && typeof r.fingerprint === 'string' && ['success', 'waiting', 'failed', 'stale'].includes(r.status) && Array.isArray(r.messages) && r.messages.every(v => typeof v === 'string')).slice(0, 50)
        if (data.activeVersions && typeof data.activeVersions === 'object') versions = Object.fromEntries(automationTasks.filter(t => typeof data.activeVersions[t.id] === 'string').map(t => [t.id, data.activeVersions[t.id]]))
      }
    } catch { /* Invalid browser-only drafts fall back to explicitly labelled examples. */ }
    setConfigs(restored); setSaved(restored); setModes(restoredModes); setRecords(restoredRecords); setActiveVersions(versions)
    setChecked({}); setImpact(false); setNotice(''); setPanel(''); setSelected('daily'); setFilter('全部'); setTab('执行配置')
  }, [project])

  const persist = (nextConfigs = saved, nextModes = modes, nextRecords = records, versions = activeVersions) => {
    try { localStorage.setItem('ai-automation-demo:' + project, JSON.stringify({ schema: 1, configs: nextConfigs, modes: nextModes, records: nextRecords, activeVersions: versions })); return true }
    catch { setNotice('本机存储不可用，操作未保存。请保留当前页面。'); return false }
  }
  const save = () => {
    if (!persist(configs)) return false
    setSaved(configs); setNotice('全部任务草稿已保存本机；真实服务与配置未改变。'); return true
  }
  useEffect(() => {
    setUnsavedChanges(dirty || formalDirty, formalDirty ? async () => false : async () => save(), { message: formalDirty ? '正式AI策略编辑尚未保存，请先返回正式配置中保存，或放弃后离开；此处不代替服务端保存。' : '自动化任务配置尚未保存，离开将丢失本次修改。' })
    return () => setUnsavedChanges(false)
  }, [dirty, formalDirty, configs, modes, records, activeVersions, project, setUnsavedChanges])
  const edit = (patch: Partial<TaskConfig>) => {
    setConfigs(v => ({ ...v, [selected]: { ...v[selected], ...patch } }))
    setChecked(v => ({ ...v, [selected]: undefined })); setImpact(false)
  }
  const validate = () => { setChecked(v => ({ ...v, [selected]: errors.length ? undefined : fingerprint })); setImpact(false); setPanel('检查配置') }
  const selectTask = (id: TaskId) => { setSelected(id); setTab('执行配置'); setPanel(''); setNotice(''); setImpact(false); setSample('正常资料') }
  const waiting = (id: TaskId) => { const r = records.find(v => v.taskId === id); return !configs[id].mapping || r?.status === 'waiting' || (id === 'matching' && !r) }
  const failed = (id: TaskId) => configs[id].service !== 'ready' || records.find(v => v.taskId === id)?.status === 'failed'
  const ready = automationTasks.filter(t => !configErrors(configs[t.id]).length).length
  const waitingCount = automationTasks.filter(t => waiting(t.id)).length
  const failedCount = automationTasks.filter(t => failed(t.id)).length
  useEffect(() => { onSummary({ ready, waiting: waitingCount, failed: failedCount }) }, [ready, waitingCount, failedCount, onSummary])
  useEffect(() => {
    actionsRef.current = { save, validate, changes: () => setPanel('查看影响'), services: () => setPanel('模型与服务'), filter: setFilter }
    return () => { actionsRef.current = null }
  })
  const run = (scenario = sample) => {
    const result = simulateTask(c, scenario)
    const record: TrialRecord = { id: crypto.randomUUID(), taskId: selected, time: new Date().toISOString(), sample: scenario, status: result.status, fingerprint, messages: result.messages }
    const next = [record, ...records].slice(0, 50)
    if (!persist(saved, modes, next)) return
    setRecords(next); setImpact(false); setTab('试运行'); setPanel('')
    setNotice('本机示例检查完成：' + statusLabels[result.status] + '。未调用真实模型。')
  }
  const enable = () => {
    if (!allowed) return
    const next = { ...modes, [selected]: 'enabled' as const }; const versions = { ...activeVersions, [selected]: fingerprint }
    if (!persist(saved, next, records, versions)) return
    setModes(next); setActiveVersions(versions); setImpact(false); setNotice('任务已在本机模拟启用；没有启动后台Agent、派单或审批。'); setPanel('')
  }
  const pause = () => {
    const next = { ...modes, [selected]: 'paused' as const }
    if (!persist(saved, next)) return
    setModes(next); setPanel(''); setNotice('本机模拟任务已暂停。当前没有真实运行中的任务。')
  }
  const currentRecord = records.find(r => r.id === recordId)
  let recordConfig: TaskConfig | null = null
  try { if (currentRecord) { const candidate = JSON.parse(currentRecord.fingerprint); if (validConfigs({ ...initialConfigs(), daily: candidate })) recordConfig = candidate } } catch { /* Corrupt snapshots remain unavailable rather than inferred. */ }
  const activeFingerprint = activeVersions[selected] || JSON.stringify(initialConfigs()[selected])

  const displayTaskState = (id: TaskId) => modes[id] === 'paused' ? '已暂停' : failed(id) ? '服务或执行异常' : modes[id] === 'draft' ? '草稿待启用' : waiting(id) ? '等待人工' : '已启用'
  const visible = automationTasks.filter(t => filter === '全部' || filter === '可运行' && !configErrors(configs[t.id]).length || filter === '等待人工' && waiting(t.id) || filter === '运行异常' && failed(t.id) || filter === '待处理' && (waiting(t.id) || failed(t.id) || modes[t.id] === 'draft'))
  const relatedLabel = selected === 'matching' ? '工程结构' : selected === 'analysis' ? '分析规则' : '关联规则'
  const goRelated = () => onCategory(selected === 'matching' ? '项目与工程结构' : selected === 'analysis' ? '进度与预警规则' : '采集与报告规则')

  return <section className="aa-page">
    <div className="cc-actions"><button disabled={!currentProject} onClick={() => setFormal(true)}>正式AI策略与运行记录 →</button></div>
    <Drawer anchor="right" open={formal} onClose={closeFormal} PaperProps={{ sx: { width: 720, maxWidth: '100vw' } }}><button onClick={closeFormal}>关闭正式AI配置</button>{formal && currentProject && <ApprovedAutomation key={currentProject.id} projectId={currentProject.id} onDirty={setFormalDirty}/>}</Drawer>
    <div className="aa-scope"><b>AI与自动化 · 模拟预览</b><span><AutomationIcon name="folder"/>{currentProject?.name || '莱基疏港路 LOT2 · 示例'}</span><button onClick={() => setPanel('模板继承')}><AutomationIcon name="link"/>继承企业模板</button><span><AutomationIcon name="report"/>草稿 V3 / {activeVersions[selected] ? '本机已启用 V3' : '示例版本 V2'}</span></div>
    {notice && <div className="cc-notice" role="status">{notice}<button aria-label="关闭自动化提示" onClick={() => setNotice('')}>×</button></div>}
    <div className="aa-layout">
      <aside className="aa-list"><h2>自动化任务</h2><nav aria-label="任务筛选">{['全部', '待处理'].map(v => <button key={v} aria-pressed={filter === v} onClick={() => setFilter(v)}>{v}</button>)}</nav>{!['全部', '待处理'].includes(filter) && <div className="aa-filter">{filter}<button aria-label="清除任务筛选" onClick={() => setFilter('全部')}>×</button></div>}
        {visible.map(t => { const recent = records.find(r => r.taskId === t.id); return <button className="aa-task" aria-label={t.name} aria-pressed={selected === t.id} key={t.id} onClick={() => selectTask(t.id)}><span className="aa-icon"><AutomationIcon name={t.icon}/></span><span className="aa-task-text"><b>{t.name}</b><small>{recent ? statusLabels[recent.status] : t.id === 'capture' ? '最近成功 · 预置示例' : t.id === 'period' ? '等待周期 · 示例' : t.id === 'matching' ? '候选关联待处理' : t.id === 'analysis' ? '连接异常 · 请检查' : t.id === 'evidence' ? '手动暂停 · 示例' : '尚未执行'}</small><em className={modes[t.id] === 'paused' ? 'aa-muted' : failed(t.id) ? 'aa-red' : modes[t.id] === 'draft' || waiting(t.id) ? 'aa-amber' : 'aa-green'}>{displayTaskState(t.id)}</em></span></button> })}
        {!visible.length && <p className="aa-empty">没有符合条件的任务。</p>}<p className="aa-note"><WorkbenchIcon name="info"/>连接、启用、执行分别记录。</p>
      </aside>
      <section className="aa-detail"><header className="aa-title"><div><h2>{task.name}<em className={modes[selected] === 'enabled' ? 'aa-green' : 'aa-amber'}>{modes[selected] === 'draft' ? '草稿待启用' : modes[selected] === 'paused' ? '已暂停 · 模拟' : fingerprint !== activeFingerprint ? '已启用 · 有新草稿' : '已启用 · 模拟'}</em></h2><p>{task.description}</p></div><button onClick={goRelated}>查看{relatedLabel}<AutomationIcon name="external"/></button></header>
        <div className="aa-conditions"><b>运行条件</b>{[
          { name: '模型服务', icon: 'database' as const, ok: c.service === 'ready', text: c.service === 'ready' ? '已连接 · 示例' : c.service === 'error' ? '服务异常' : '待接入', panel: '模型与服务' },
          { name: '报告规则', icon: 'report' as const, ok: !!c.rule, text: c.rule || '待指定', panel: '引用规则' },
          { name: '工程映射', icon: 'pin' as const, ok: c.mapping, text: c.mapping ? '已确认 · 示例' : '1项待确认', panel: '工程映射' },
          { name: '人工接管', icon: 'person' as const, ok: !!c.reviewer, text: c.reviewer ? '已指定 · 示例' : '待指定', panel: '人工接管' },
        ].map(v => <button key={v.name} onClick={() => setPanel(v.panel)}><span className={'aa-icon ' + (!v.ok ? 'aa-icon-amber' : '')}><AutomationIcon name={v.icon}/></span><span><strong>{v.name}</strong><small className={v.ok ? 'aa-text-green' : 'aa-text-amber'}><WorkbenchIcon name={v.ok ? 'check' : 'info'}/>{v.text}</small></span></button>)}</div>
        <div className="aa-flow"><b>处理流程</b><div>{stageNames.map((v, i) => <span key={v}><button aria-label={'查看流程：' + v} onClick={() => setPanel('流程：' + i)}><span className="aa-icon"><AutomationIcon name={(['report', 'settings', 'brain', 'search', 'report-check'] as const)[i]}/></span><strong>{v}</strong><small>{['事件触发', '规则执行', 'AI整理', '冲突交人工', '待核对'][i]}</small></button>{i < 4 && <AutomationIcon name="arrow"/>}</span>)}</div></div>
        <nav className="aa-tabs" aria-label="自动化详情页签">{['执行配置', '试运行', '运行记录'].map(v => <button key={v} aria-pressed={tab === v} onClick={() => setTab(v)}>{v}</button>)}</nav>
        {tab === '执行配置' ? <div className="aa-config"><h3>触发与适用范围</h3><div className="aa-fields"><label>触发方式<select aria-label="触发方式" value={c.trigger} onChange={e => edit({ trigger: e.target.value })}>{['新资料到达', '周期截止', '批准实绩更新', '报告版本更新', '人工触发'].map(v => <option key={v}>{v}</option>)}</select></label><label>批次合并<select aria-label="批次合并" value={c.batch} onChange={e => edit({ batch: e.target.value })}>{['0', '1', '2', '5', '10'].map(v => <option key={v} value={v}>{v === '0' ? '立即处理' : v + '分钟'}</option>)}</select></label><label>适用范围<select aria-label="适用范围" value={c.scope} onChange={e => edit({ scope: e.target.value })}>{['当前项目 · 全部分项', '当前项目 · 路基分项', '当前项目 · 桥涵分项', '当前项目 · 排水分项'].map(v => <option key={v}>{v}</option>)}</select></label><label>引用规则<select aria-label="引用规则" value={c.rule} onChange={e => edit({ rule: e.target.value })}><option value={task.rule}>{task.rule}</option><option value={task.rule.replace('V3', 'V2')}>{task.rule.replace('V3', 'V2')}</option><option value="">待指定</option></select></label>{(selected === 'period' || selected === 'analysis') && <label>子任务<select aria-label="子任务" value={c.variant} onChange={e => edit({ variant: e.target.value })}>{(selected === 'period' ? ['施工周报', '施工月报'] : ['进度分析', '安质分析']).map(v => <option key={v}>{v}</option>)}</select></label>}</div>
          <h3>执行能力与操作范围</h3><div className="aa-fields"><label>整理服务<select aria-label="整理服务" value={c.model} onChange={e => edit({ model: e.target.value, service: 'missing' })}>{['项目默认文本服务 · 示例', '影像与语音服务 · 示例', '备用文本服务 · 示例'].map(v => <option key={v}>{v}</option>)}</select></label><label>输出位置<input readOnly value={task.output}/></label></div>
          <div className="aa-permissions">{([['suggest', '生成整理建议'], ['updateDraft', '更新待核对草稿'], ['createTodo', '创建补充待办']] as const).map(([key, label]) => <label key={key}><input type="checkbox" checked={c[key]} onChange={e => edit({ [key]: e.target.checked })}/>{label}</label>)}<small><WorkbenchIcon name="info"/>审批发布沿用原流程。</small></div>
          <p className="aa-info"><WorkbenchIcon name="info"/>人工修改展示差异；未知数量不补零；过期结果不覆盖新版本。</p>
          <button className="aa-advanced-toggle" aria-expanded={advanced} onClick={() => setAdvanced(!advanced)}><AutomationIcon name="settings"/><b>高级运行设置</b><span>超时{c.timeout}秒 · 最多重试{c.retries}次 · {c.budget ? '日预算' + c.budget + '元' : '预算待配置'}</span><AutomationIcon name="chevron"/></button>
          {advanced && <div className="aa-fields aa-advanced"><label>执行超时（秒）<input type="number" min="10" max="600" aria-label="执行超时（秒）" value={c.timeout} onChange={e => edit({ timeout: e.target.value })}/></label><label>最多重试（次）<input type="number" min="0" max="5" aria-label="最多重试（次）" value={c.retries} onChange={e => edit({ retries: e.target.value })}/></label><label>每日预算（元）<input type="number" min="0.01" step="0.01" placeholder="待配置" aria-label="每日预算（元）" value={c.budget} onChange={e => edit({ budget: e.target.value })}/></label><label>暂停策略<select aria-label="暂停策略" value={c.pausePolicy} onChange={e => edit({ pausePolicy: e.target.value })}><option>停止新任务，当前任务保留结果待核对</option><option>停止新任务，当前任务请求取消</option></select></label><small>以上为待接入执行服务的配置；当前不计费、不执行后台重试。</small></div>}
          <button className="aa-info aa-downstream" onClick={() => setPanel('下游衔接')}><WorkbenchIcon name="info"/>下游衔接：{task.downstream}</button>
        </div> : tab === '试运行' ? <div className="aa-trial"><header><h3>示例资料试运行</h3><span>本机规则检查 · 不调用模型</span></header><div className="aa-trial-controls"><label>示例场景<select aria-label="示例场景" value={sample} onChange={e => setSample(e.target.value as Sample)}>{samples.map(v => <option key={v}>{v}</option>)}</select></label><button className="cc-primary" onClick={() => run()}>运行示例</button></div><p>固定输入：现场照片01、口述记录02、测量记录03。输入版本：示例V1。</p>{latest ? <><div className={'aa-trial-status ' + (latest.status === 'success' ? 'aa-green' : 'aa-amber')}><WorkbenchIcon name={latest.status === 'success' ? 'check' : 'info'}/>{statusLabels[latest.status]}{latest.fingerprint !== fingerprint && ' · 配置已变更，结果仅供历史查看'}</div><ul>{latest.messages.map(v => <li key={v}>{v}</li>)}</ul><div className="aa-diff"><div><h4>原内容 · 人工保留</h4><p>{selected === 'daily' ? '继续K15施工，核查排水条件。' : task.output + '保留当前版本。'}</p><small>示例日报 V2 · 人工修改</small></div><div><h4>拟更新内容 · 待核对</h4><p>{latest.status === 'success' && latest.fingerprint === fingerprint && c.updateDraft ? '拟整理' + task.name + '对应内容与来源；事实和数量继续人工核对。' : '存在待处理条件，原草稿保持不变。'}</p><small>来源：示例照片01 / 记录02</small></div></div><p className="aa-info"><WorkbenchIcon name="info"/>接管角色：{c.reviewer || '待指定'}；试运行不会创建真实待办。</p></> : <div className="aa-empty"><AutomationIcon name="report"/><p>尚未试运行。选择示例场景，检查预期更新和人工接管。</p></div>}</div> : <div className="aa-records"><h3>当前任务运行记录</h3><p>仅记录本机示例检查，最近50条；不代表模型执行记录。</p>{records.filter(r => r.taskId === selected).length ? <div className="aa-table"><table><thead><tr><th>时间 / 输入</th><th>结果</th><th>操作</th></tr></thead><tbody>{records.filter(r => r.taskId === selected).map(r => <tr key={r.id}><td>{new Date(r.time).toLocaleString('zh-CN')}<small>{r.sample} · 示例V1</small></td><td>{statusLabels[r.status]}{r.fingerprint !== fingerprint && <small>配置版本已变化</small>}</td><td><button onClick={() => { setRecordId(r.id); setPanel('运行详情') }}>查看详情<AutomationIcon name="external"/></button></td></tr>)}</tbody></table></div> : <div className="aa-empty">尚无本机记录。预置状态不伪造实际执行日志。</div>}</div>}
      </section>
    </div>
    <section className="aa-bottom"><span className={'aa-icon ' + (errors.length ? 'aa-icon-amber' : '')}><AutomationStatusIcon kind={errors.length ? 'failed' : 'ready'}/></span><div><h3>{errors.length ? '启用前待处理：' + errors[0] : dirty ? '草稿尚未保存' : checked[selected] !== fingerprint ? '配置待检查' : latest?.status !== 'success' || latest.fingerprint !== fingerprint ? '配置已检查，待试运行通过' : impact ? '已确认影响，可模拟启用' : '试运行通过，待确认影响'}</h3><p>配置修改后需重新检查与试运行。</p></div><div className="cc-actions">{modes[selected] === 'enabled' && <button onClick={() => setPanel('暂停任务')}>暂停任务</button>}<button onClick={validate}>检查配置</button><button className="cc-primary" onClick={() => { setTab('试运行'); setPanel('') }}>试运行</button><button onClick={() => setPanel('查看影响')}>查看影响</button><button disabled={!allowed} onClick={enable}>启用任务</button></div></section>
    <p className="aa-footnote">模拟界面 · 不代表模型已执行或真实配置已发布。</p>
    <Drawer anchor="right" open={!!panel} onClose={() => setPanel('')}><section className="cc-drawer aa-drawer" role="dialog" aria-label={panel}><header><h2>{panel.startsWith('流程：') ? stageNames[Number(panel.split('：')[1])] : panel}</h2><button autoFocus aria-label="关闭自动化详情" onClick={() => setPanel('')}>×</button></header>{notice && <p role="status">{notice}</p>}
      {panel === '模型与服务' ? <><h3>{task.name}</h3><p>当前服务：{c.model}</p><p>连接：{c.service === 'ready' ? '可用 · 预置示例' : c.service === 'error' ? '异常 · 示例' : '待检查'}。这里不收集密钥。</p><label>模拟连接结果<select aria-label="模拟连接结果" value={connectionScenario} onChange={e => setConnectionScenario(e.target.value)}><option>连接成功</option><option>连接失败</option></select></label><button onClick={() => { edit({ service: connectionScenario === '连接成功' ? 'ready' : 'error' }); setNotice('模拟连接检查完成：' + connectionScenario + '；未请求真实服务。') }}>检查示例连接</button><p>真实模型连接、凭据管理和健康检查由后续服务接入实现。</p></> : panel === '工程映射' ? <><h3>K15路基填筑 · 示例候选</h3><p>任务：K15-FILL；数量口径：填筑体积 m³；来源：示例工程结构。</p><label><input type="checkbox" checked={c.mapping} onChange={e => edit({ mapping: e.target.checked })}/>已核对示例任务与数量口径</label><p>此确认只影响自动化模拟配置，不修改真实任务映射。</p><button onClick={() => onCategory('项目与工程结构')}>查看项目与工程结构</button></> : panel === '人工接管' ? <><label>接管角色<select aria-label="接管角色" value={c.reviewer} onChange={e => edit({ reviewer: e.target.value })}><option value="">待指定</option><option>项目核对员 · 示例</option><option>工程管理员 · 示例</option></select></label><p>未配置时阻止启用；示例角色不会收到真实派单。</p></> : panel === '引用规则' ? <><p>当前引用：{c.rule || '待指定'}。规则版本为固定示例，正式接入需核对已发布版本。</p><button onClick={goRelated}>进入{relatedLabel}</button></> : panel === '检查配置' ? <><h3>{errors.length ? `${errors.length}项待完善` : '配置检查通过 · 本机'}</h3>{errors.length ? errors.map(v => <p className="aa-text-amber" key={v}>{v}</p>) : <p>当前配置的连接、映射、角色与数值范围均满足示例检查条件。</p>}<button onClick={() => setPanel('模型与服务')}>检查服务</button><button onClick={() => setPanel('工程映射')}>核对工程映射</button><button onClick={() => setPanel('人工接管')}>指定接管角色</button><button onClick={() => { setPanel(''); setTab('试运行') }}>查看试运行</button></> : panel === '查看影响' ? <><h3>{task.name}</h3><p>适用：{c.scope}。允许操作：{[c.suggest && '整理建议', c.updateDraft && '更新待核对草稿', c.createTodo && '创建待办'].filter(Boolean).join('、') || '无'}。</p><p>当前草稿{dirty ? '未保存' : '已保留'}；配置{checked[selected] === fingerprint ? '已检查' : '待检查'}；试运行{latest?.fingerprint === fingerprint && latest.status === 'success' ? '通过' : '待通过'}。</p><p>已有人工修改、冻结报告、批准实绩及业主计量认证保留原版本。</p><label><input type="checkbox" checked={impact} onChange={e => setImpact(e.target.checked)}/>已确认适用范围与历史版本保护</label><button disabled={!allowed} onClick={enable}>确认模拟启用</button></> : panel === '暂停任务' ? <><p>暂停策略：{c.pausePolicy}。</p><p>当前为本机模拟，无真实正在执行的任务；恢复启用仍需检查配置与试运行。</p><button onClick={pause}>确认模拟暂停</button></> : panel === '模板继承' ? <><p>企业模板提供默认流程与运行边界。项目草稿可覆盖；连接、人员和工程映射仍需重新核查。</p><button onClick={() => { const template = initialConfigs()[selected]; edit({ ...template, service: 'missing', mapping: false, reviewer: '' }); setPanel(''); setNotice('已恢复当前任务模板到草稿，连接、工程映射与接管人员需重新核查。') }}>恢复当前任务模板到草稿</button></> : panel === '运行详情' && currentRecord ? <><p>任务：{task.name}；时间：{new Date(currentRecord.time).toLocaleString('zh-CN')}。</p><p>示例场景：{currentRecord.sample}；结果：{statusLabels[currentRecord.status]}。</p>{currentRecord.messages.map(v => <p key={v}>{v}</p>)}<p>输入：固定资料V1；配置快照已保留；未调用模型，因此无真实耗时或调用费用。</p>{recordConfig&&<dl className="aa-snapshot"><dt>服务快照</dt><dd>{recordConfig.model}</dd><dt>引用规则</dt><dd>{recordConfig.rule}</dd><dt>适用范围</dt><dd>{recordConfig.scope}</dd><dt>触发方式</dt><dd>{recordConfig.trigger}</dd><dt>允许更新草稿</dt><dd>{recordConfig.updateDraft?'是，仍需核对':'否'}</dd></dl>}{currentRecord.fingerprint !== fingerprint && <p className="aa-text-amber">配置已变更，此记录不能用于启用。请按当前配置重新试运行。</p>}<button onClick={() => { setPanel(''); setTab('试运行') }}>按当前配置重新试运行</button></> : panel === '下游衔接' ? <><p>{task.downstream}</p><p>数据达到对应确认或批准状态后才可触发下游；未确认数量不进入正式进度计算。</p></> : <p>{stageDescriptions[Number(panel.split('：')[1])] || '查看所选任务的处理条件与输出。'}</p>}
      <button onClick={save}>保存任务草稿</button><button onClick={() => setPanel('')}>返回任务配置</button>
    </section></Drawer>
  </section>
}
