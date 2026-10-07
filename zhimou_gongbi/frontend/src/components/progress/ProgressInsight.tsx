import { useEffect, useRef, useState } from 'react'
import Drawer from '@mui/material/Drawer'
import Tooltip from '@mui/material/Tooltip'
import { ProgressIcon } from './ProgressIcon'
import { useNavigate } from 'react-router-dom'
import { useProject } from '../../store/ProjectContext'
import { useUIContext } from '../../store/UIContext'
import { WorkbenchIcon } from '../home/WorkbenchIcon'
import { divisions, progressTasks, weightedProgress } from './progressDemo'
import { validateProgressDiagnosis } from '../../api/progressDiagnosis'
import type { ProgressDiagnosisProvider, ProgressDiagnosisResult } from '../../api/progressDiagnosis'
import './ProgressInsight.css'

type Review = { taskId: string; owner: string; deadline: string; content: string; at: string; state: '待处理' | '处理中' | '待复查'; evidence: string }
const cutoff = '2026-10-06T09:26:00+08:00'
const actualExplanation = '已批准并发布到实绩账本的累计完成量；待确认量不参与正式偏差计算。当前数据为模拟示例，不代表真实审批或业主计量认证。'
function ActualHeader({ onExplain }: { onExplain: () => void }) {
  return <span className="pi-actual-header">已批准实绩<Tooltip title={actualExplanation} arrow describeChild><button className="pi-help" aria-label="查看实绩口径说明" onClick={onExplain}><ProgressIcon name="info"/></button></Tooltip></span>
}
const percent = (n: number) => `${Math.round(n * 100)}%`
export default function ProgressInsight({ onReal, provider }: { onReal: () => void; provider?: ProgressDiagnosisProvider }) {
  const navigate = useNavigate()
  const { currentProject } = useProject()
  const { requestNavigation, setUnsavedChanges } = useUIContext()
  const projectId = currentProject?.id || 'unselected'
  const [division, setDivision] = useState('road')
  const [taskId, setTaskId] = useState('K15')
  const [tab, setTab] = useState('任务洞察')
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState('全部状态')
  const [panel, setPanel] = useState('')
  const [notice, setNotice] = useState('')
  const [proof, setProof] = useState('')
  const [owner, setOwner] = useState('')
  const [deadline, setDeadline] = useState('')
  const [content, setContent] = useState('核查运输与数量依据')
  const [reviews, setReviews] = useState<Review[]>([])
  const [savedForm, setSavedForm] = useState(JSON.stringify({ owner: '', deadline: '', content: '核查运输与数量依据' }))
  const [diagnosis, setDiagnosis] = useState<ProgressDiagnosisResult | null>(null)
  const [busy, setBusy] = useState(false)
  const abort = useRef<AbortController | null>(null)
  const activeContext = useRef('')
  const task = progressTasks.find(row => row.id === taskId) || progressTasks[0]
  const selectedDivision = divisions.find(row => row.id === division) || divisions[0]
  const overall = weightedProgress(divisions)!
  const rows = progressTasks.filter(row => row.division === division && `${row.id}${row.name}`.includes(search) && (filter !== '待确认资料' || row.pending !== null))
  const dirty = JSON.stringify({ owner, deadline, content }) !== savedForm
  const review = reviews.find(row => row.taskId === task.id)
  useEffect(() => {
    setUnsavedChanges(dirty || Boolean(proof), undefined, { message: '模拟核查事项尚未保存。离开前请保存或放弃修改。' })
    return () => setUnsavedChanges(false)
  }, [dirty, proof, setUnsavedChanges])
  useEffect(() => {
    abort.current?.abort(); activeContext.current = `${projectId}:${taskId}`; setDiagnosis(null); setBusy(false)
    return () => { abort.current?.abort() }
  }, [projectId, taskId])
  useEffect(() => {
    setProof(''); setOwner(''); setDeadline(''); setContent('核查运输与数量依据'); setSavedForm(JSON.stringify({ owner: '', deadline: '', content: '核查运输与数量依据' })); setPanel(''); setNotice('')
    try {
      const data: unknown = JSON.parse(localStorage.getItem(`progress-demo-reviews:${projectId}`) || '[]')
      setReviews(Array.isArray(data) ? data.filter((r): r is Review => Boolean(r && typeof r.taskId === 'string' && typeof r.owner === 'string' && typeof r.deadline === 'string' && typeof r.content === 'string' && typeof r.at === 'string' && ['待处理','处理中','待复查'].includes(r.state) && typeof r.evidence === 'string')) : [])
    } catch { setReviews([]) }
  }, [projectId])
  const select = (nextDivision: string, nextTask: string, nextPanel = '') => requestNavigation(() => {
    setDivision(nextDivision); setTaskId(nextTask); setProof(''); setOwner(''); setDeadline(''); setContent('核查运输与数量依据'); setSavedForm(JSON.stringify({ owner: '', deadline: '', content: '核查运输与数量依据' })); setPanel(nextPanel)
  })
  const persist = (next: Review[]) => {
    try { localStorage.setItem(`progress-demo-reviews:${projectId}`, JSON.stringify(next)); setReviews(next); return true }
    catch { setNotice('浏览器存储不可用，核查记录尚未保存。'); return false }
  }
  const create = () => {
    if (!owner.trim() || !deadline || !content.trim()) { setNotice('请补充责任人、期限与核查内容。'); return }
    if (review) { setNotice('该任务已有模拟核查事项，请更新处理与复查记录。'); return }
    if (persist([...reviews, { taskId, owner: owner.trim(), deadline, content: content.trim(), at: new Date().toISOString(), state: '待处理', evidence: '' }])) {
      setSavedForm(JSON.stringify({ owner, deadline, content })); setNotice('模拟核查事项已保存本机；未派发真实任务或确认偏差原因。')
    }
  }
  const diagnose = async () => {
    if (!provider) { setNotice('AI诊断接口已预留，尚未配置服务；当前为固定示例说明，未调用模型。'); return }
    abort.current?.abort(); const controller = new AbortController(); abort.current = controller
    const context = `${projectId}:${taskId}`
    const request = { projectId, baselineId: 'demo-p6-v2', cutoff, taskId, mode: 'demo' as const, unit: task.unit, plannedQuantity: task.planned, approvedQuantity: task.actual, sourceIds: [`demo:${taskId}:1`, `demo:${taskId}:2`] }
    setBusy(true); setDiagnosis(null)
    try { const result = validateProgressDiagnosis(await provider.diagnose(request, controller.signal), request); if (!controller.signal.aborted && activeContext.current === context) setDiagnosis(result) }
    catch (error) { if (!controller.signal.aborted && activeContext.current === context) setNotice(error instanceof Error ? error.message : '诊断失败，请重试。') }
    finally { if (!controller.signal.aborted && activeContext.current === context) setBusy(false) }
  }
  return <div className="pi-page">
    <header className="pi-heading"><div><h1>进度洞察 <small>模拟演示</small></h1><p>从总体偏差追溯到日报依据，让建议进入核查与复查。</p></div><div><button onClick={() => setPanel('接入计划')}><ProgressIcon name="upload"/>接入计划</button><button onClick={() => setPanel('分析记录')}><WorkbenchIcon name="clock"/>分析记录</button><button className="pi-primary" disabled={busy} onClick={diagnose}><ProgressIcon name="refresh"/>{busy ? '诊断中…' : '查看模拟分析'}</button><small>AI接口待接入 · 固定模拟数据</small></div></header>
    <div className="pi-context" role="note" aria-label="数据与保存范围"><span><b>当前为模拟工作区</b> · 图表使用固定示例，核查事项仅保存本机，不同步到正式业务。正式数据请进入业务工作区查看。</span><button onClick={() => requestNavigation(onReal)}>进入正式业务 →</button></div>
    {notice && <div className="pi-notice" role="status">{notice}<button aria-label="关闭进度提示" onClick={() => setNotice('')}>×</button></div>}
    <div className="pi-context"><b>基准：P6 V2</b><span>计划数据日期：2026.10.05</span><span>实绩截止：2026.10.06 09:26</span><span>已确认权重 · 示例</span><button onClick={() => setPanel('版本与检查')}>查看检查 <ProgressIcon name="arrow"/></button></div>
    <div className="pi-overview"><section><h3>项目总体进度 <small>工程量加权口径 · 示例</small></h3><div className="pi-total"><div><label>计划 <span className="pi-track"><i style={{ width: percent(overall.planned) }}/></span><b>{percent(overall.planned)}</b></label><label>实际 <span className="pi-track pi-actual"><i style={{ width: percent(overall.actual) }}/></span><b>{percent(overall.actual)}</b></label><div className="pi-axis"><span>0%</span><span>50%</span><span>100%</span></div></div><button className="pi-gap" onClick={() => setPanel('总体偏差')}><span>总体偏差</span><strong>{Math.round(overall.gap * 100)}</strong>个百分点</button></div></section><section><h3>路基阶段节点 · 10月15日</h3><span className="pi-amber">待核查</span><p>依据：关联2项任务 <button onClick={() => select('road', 'K15')}>查看任务 <ProgressIcon name="arrow"/></button></p><small>缺少预测依据，暂不推算延误天数。</small></section><section><h3>本次纳入：3个分项、统一确认权重</h3><p>正式计算仅含批准实绩。<br/>另有待确认资料，未纳入。</p><button onClick={() => setPanel('数据范围')}>查看数据范围 <ProgressIcon name="arrow"/></button></section></div>
    <section className="pi-divisions"><h3>分项偏差与总体贡献</h3><div>{divisions.map(row => <button key={row.id} aria-pressed={division === row.id} onClick={() => select(row.id, progressTasks.find(t => t.division === row.id)!.id)}><h4>{row.name}{division === row.id && <small>已选中</small>}</h4><p>权重 {percent(row.weight)}　计划 {percent(row.planned)}　实际 {percent(row.actual)}</p><b>偏差 {Math.round((row.actual-row.planned)*100)}个百分点　贡献 {Math.round(row.weight*(row.actual-row.planned)*100)}个百分点</b></button>)}</div><p>确认权重后计算贡献；缺口不补零、不重新归一化。</p></section>
    <div className="pi-auto"><span><WorkbenchIcon name="check"/>计划已读取</span><ProgressIcon name="arrow" className="pi-flow-arrow"/><span><WorkbenchIcon name="check"/>批准实绩已归集</span><ProgressIcon name="arrow" className="pi-flow-arrow"/><span><WorkbenchIcon name="check"/>同口径偏差已计算</span><ProgressIcon name="arrow" className="pi-flow-arrow"/><span className="pi-pending"><WorkbenchIcon name="info"/>待核查与复查</span></div>
    <div className="pi-columns"><div><div className="pi-breadcrumb">当前分析对象：<button onClick={() => setPanel('总体偏差')}>项目</button> › <b>{selectedDivision.name}</b> › <select aria-label="当前分析任务" value={taskId} onChange={e => select(division,e.target.value)}>{progressTasks.filter(row => row.division === division).map(row => <option key={row.id} value={row.id}>{row.name}</option>)}</select><small>任务与AI诊断同步</small></div>
      <section className="pi-panel"><nav className="pi-tabs">{['任务洞察','计划对照','关联与口径核查'].map(name => <button key={name} aria-selected={tab === name} onClick={() => setTab(name)}>{name}</button>)}</nav><div className="pi-filters"><select aria-label="进度分项" value={division} onChange={e => select(e.target.value,progressTasks.find(t => t.division === e.target.value)!.id)}>{divisions.map(row => <option value={row.id} key={row.id}>{row.name}分项</option>)}</select><select aria-label="任务状态" value={filter} onChange={e => setFilter(e.target.value)}><option>全部状态</option><option>待确认资料</option></select><input aria-label="搜索进度任务" value={search} onChange={e => setSearch(e.target.value)} placeholder="搜索任务…"/></div>
      {tab === '计划对照' ? <div className="pi-plan-view"><h3>工程量完成率对照 · 非工期甘特图</h3>{rows.map(row => <button key={row.id} onClick={() => select(division,row.id)}><b>{row.name}</b><span className="pi-track"><i style={{width:percent(row.planned/row.target)}}/></span><span className="pi-track pi-actual"><i style={{width:percent(row.actual/row.target)}}/></span><small>计划{percent(row.planned/row.target)} / 实际{percent(row.actual/row.target)}</small></button>)}<p>真实日历、依赖关系和甘特图继续使用P6入口。</p></div> : <div className="pi-scroll"><table><thead><tr><th>任务</th><th>目标量</th><th>截至日计划量</th><th><ActualHeader onExplain={() => setPanel('实绩口径说明')}/></th><th>待确认量</th><th>偏差</th><th>依据</th></tr></thead><tbody>{rows.map(row => <tr key={row.id} className={taskId === row.id ? 'pi-selected' : ''}><td><button onClick={() => select(division,row.id)}>{row.name}</button></td><td>{row.target} {row.unit}</td><td>{row.planned} {row.unit}</td><td>{row.actual} {row.unit}</td><td>{row.pending === null ? <span className="pi-amber">待核对</span> : `${row.pending} ${row.unit}`}</td><td className="pi-negative">{row.actual-row.planned} {row.unit}</td><td><button onClick={() => select(division,row.id,'日报依据')}>来源 <ProgressIcon name="arrow"/></button></td></tr>)}</tbody></table>{!rows.length && <p>没有匹配任务；筛选不改变当前诊断对象。</p>}</div>}
      <p className="pi-note">正式偏差仅计已发布实绩 · 待确认量单独展示。{tab === '关联与口径核查' && '候选关联需人工确认，不能根据影像补工程量。'}</p>
      <h3 className="pi-source-title">{task.id}日报依据与计划口径</h3><div className="pi-scroll"><table><thead><tr><th>日报来源</th><th>数量与依据</th><th>关联状态</th><th>纳入状态</th></tr></thead><tbody><tr><td><button onClick={() => setPanel('日报依据')}>10月5日日报</button></td><td>{task.actual*.6} {task.unit} · 测量记录01</td><td>人工确认</td><td><span className="pi-teal">已发布</span></td></tr><tr><td><button onClick={() => setPanel('日报依据')}>10月6日日报</button></td><td>{task.actual*.4} {task.unit} · 测量记录02</td><td>人工确认</td><td><span className="pi-teal">已发布</span></td></tr><tr><td><button onClick={() => setPanel('核对关联')}>10月6日现场记录</button></td><td>{task.pending === null ? '数量待核对' : `${task.pending} ${task.unit}`} · 依据待核对</td><td><span className="pi-amber">AI候选待确认</span></td><td><span className="pi-amber">未纳入</span></td></tr></tbody></table></div><div className="pi-source-footer"><p>目标：{task.unit==='m' ? '长度' : '填筑体积'} {task.unit}　阶段计划截至日 {task.planned} {task.unit} · 示例确认</p><div>{['查看原日报','核对关联','核对口径'].map(name => <button key={name} onClick={() => setPanel(name)}>{name}</button>)}</div></div></section></div>
      <aside><section className="pi-panel pi-ai"><h3>AI诊断 · {task.id}<small>固定示例 / 接口预留</small></h3><div><b><span className="pi-diagnosis-icon pi-fact-icon"><ProgressIcon name="document"/></span>已知事实</b><p>{diagnosis ? diagnosis.facts.map(f => f.text).join('；') : `批准实绩 ${task.actual} ${task.unit}，低于阶段计划 ${task.planned} ${task.unit}。`}<button onClick={() => setPanel('日报依据')}>查看依据 <ProgressIcon name="arrow"/></button></p></div><div><b className="pi-hypothesis"><span className="pi-diagnosis-icon pi-question-icon"><ProgressIcon name="question"/></span>待核实原因</b><p>{diagnosis ? diagnosis.hypotheses.join('；') : task.id === 'K15' ? '口述提及运输受限，尚未证实与偏差的关系。' : '该任务尚无原因依据，需先核查现场记录。'}<button onClick={() => setPanel('原因来源')}>查看原记录 <ProgressIcon name="arrow"/></button></p></div><div><b className="pi-action"><span className="pi-diagnosis-icon pi-bulb-icon"><ProgressIcon name="bulb"/></span>优先核查</b><p>{diagnosis ? diagnosis.actions.join('；') : '核查现场投入并补齐待确认量依据。'}<button onClick={() => setPanel('其他建议')}>其他建议 <ProgressIcon name="chevron"/></button></p></div><p className="pi-note">AI不自动认定原因或改写正式计划。</p><button disabled={busy} onClick={diagnose}>检查诊断接口状态</button></section>
      <section className="pi-panel pi-review"><h3>核查事项</h3><div className="pi-form"><label>责任人<input aria-label="核查责任人" value={owner} onChange={e => setOwner(e.target.value)} placeholder="待指定"/></label><label>期限<input aria-label="核查期限" type="date" value={deadline} onChange={e => setDeadline(e.target.value)}/></label><label>核查内容<input aria-label="核查内容" value={content} onChange={e => setContent(e.target.value)}/></label></div><div className="pi-review-actions"><button className="pi-primary" onClick={create}>{review ? '本机模拟事项已保存' : '保存本机模拟事项'}</button><button onClick={() => {setOwner('');setDeadline('');setContent('核查运输与数量依据');setSavedForm(JSON.stringify({owner:'',deadline:'',content:'核查运输与数量依据'}));setNotice('已取消本轮模拟填写。')}}>暂不创建</button></div><p className="pi-note">仅保存在当前浏览器，不派发责任人、不生成正式任务；清理浏览器数据后可能丢失。</p></section>
      <section className="pi-panel pi-followup"><h3>处理与复查</h3><p className="pi-note">同一计划截止 · 模拟对照，变化不证明措施效果。</p><table><thead><tr><th>对照时点</th><th><ActualHeader onExplain={() => setPanel('实绩口径说明')}/></th><th>同日计划偏差</th></tr></thead><tbody><tr><td>处理前 09:00</td><td>{task.actual-20} {task.unit}</td><td className="pi-negative">{task.actual-20-task.planned} {task.unit}</td></tr><tr><td>当前 09:26</td><td>{task.actual} {task.unit}</td><td className="pi-negative">{task.actual-task.planned} {task.unit}</td></tr></tbody></table><div className="pi-status" aria-label="核查处理流程">{['待处理','处理中','待复查','有依据关闭'].map((state,index) => <span className="pi-status-stage" key={state} aria-current={state === (review?.state || '待处理') ? 'step' : undefined}><span className="pi-stage-number"><ProgressIcon name={state === (review?.state || '待处理') ? 'info' : 'chevron'}/></span>{state}{index < 3 && <ProgressIcon name="arrow"/>}</span>)}</div>{review && <><p>{review.owner} · {review.deadline} · 本机模拟记录</p><button onClick={() => {if(review.state !== '待处理' && !review.evidence.trim()){setNotice('请先补充复查证据，再进入待复查。');return} persist(reviews.map(r => r.taskId === taskId ? {...r,state:r.state === '待处理' ? '处理中' : '待复查'} : r))}}>更新本机模拟状态</button></>}<button onClick={() => setPanel('复查证据')}>补充复查证据</button><p className="pi-note">未提交核查证据不能关闭；本演示不关闭真实预警。</p></section></aside>
    </div><div className="pi-context pi-bottom"><span>数据质量与分析范围：XER结构已检查 · 示例；XML/MPP/PDF识读待接入</span><button onClick={() => setPanel('版本与检查')}>查看导入检查 <ProgressIcon name="arrow"/></button><button onClick={() => requestNavigation(onReal)}>真实计划 →</button></div><p className="pi-disclaimer">全部为固定模拟数据，总体权重为示例；未执行真实模型、计划调整或业务审批。</p>
    {panel && <Drawer anchor="right" open onClose={() => setPanel('')}><section className="pi-drawer" role="dialog" aria-modal="true" aria-label={panel}><header><h3>{panel} · 模拟</h3><button autoFocus aria-label="关闭进度详情" onClick={() => setPanel('')}>×</button></header>{panel === '接入计划' ? <><p>P6 XER沿用原导入流程。Project XML、MPP和PDF适配待接入；PDF提取需人工核对。</p><button onClick={() => requestNavigation(() => navigate('/project-control/plan/p6'))}>进入真实P6导入</button></> : panel === '总体偏差' ? <><p>示例权重：路基50%、桥涵30%、排水20%。总体计划60%，实际45%，偏差−15个百分点。</p>{divisions.map(row => <button key={row.id} onClick={() => {select(row.id,progressTasks.find(t=>t.division===row.id)!.id);setPanel('')}}>定位{row.name}贡献 →</button>)}</> : panel === '复查证据' ? <><p>填写本机模拟复查依据。没有已创建事项时不能保存。</p><textarea aria-label="复查证据" value={proof} onChange={e => setProof(e.target.value)}/><button onClick={() => {if(!review || !proof.trim()){setNotice('需先创建事项并填写证据。');return}if(persist(reviews.map(r=>r.taskId===taskId?{...r,evidence:proof,state:'待复查'}:r))){setSavedForm(JSON.stringify({owner,deadline,content}));setProof('');setPanel('');setNotice('本机模拟复查依据已保存；未执行独立复查或关闭。')}}}>保存模拟复查依据</button></> : panel === '实绩口径说明' ? <><p>{actualExplanation}</p><p>偏差 = 已批准实绩累计量 − 同一截止日计划累计量。当前任务：{task.actual} − {task.planned} = {task.actual-task.planned} {task.unit}。</p><p>实绩表示已完成成果；实际完成率表示其占目标量的比例。两者沿用同一批准实绩来源。</p></> : panel === '分析记录' ? <p>固定基准V2，截止2026.10.06 09:26。权重与批准实绩用于演示计算，未执行真实后台分析或模型任务。</p> : panel === '版本与检查' ? <p>示例检查：同一任务口径、完整权重、单位与截止已明确。真实导入须检查日历、依赖、目标量和分阶段规则；缺失不补零。</p> : <><p>当前对象：{selectedDivision.name} → {task.name}。以下为固定示例，非真实工程证据。</p><p>{panel === '原因来源' ? '仅K15示例口述提到运输受限，尚未证实因果；其他任务无该原因依据。' : panel === '其他建议' ? '核查投入、补充依据、评估后续资源安排；正式计划变更需审核。' : `批准实绩${task.actual} ${task.unit}，阶段计划${task.planned} ${task.unit}。候选量未确认，不参与正式计算。`}</p><button onClick={() => requestNavigation(onReal)}>前往真实计划办理 →</button></>}<button onClick={() => setPanel('')}>返回进度洞察</button></section></Drawer>}
  </div>
}
