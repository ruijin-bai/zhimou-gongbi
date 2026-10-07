import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { WorkbenchIcon } from '../home/WorkbenchIcon'
import './ReportCenterDemo.css'
import WeeklyReportCenter from './WeeklyReportCenter'
import MonthlyReportCenter from './MonthlyReportCenter'
import { useUIContext } from '../../store/UIContext'
import type { ReportCenterKind } from '../../utils/reportCenterNavigation'

export default function ReportCenterDemo({ onReal: openReal }: { onReal: (kind: ReportCenterKind) => void }) {
  const navigate = useNavigate()
  const [entryParams] = useSearchParams()
  const { requestNavigation, setUnsavedChanges } = useUIContext()
  const [savedDraft] = useState(() => { try { const v = JSON.parse(localStorage.getItem('report-center-demo-draft') || '{}'); return { quantity: typeof v.quantity === 'string' ? v.quantity : '', personnel: typeof v.personnel === 'string' ? v.personnel : '', evidence: typeof v.evidence === 'string' ? v.evidence : '', decision: typeof v.decision === 'string' ? v.decision : '' } } catch { return { quantity:'', personnel:'', evidence:'', decision:'' } } })
  const [kind, setKind] = useState<ReportCenterKind>(entryParams.get('demo_kind')==='monthly'?'monthly':entryParams.get('demo_kind')==='weekly'?'weekly':'daily')
  const onReal = () => openReal(kind)
  const [selected, setSelected] = useState(0)
  const [inspector, setInspector] = useState(false)
  const [record, setRecord] = useState(false)
  const [tab, setTab] = useState(['正文','来源','版本与复核'].includes(entryParams.get('demo_report_tab')||'')?entryParams.get('demo_report_tab')!:'正文')
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('待我办理')
  const [notice, setNotice] = useState('')
  const [plan, setPlan] = useState(() => { try { return localStorage.getItem('report-center-demo-plan') || '继续K15填筑与排水沟整理。' } catch { return '继续K15填筑与排水沟整理。' } })
  const [editing, setEditing] = useState(false)
  const [quantity, setQuantity] = useState(savedDraft.quantity)
  const [personnel, setPersonnel] = useState(savedDraft.personnel)
  const [field, setField] = useState('')
  const [evidence, setEvidence] = useState(savedDraft.evidence)
  const [decision, setDecision] = useState(savedDraft.decision)
  const snapshot = JSON.stringify({ plan, quantity, personnel, evidence, decision })
  const [savedSnapshot, setSavedSnapshot] = useState(snapshot)
  const dirty = snapshot !== savedSnapshot
  const missing = [!quantity.trim() || !Number.isFinite(Number(quantity)) || Number(quantity) < 0 ? '有效工程量' : '', !evidence.trim() ? '数量依据' : '', !personnel.trim() || !Number.isInteger(Number(personnel)) || Number(personnel) < 0 ? '现场人数' : '', !plan.trim() ? '明日安排' : ''].filter(Boolean)
  const filtered = ['草稿','已退回','生成失败'].map((state,index) => ({state,index})).filter(({state,index}) => (status === '待我办理' || status === '全部状态' || status === state) && (!search || `10月${6-index}日施工日报K15`.includes(search)))
  const hasSelected = filtered.some(row => row.index === selected)
  useEffect(() => { setUnsavedChanges(dirty, undefined, { message: '模拟报告有未保存修改。离开前请保存，或放弃本轮修改。' }); return () => setUnsavedChanges(false) }, [dirty, setUnsavedChanges])
  useEffect(() => { if (!hasSelected && filtered.length) { setSelected(filtered[0].index); setInspector(false) } }, [status, search, hasSelected])
  const changeReport = (action: () => void) => requestNavigation(() => { if (dirty) { const saved = JSON.parse(savedSnapshot); setPlan(saved.plan); setQuantity(saved.quantity); setPersonnel(saved.personnel); setEvidence(saved.evidence); setDecision(saved.decision) } action(); setTab('正文'); setInspector(false); setField('') })
  const save = () => { try { localStorage.setItem('report-center-demo-plan', plan); localStorage.setItem('report-center-demo-draft', snapshot); setSavedSnapshot(snapshot); setNotice('模拟草稿已保存到本机浏览器，未写业务库或提交审批。') } catch { setNotice('浏览器存储不可用，修改尚未保存。') } }
  const heading = <><header className="rc-header"><div><h1>智能报告 <small>模拟演示</small></h1><p>自动整理有记录，人工核对有依据，报告交付有版本。</p></div><div><button onClick={() => setRecord(!record)}><WorkbenchIcon name="clock"/>查看生成记录</button><button onClick={() => setNotice('真实自动成稿与增量更新待接入；当前为固定模拟草稿。')}>{kind === 'monthly' ? '更新月报草稿' : kind === 'weekly' ? '更新周报草稿' : '重新整理草稿 ⌄'}</button><button onClick={() => requestNavigation(onReal)}>真实报告 →</button></div></header>
    <div className="rc-notice" role="note" aria-label="数据与保存范围">固定模拟报告 · 保存仅存当前浏览器，不提交审批、不冻结交付；清理浏览器数据后可能丢失。正式办理请使用上方“真实报告”入口。</div>
    <nav className="rc-types" aria-label="报告周期类型"><button aria-selected={kind === 'daily'} onClick={() => changeReport(() => setKind('daily'))}>施工日报</button><button aria-selected={kind === 'weekly'} onClick={() => changeReport(() => setKind('weekly'))}>施工周报</button><button aria-selected={kind === 'monthly'} onClick={() => changeReport(() => setKind('monthly'))}>施工月报</button></nav>
    {record && kind !== 'daily' && <div className="rc-notice">模拟整理记录：归集4份示例日报 → 分类整理施工内容 → 形成周报草稿；未调用真实模型。</div>}
    {notice && kind !== 'daily' && <div className="rc-notice" role="status">{notice}<button aria-label="关闭报告提示" onClick={() => setNotice('')}>×</button></div>}</>
  if (kind === 'monthly') return <div className="rc-page">{heading}<MonthlyReportCenter onReal={() => requestNavigation(onReal)}/></div>
  if (kind === 'weekly') return <div className="rc-page">{heading}<WeeklyReportCenter onReal={() => requestNavigation(onReal)}/></div>
  return <div className="rc-page">{heading}
    <div className="rc-filters"><select aria-label="报告周期" onChange={() => setNotice('模拟记录为10月4日至6日固定样例，不代表当前真实周期。')}><option>本周</option><option>全部周期</option></select><select aria-label="报告办理状态" value={status} onChange={e => { const value = e.target.value; changeReport(() => setStatus(value)) }}><option>待我办理</option><option>全部状态</option><option>草稿</option><option>已退回</option><option>生成失败</option></select><span>全部分项 · 模拟</span><label><WorkbenchIcon name="photo"/><input aria-label="搜索报告" placeholder="搜索报告或施工任务…" value={search} onChange={e => { const value = e.target.value; changeReport(() => setSearch(value)) }}/></label></div>
    {record && <div className="rc-notice">模拟整理记录：归集5条资料 → 整理施工记录 → 形成展示草稿；真实模型、定时任务和重试记录待接入。</div>}
    {notice && <div className="rc-notice" role="status">{notice}<button aria-label="关闭报告提示" onClick={() => setNotice('')}>×</button></div>}
    <div className={`rc-grid ${inspector ? '' : 'rc-no-inspector'}`}>
      <aside className="rc-list"><h3>{status} <small>模拟</small></h3>{['草稿','已退回','生成失败'].map((state,index) => (status === '待我办理' || status === '全部状态' || status === state) && (`10月${6-index}日施工日报K15`.includes(search) || !search) && <button className={selected === index ? 'rc-selected' : ''} key={state} onClick={() => changeReport(() => setSelected(index))}><WorkbenchIcon name="report"/><div><h4>10月{6-index}日 · 施工日报</h4><p><span className={index ? 'rc-red' : 'rc-amber'}>{index === 0 ? `待补${missing.length}项` : state}</span> {index === 0 && <span className="rc-blue">{decision ? dirty ? '核对待保存' : '更新已处理' : '来源有更新'}</span>}</p><small>v{3-index} · {['09:26','10:14','18:20'][index]}</small></div><b>›</b></button>)}<footer><button onClick={() => { setStatus('全部状态'); setSearch('') }}>切换查看全部报告 →</button><span>‹　1　›</span></footer></aside>
      <section className="rc-document">{!filtered.length ? <div className="rc-empty"><h3>没有符合筛选的报告</h3><p>调整状态或搜索条件后重试。</p><button onClick={() => { setSearch(''); setStatus('全部状态') }}>清除筛选</button></div> : <><header><div><h2>施工日报 <small>草稿 v{3-selected}</small></h2><p>莱基疏港路 LOT2 · 2026年10月{6-selected}日</p></div><button onClick={() => requestNavigation(() => navigate('/dashboard'))}>← 返回工作台</button></header>
        {selected !== 0 ? <div className="rc-empty"><WorkbenchIcon name="report"/><h3>{selected === 1 ? '报告已退回 · 模拟' : '报告生成失败 · 模拟'}</h3><p>{selected === 1 ? '复核意见：施工数量缺少测量依据，请补充后重新核对。' : '示例失败原因：来源整理未完成。真实执行记录与重试待接入。'}</p><button onClick={() => selected === 1 ? setNotice('真实退回记录请切换真实报告，沿用原编辑和复核流程。') : setNotice('真实生成重试 · 待接入，未调用模型。')}>{selected === 1 ? '查看复核意见' : '重试说明'}</button></div> : <>
        <div className="rc-auto"><WorkbenchIcon name="check"/><span>草稿已生成 · 归集5条资料 · {missing.length}项待补充</span><button onClick={() => setRecord(!record)}>展开整理记录 ⌄</button></div>
        <button className="rc-update" onClick={() => setInspector(true)}><WorkbenchIcon name="info"/>{decision ? dirty ? '来源核对已处理 · 待保存 →' : '来源更新已处理 · 查看记录 →' : '新增1条现场记录 · 查看差异 →'}</button>
        <nav className="rc-doc-tabs">{['正文','来源','版本与复核'].map(name => <button aria-selected={tab === name} key={name} onClick={() => setTab(name)}>{name}</button>)}</nav>
        {tab === '来源' ? <div className="rc-empty"><h3>来源与依据 · 模拟</h3><p>影像3张、人工记录2条为演示引用；不作为真实工程证据。</p><button onClick={() => setInspector(true)}>查看模拟来源详情 →</button></div> : tab === '版本与复核' ? <div className="rc-empty"><h3>草稿 v3 · 模拟</h3><p>尚未提交审批。历史冻结版本、差异与独立复核记录沿用真实业务页面，本演示不生成审批回执。</p><button onClick={() => requestNavigation(onReal)}>查看真实报告 →</button></div> : <div className="rc-body">
          <h3>一、施工内容</h3><table><thead><tr><th>施工任务</th><th>现场记录</th><th>工程量</th></tr></thead><tbody><tr><td>K15路基填筑</td><td>已记录填筑施工 · <button onClick={() => setInspector(true)}>查看依据</button></td><td><button className="rc-warning" onClick={() => setField(field ? '' : 'quantity')}>{quantity ? `${quantity} m³ · 待确认` : '待补测量依据'}</button></td></tr><tr><td>承台施工</td><td>模板安装 · 人工记录</td><td className="rc-warning">待核对</td></tr></tbody></table>
          <h3>二、人员与机械</h3><table><tbody><tr><th>人员</th><td><span className="rc-warning">{personnel ? `${personnel}人 · 待确认` : '当日人数待补充'}</span> · <button onClick={() => setField(field ? '' : 'personnel')}>定位字段 →</button></td></tr><tr><th>机械</th><td>可见挖掘机、运输车辆 · 实际投入待确认</td></tr></tbody></table>
          {field && <label className="rc-field">{field === 'quantity' ? '模拟工程量（m³）' : '模拟现场人数（人）'}<input type="number" min="0" aria-label="模拟报告补充字段" value={field === 'quantity' ? quantity : personnel} onChange={e => field === 'quantity' ? setQuantity(e.target.value) : setPersonnel(e.target.value)}/>{field === 'quantity' && <input aria-label="模拟数量依据" placeholder="填写测量记录或依据编号" value={evidence} onChange={e => setEvidence(e.target.value)}/>}<small>人工补充待确认，不自动变成批准实绩。</small></label>}
          <h3>三、明日安排</h3><div className="rc-plan">{editing ? <textarea aria-label="模拟报告明日安排" value={plan} onChange={e => setPlan(e.target.value)}/> : <span>{plan}</span>}<button onClick={() => setEditing(!editing)}>{editing ? '完成编辑' : '人工修改'}</button></div><p className="rc-note">未确认数据不计入批准实绩；未知数量不补零。</p>
          <div className="rc-steps"><b>1　草稿核对</b><span>→　2　独立复核</span><span>→　3　冻结交付</span></div>
        </div>}
        <footer className="rc-actions"><div>{missing.length ? `提交条件：待补${missing.length}项（${missing.join('、')}）` : '模拟填写完整 · 尚需独立核对'} <button onClick={() => { setTab('正文'); if (!quantity.trim() || !evidence.trim()) setField('quantity'); else if (!personnel.trim()) setField('personnel'); else setEditing(true) }}>逐项补充 →</button></div><section><button onClick={save}>保存本机模拟草稿</button><button className="rc-primary" onClick={() => setNotice(missing.length ? `模拟校验未通过：请补充${missing.join('、')}。` : '模拟填写校验通过，尚需独立核对；未提交真实审批，请使用原报告流程。')}>{missing.length ? '检查缺项' : '检查模拟填写'}</button><button onClick={() => setNotice('模拟报告预览即当前正文；正式导出继续使用原报告交付页面。')}>预览</button></section></footer>
        </>}</>}
      </section>
      {inspector && <aside className="rc-inspector"><header><h3>来源差异与依据</h3><button aria-label="关闭来源核对区" onClick={() => setInspector(false)}>×</button></header><div><h4>新增1条现场记录</h4><p>10月6日09:24　手机记录 · 张工</p><button onClick={() => setNotice('模拟来源：张工口述排水沟复查安排。真实记录读取与差异合并待接入。')}>查看原记录</button><hr/><h4>明日安排</h4><section className="rc-old"><span>原内容</span><small>{decision ? decision : '人工修改冲突'}</small><p>继续K15填筑与排水沟整理。</p></section><section className="rc-new"><strong>新建议</strong><p>增加排水沟复查及责任人。</p></section><p>不自动覆盖人工修改。</p><div className="rc-decisions"><button onClick={() => { setDecision('保留原文'); setNotice('已保留模拟原文，待保存。') }}>保留原文</button><button className="rc-primary" onClick={() => { setPlan('增加排水沟复查及责任人。'); setDecision('采用建议'); setNotice('已采用模拟建议，尚未保存或提交审批。') }}>采用建议</button></div><button className="rc-merge" onClick={() => { setTab('正文'); setEditing(true) }}>合并编辑 →</button><h4>来源依据</h4><div className="rc-evidence" role="img" aria-label="AI生成施工影像示意"/><p className="rc-caption">现场记录 IMG_3281 · 模拟素材</p><button onClick={() => setNotice('本图为既有AI生成施工素材，不是该工程的真实影像。')}>查看来源详情</button><table><tbody><tr><th>影响字段</th><td>明日安排</td></tr><tr><th>说明</th><td>工程量未提供测量依据，不能据此补数。</td></tr></tbody></table><div className="rc-inspector-note"><WorkbenchIcon name="info"/>{decision ? dirty ? '核对结果待保存' : '核对结果已保存' : '来源变化待核对'}</div></div></aside>}
    </div><p className="rc-disclaimer">模拟数据，仅用于设计展示；自动执行及差异合并按实际接入状态提供。</p>
  </div>
}
