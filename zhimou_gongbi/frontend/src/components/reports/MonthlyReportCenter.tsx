import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import Drawer from '@mui/material/Drawer'
import { useUIContext } from '../../store/UIContext'
import { WorkbenchIcon } from '../home/WorkbenchIcon'
import './MonthlyReportCenter.css'

const weeks = [
  { name: '2026年10月', range: '10月', state: '月中持续汇总', version: 3 },
  { name: '2026年9月', range: '9月', state: '已冻结', version: 2 },
  { name: '2026年8月', range: '8月', state: '已交付', version: 1 },
]
const defaultPlan = '继续路基施工，跟进排水复查，落实已记录问题的责任人与期限。'
const draftKey = 'monthly-report-center-demo-v1'

export default function MonthlyReportCenter({ onReal }: { onReal: () => void }) {
  const navigate = useNavigate()
  const { requestNavigation, setUnsavedChanges } = useUIContext()
  const [selected, setSelected] = useState(0)
  const [tab, setTab] = useState('正文')
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('全部状态')
  const [period, setPeriod] = useState('全部月份')
  const [day, setDay] = useState(1)
  const [panel, setPanel] = useState('')
  const [notice, setNotice] = useState('')
  const [editing, setEditing] = useState(false)
  const [plan, setPlan] = useState(() => {
    try { return localStorage.getItem(draftKey) || defaultPlan } catch { return defaultPlan }
  })
  const [savedPlan, setSavedPlan] = useState(plan)
  const dirty = plan !== savedPlan
  useEffect(() => {
    setUnsavedChanges(dirty, undefined, { message: '模拟月报安排尚未保存，请保存或放弃修改。' })
    return () => setUnsavedChanges(false)
  }, [dirty, setUnsavedChanges])
  const change = (action: () => void) => requestNavigation(() => {
    if (dirty) setPlan(savedPlan)
    action(); setEditing(false); setPanel('')
  })
  const rows = weeks.filter((week, i) => (period === '全部月份' || week.range === period)
    && (status === '全部状态' || (status === '待我办理' ? i === 0 : week.state === status))
    && (!search || `${week.name}${week.range}施工月报K15路基填筑`.includes(search)))
  const visible = rows.some(week => week === weeks[selected])
  useEffect(() => {
    if (!visible && rows.length) { setSelected(weeks.indexOf(rows[0])); setTab('正文') }
  }, [period, status, search, visible])
  const frozen = selected !== 0
  const save = () => {
    try { localStorage.setItem(draftKey, plan); setSavedPlan(plan); setNotice('模拟月报草稿已保存到本机，未写业务库或提交审批。') }
    catch { setNotice('浏览器存储不可用，草稿尚未保存。') }
  }
  const open = (value: string) => setPanel(value)
  return <div className="wc-page mc-page">
    <div className="rc-filters wc-filters">
      <label><WorkbenchIcon name="calendar"/><select aria-label="月报周期" value={period} onChange={e => { const value = e.target.value; change(() => setPeriod(value)) }}><option value="10月">本月 2026年10月</option><option value="9月">2026年9月</option><option value="8月">2026年8月</option><option>全部月份</option></select></label>
      <select aria-label="月报办理状态" value={status} onChange={e => { const value = e.target.value; change(() => setStatus(value)) }}><option>待我办理</option><option>全部状态</option><option>月中持续汇总</option><option>已冻结</option><option>已交付</option></select>
      <span>全部分项 · 模拟</span>
      <label><WorkbenchIcon name="photo"/><input aria-label="搜索月报" placeholder="搜索月报或施工任务…" value={search} onChange={e => { const value = e.target.value; change(() => setSearch(value)) }}/></label>
    </div>
    {notice && <div className="rc-notice" role="status">{notice}<button aria-label="关闭月报提示" onClick={() => setNotice('')}>×</button></div>}
    <div className="wc-layout">
      <aside className="wc-list"><h3>月报记录 <small>模拟</small></h3>{rows.map(week => {
        const index = weeks.indexOf(week)
        return <button key={week.range} className={index === selected ? 'wc-selected' : ''} onClick={() => change(() => { setSelected(index); setTab('正文') })}><div><h4>{week.name}</h4><p><span className={index === 0 ? 'wc-teal' : 'wc-muted-chip'}>{week.state}</span>{index === 0 && <span className="rc-amber">待核对2项</span>}</p><small>{index === 0 ? '草稿 ' : ''}v{week.version}{index === 0 ? ' · 09:26' : ''}</small></div><span>›</span></button>
      })}{!rows.length && <p className="wc-list-empty">没有符合筛选的月报</p>}</aside>
      <section className="wc-document">{!rows.length ? <div className="rc-empty"><h3>没有符合筛选的月报</h3><button onClick={() => { setSearch(''); setStatus('全部状态'); setPeriod('全部月份') }}>清除筛选</button></div> : <>
        <header><div><h2>施工月报 · {weeks[selected].name} <small>{frozen ? weeks[selected].state : '草稿'} v{weeks[selected].version}</small></h2><p>莱基疏港路 LOT2 · {frozen ? weeks[selected].state : '月中持续汇总'}</p>{!frozen && <p className="mc-cutoff">截止：2026年10月6日09:26 · 非完整月报</p>}</div><button onClick={() => requestNavigation(() => navigate('/dashboard'))}>返回工作台 →</button></header>
        {frozen ? <div className="rc-empty"><WorkbenchIcon name="report"/><h3>{weeks[selected].state} · 模拟版本</h3><p>历史版本为状态示例，不编造冻结正文或审批回执。</p><button onClick={onReal}>查看真实报告 →</button></div> : <>
          <div className="wc-auto"><span><WorkbenchIcon name="check"/>来源已归集</span><i>→</i><span><WorkbenchIcon name="check"/>月度草稿已整理</span><i>→</i><span className="rc-amber"><WorkbenchIcon name="info"/>待人工核对 2项</span><button onClick={() => open('整理记录')}>查看整理记录 ›</button></div>
          <div className="mc-highlights"><div><WorkbenchIcon name="report"/><section><h4>本月主要成果</h4><p>已记录路基填筑、承台安装和排水整理</p></section></div><button onClick={() => open('待核对事项')}><WorkbenchIcon name="info"/><section><h4>待核对 <span className="rc-amber">2项</span></h4><p>数量依据、人员汇总　定位 →</p></section></button><button onClick={() => open('需协调事项')}><WorkbenchIcon name="note"/><section><h4>需协调 <span className="rc-amber">1项</span></h4><p>排水复查责任人　查看 →</p></section></button></div>
          <div className="mc-coverage-title"><strong>来源覆盖情况</strong><span>按本月原始日报汇总，周报仅作来源导航，不重复累加。</span><button onClick={() => open('来源变化')}>新增2份来源 · 影响2个章节　查看变化 →</button></div>
          <nav className="mc-coverage" aria-label="月报来源覆盖">{['10.01—10.04','10.05—10.11','10.12—10.18','10.19—10.25','10.26—10.31'].map((range,i) => <button key={range} aria-pressed={day === i} className={day === i ? 'mc-active' : ''} onClick={() => {setDay(i);open('覆盖来源')}}><span>{range}</span><b>{i === 0 ? '部分记录待补' : i === 1 ? '汇总至10/06' : '未到日期'}</b></button>)}</nav>
          <nav className="rc-doc-tabs">{['正文','来源与口径','版本与复核'].map(name => <button key={name} aria-selected={tab === name} onClick={() => setTab(name)}>{name}</button>)}</nav>
          {tab === '正文' ? <div className="wc-body mc-body"><div>
            <section className="wc-summary"><h3>一、本月主要成果</h3><button onClick={() => open('来源日报')}>来源可查</button><p>已记录路基填筑、承台模板安装及现场排水整理。<span className="mc-auto-tag">自动整理</span></p></section>
            <h3>二、施工内容与工程量</h3><div className="wc-table-scroll"><table><thead><tr><th>施工任务</th><th>本月记录</th><th>工程量与依据</th><th>来源</th></tr></thead><tbody><tr><td>K15路基填筑</td><td>已记录填筑施工</td><td><button className="rc-amber" onClick={() => open('待核对事项')}>待补测量依据</button></td><td><button onClick={() => open('K15来源日报')}>查看日报</button></td></tr><tr><td>承台施工</td><td>模板安装 · 人工记录</td><td><span className="rc-amber">待核对</span></td><td><button onClick={() => open('承台来源日报')}>查看日报</button></td></tr><tr><td>现场排水</td><td>沟槽整理</td><td>暂无核定数量</td><td><button onClick={() => open('排水来源日报')}>查看日报</button></td></tr></tbody></table></div>
            <h3>三、计划与实际进展</h3><p>缺少有效任务映射，暂不计算完成率。<button className="mc-link" onClick={() => open('统计口径')}>查看口径 →</button></p>
          </div><div>
            <h3>四、人员与机械</h3><p>人员按人日汇总，机械按台班核对；缺失记录待补。</p>
            <h3>五、安全与质量</h3><p>已记录1项待现场核查问题 <button className="mc-link" onClick={() => open('安全质量记录')}>查看记录 →</button></p>
            <h3>六、未完成事项与需协调事项</h3><div className="wc-table-scroll"><table className="mc-coordination"><thead><tr><th>事项</th><th>影响</th><th>责任人</th><th>下一步</th></tr></thead><tbody><tr><td>排水沟复查</td><td>安排待落实</td><td><button className="rc-amber" onClick={() => open('需协调事项')}>待补</button></td><td>指定责任人并补充记录</td></tr></tbody></table></div>
            <h3>七、下月安排 <button className="wc-edit" onClick={() => setEditing(!editing)}>{editing ? '完成编辑' : '人工可修改'}</button></h3><div className="wc-plan">{editing ? <textarea aria-label="模拟月报下月安排" value={plan} onChange={e => setPlan(e.target.value)}/> : <p>{plan}</p>}</div>
          </div><p className="wc-boundary mc-boundary"><WorkbenchIcon name="info"/>月中安排为草稿，月末核对后冻结；未知数量不补零，批准实绩与计量认证分别标识。</p></div> : <div className="wc-tab-content"><h3>{tab}</h3>{tab === '来源与口径' ? <><p>按本月原始日报去重归集，不将周报汇总数字重复计入。跨月周只取本月范围内的记录，未确认来源不纳入。</p><button onClick={() => open('统计口径')}>核对来源与口径 →</button></> : <><p>当前草稿 v3 · 未提交独立复核，未冻结交付。真实审批、冻结版本与交付沿用原业务流程。</p><button onClick={onReal}>查看真实报告 →</button></>}</div>}
          <footer className="wc-footer"><div className="wc-steps"><b><span className="wc-step-dot"/>草稿核对</b><i>→</i><span><span className="wc-step-dot"/>独立复核</span><i>→</i><span><span className="wc-step-dot"/>冻结交付</span></div><div className="wc-actions"><button className="wc-pending" onClick={() => open('待核对事项')}>待核对：工程量依据、人员汇总</button><button onClick={save}><WorkbenchIcon name="report"/>保存本机模拟草稿</button><button className="rc-primary" onClick={() => open('待核对事项')}><WorkbenchIcon name="check"/>核对缺项</button><button onClick={() => open('预览')}>预览</button></div><p>冻结版本不随来源更新自动覆盖。</p></footer>
        </>}
      </>}</section>
    </div>
    <p className="rc-disclaimer">固定模拟数据，仅用于设计展示；本机保存不等于确认、审批或实绩。</p>
    {panel && <Drawer anchor="right" open onClose={() => setPanel('')}><section className="wc-review" role="dialog" aria-modal="true" aria-label={panel}><header><h3>{panel} · 模拟</h3><button autoFocus aria-label="关闭月报核对" onClick={() => setPanel('')}>×</button></header>
      {panel === '覆盖来源' ? <p>{['10.01—10.04','10.05—10.11','10.12—10.18','10.19—10.25','10.26—10.31'][day]}：{day === 0 ? '部分日期缺少完整模拟记录，未知不补零。' : day === 1 ? '固定模拟汇总截至10月6日；待确认来源不计入。' : '未到模拟日期，尚无来源记录，不等于没有施工。'}</p>
      : panel === '待核对事项' ? <><p>① 工程量依据：缺少测量记录，不根据影像补数。</p><p>② 人员汇总：缺少完整出勤依据，不将影像人数转成人日。</p><button onClick={onReal}>前往真实报告办理 →</button></>
      : panel === '来源变化' ? <><p>新增2份待确认来源涉及“施工内容”和“下月安排”。当前未纳入，草稿内容未被覆盖。</p><p>真实增量合并待接入，保留人工修改和既有冻结版本。</p></>
      : panel === '预览' ? <><h3>施工月报 · 草稿 v3</h3><p>本月已记录路基填筑、承台模板安装及排水整理。</p><p>下月安排：{plan}</p><p>2项待核对，非正式交付件。完整正文见当前页面；正式导出沿用原报告流程。</p></>
      : panel === '需协调事项' ? <><p>排水沟复查：安排待落实，责任人尚未提供。</p><p>需指定责任人、补充期限和依据。当前为模拟事项，不自动派发真实任务。</p><button onClick={onReal}>前往真实报告办理 →</button></>
      : panel === '统计口径' ? <p>本月原始记录去重；跨月只取本月范围；单位与任务口径一致才可累加。人员按人日、机械按台班，缺失不补零；批准实绩与业主认证分开。</p>
      : panel === '整理记录' ? <p>固定演示：归集4份示例日报 → 分类整理 → 形成展示草稿。后台自动化与真实模型未执行。</p>
      : <><p>模拟来源：10月5日、6日的施工记录，包含路基填筑、承台模板安装与排水整理。</p><p>展示引用不作为真实工程证据，实际来源清单请使用真实报告入口。</p><button onClick={onReal}>查看真实报告 →</button></>}
      <button onClick={() => setPanel('')}>返回月报</button>
    </section></Drawer>}
  </div>
}
