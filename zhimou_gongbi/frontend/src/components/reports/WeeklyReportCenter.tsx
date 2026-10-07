import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import Drawer from '@mui/material/Drawer'
import { useUIContext } from '../../store/UIContext'
import { WorkbenchIcon } from '../home/WorkbenchIcon'
import './WeeklyReportCenter.css'

const weeks = [
  { name: '本周', range: '10.05—10.11', state: '持续汇总', version: 3 },
  { name: '上周', range: '09.28—10.04', state: '已冻结', version: 2 },
  { name: '前一周', range: '09.21—09.27', state: '已交付', version: 1 },
]
const defaultPlan = '继续路基填筑，复查排水沟，落实问题责任人。'
const draftKey = 'weekly-report-center-demo-v1'

export default function WeeklyReportCenter({ onReal }: { onReal: () => void }) {
  const navigate = useNavigate()
  const { requestNavigation, setUnsavedChanges } = useUIContext()
  const [selected, setSelected] = useState(0)
  const [tab, setTab] = useState('正文')
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('全部状态')
  const [period, setPeriod] = useState('全部周期')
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
    setUnsavedChanges(dirty, undefined, { message: '模拟周报安排尚未保存，请保存或放弃修改。' })
    return () => setUnsavedChanges(false)
  }, [dirty, setUnsavedChanges])
  const change = (action: () => void) => requestNavigation(() => {
    if (dirty) setPlan(savedPlan)
    action(); setEditing(false); setPanel('')
  })
  const rows = weeks.filter((week, i) => (period === '全部周期' || i === 0)
    && (status === '全部状态' || (status === '待我办理' ? i === 0 : week.state === status))
    && (!search || `${week.name}${week.range}施工周报K15路基填筑`.includes(search)))
  const visible = rows.some(week => week === weeks[selected])
  useEffect(() => {
    if (!visible && rows.length) { setSelected(weeks.indexOf(rows[0])); setTab('正文') }
  }, [period, status, search, visible])
  const frozen = selected !== 0
  const save = () => {
    try { localStorage.setItem(draftKey, plan); setSavedPlan(plan); setNotice('模拟周报草稿已保存到本机，未写业务库或提交审批。') }
    catch { setNotice('浏览器存储不可用，草稿尚未保存。') }
  }
  const open = (value: string) => setPanel(value)
  return <div className="wc-page">
    <div className="rc-filters wc-filters">
      <label><WorkbenchIcon name="calendar"/><select aria-label="周报周期" value={period} onChange={e => { const value = e.target.value; change(() => setPeriod(value)) }}><option value="本周">本周 2026.10.05—10.11</option><option>全部周期</option></select></label>
      <select aria-label="周报办理状态" value={status} onChange={e => { const value = e.target.value; change(() => setStatus(value)) }}><option>待我办理</option><option>全部状态</option><option>持续汇总</option><option>已冻结</option><option>已交付</option></select>
      <span>全部分项 · 模拟</span>
      <label><WorkbenchIcon name="photo"/><input aria-label="搜索周报" placeholder="搜索周报或施工任务…" value={search} onChange={e => { const value = e.target.value; change(() => setSearch(value)) }}/></label>
    </div>
    {notice && <div className="rc-notice" role="status">{notice}<button aria-label="关闭周报提示" onClick={() => setNotice('')}>×</button></div>}
    <div className="wc-layout">
      <aside className="wc-list"><h3>周报记录 <small>模拟</small></h3>{rows.map(week => {
        const index = weeks.indexOf(week)
        return <button key={week.range} className={index === selected ? 'wc-selected' : ''} onClick={() => change(() => { setSelected(index); setTab('正文') })}><div><h4>{week.name} · {week.range}</h4><p><span className={index === 0 ? 'wc-teal' : 'wc-muted-chip'}>{week.state}</span>{index === 0 && <span className="rc-amber">待核对2项</span>}</p><small>{index === 0 ? '草稿 ' : ''}v{week.version}{index === 0 ? ' · 09:26' : ''}</small></div><span>›</span></button>
      })}{!rows.length && <p className="wc-list-empty">没有符合筛选的周报</p>}</aside>
      <section className="wc-document">{!rows.length ? <div className="rc-empty"><h3>没有符合筛选的周报</h3><button onClick={() => { setSearch(''); setStatus('全部状态'); setPeriod('全部周期') }}>清除筛选</button></div> : <>
        <header><div><h2>施工周报 <small>{frozen ? weeks[selected].state : '草稿'} v{weeks[selected].version}</small></h2><p>莱基疏港路 LOT2 · 2026年{selected === 0 ? '10月5日—10月11日' : selected === 1 ? '9月28日—10月4日' : '9月21日—9月27日'}</p></div><button onClick={() => requestNavigation(() => navigate('/dashboard'))}>返回工作台 →</button></header>
        {frozen ? <div className="rc-empty"><WorkbenchIcon name="report"/><h3>{weeks[selected].state} · 模拟版本</h3><p>历史版本为状态示例，不编造冻结正文或审批回执。</p><button onClick={onReal}>查看真实报告 →</button></div> : <>
          <div className="wc-auto"><span><WorkbenchIcon name="check"/>来源已归集</span><i>→</i><span><WorkbenchIcon name="check"/>草稿已整理</span><i>→</i><span className="rc-amber">待人工核对 2项</span><button onClick={() => open('整理记录')}>查看整理记录 ›</button></div>
          <nav className="wc-days" aria-label="周报七天来源状态">{['一','二','三','四','五','六','日'].map((name, i) => <button key={name} aria-pressed={day === i} className={`${i < 2 ? 'wc-included' : 'wc-future'} ${day === i ? 'wc-day-selected' : ''}`} onClick={() => { setDay(i); open('每日来源') }}><strong>周{name}</strong><span>10/{String(5 + i).padStart(2, '0')}</span><b>{i < 2 ? '已纳入2份' : '未到日期'}</b></button>)}</nav>
          <div className="wc-source-line"><p>已纳入4份符合条件的日报 · 另有1份待确认 · 来源截止：10月6日09:26</p><div><button className="wc-update" onClick={() => open('来源变化')}><WorkbenchIcon name="info"/>新增1份日报 · 影响2个章节　查看变化 →</button><button className="wc-pending" onClick={() => open('待核对事项')}><WorkbenchIcon name="info"/>待核对2项　逐项处理 →</button></div></div>
          <nav className="rc-doc-tabs">{['正文','来源日报','版本与复核'].map(name => <button key={name} aria-selected={tab === name} onClick={() => setTab(name)}>{name}</button>)}</nav>
          {tab === '正文' ? <div className="wc-body">
            <section className="wc-summary"><h3>一、本周主要成果</h3><button onClick={() => open('来源日报')}>来源：4份日报</button><p>已记录K15路基填筑、承台模板安装及现场排水整理。</p></section>
            <h3>二、施工内容与工程量</h3><div className="wc-table-scroll"><table><thead><tr><th>施工任务</th><th>本周记录</th><th>工程量与依据</th><th>来源</th></tr></thead><tbody>
              <tr><td>K15路基填筑</td><td>已记录填筑施工</td><td><button className="rc-amber" onClick={() => open('待核对事项')}>待补数量依据</button></td><td><button onClick={() => open('K15来源日报')}>查看2份日报</button></td></tr>
              <tr><td>承台施工</td><td>模板安装 · 人工记录</td><td><span className="rc-amber">待核对</span></td><td><button onClick={() => open('承台来源日报')}>查看日报</button></td></tr>
              <tr><td>现场排水</td><td>沟槽整理</td><td>暂无核定数量</td><td><button onClick={() => open('排水来源日报')}>查看日报</button></td></tr>
            </tbody></table></div>
            <h3>三、人员与机械</h3><div className="wc-facts"><div><WorkbenchIcon name="people"/><strong>人员</strong><span>按人日汇总，待核对完整性</span></div><div><WorkbenchIcon name="excavator"/><strong>机械</strong><span>已记录挖掘机及运输车辆，台班待补</span></div></div>
            <div className="wc-analysis"><section><h3>四、安全与质量</h3><p><WorkbenchIcon name="shield"/>已记录1项待现场核查问题 <button onClick={() => open('安全质量记录')}>查看记录 →</button></p></section><section><h3>五、进度与未完成事项</h3><p><WorkbenchIcon name="progress"/>未补有效任务映射，暂不计算完成率</p></section></div>
            <h3>六、下周重点 <button className="wc-edit" onClick={() => setEditing(!editing)}>{editing ? '完成编辑' : '人工可修改'}</button></h3><div className="wc-plan">{editing ? <textarea aria-label="模拟周报下周安排" value={plan} onChange={e => setPlan(e.target.value)}/> : <p>{plan}</p>}</div>
            <p className="wc-boundary"><WorkbenchIcon name="info"/>未确认数据不计入批准实绩；影像观察不等于实际投入。</p>
          </div> : <div className="wc-tab-content"><h3>{tab}</h3>{tab === '来源日报' ? <><p>周一2份、周二2份已纳入；另有1份待确认，未计入本周汇总。全部为固定模拟样例。</p><button onClick={() => open('来源日报')}>核对来源清单 →</button></> : <><p>当前草稿 v3 · 未提交独立复核，未冻结交付。真实审批、冻结版本与交付沿用原业务流程。</p><button onClick={onReal}>查看真实报告 →</button></>}</div>}
          <footer className="wc-footer"><div className="wc-steps"><b><span className="wc-step-dot"/>草稿核对</b><i>→</i><span><span className="wc-step-dot"/>独立复核</span><i>→</i><span><span className="wc-step-dot"/>冻结交付</span></div><div className="wc-actions"><button className="wc-pending" onClick={() => open('待核对事项')}>待核对：工程量依据、人员汇总</button><button onClick={save}><WorkbenchIcon name="report"/>保存本机模拟草稿</button><button className="rc-primary" onClick={() => open('待核对事项')}><WorkbenchIcon name="check"/>检查并定位缺项</button><button onClick={() => open('预览')}>预览</button></div><p>冻结版本不随来源更新自动覆盖。</p></footer>
        </>}
      </>}</section>
    </div>
    <p className="rc-disclaimer">固定模拟数据，仅用于设计展示；本机保存不等于确认、审批或实绩。</p>
    {panel && <Drawer anchor="right" open onClose={() => setPanel('')}><section className="wc-review" role="dialog" aria-modal="true" aria-label={panel}><header><h3>{panel} · 模拟</h3><button autoFocus aria-label="关闭周报核对" onClick={() => setPanel('')}>×</button></header>
      {panel === '每日来源' ? <p>周{['一','二','三','四','五','六','日'][day]} · 10月{5 + day}日：{day < 2 ? '2份模拟日报已纳入，来源内容可在正文逐项追溯。' : '未到模拟日期，尚无来源记录；不等同于当天没有施工。'}</p>
      : panel === '待核对事项' ? <><p>① 工程量依据：缺少测量记录，不根据影像补数。</p><p>② 人员汇总：缺少完整出勤依据，不将影像人数转成人日。</p><button onClick={onReal}>前往真实报告办理 →</button></>
      : panel === '来源变化' ? <><p>新增1份待确认日报涉及“施工内容”和“下周安排”。当前未纳入，草稿内容未被覆盖。</p><p>真实增量合并待接入，保留人工修改和既有冻结版本。</p></>
      : panel === '预览' ? <><h3>施工周报 · 草稿 v3</h3><p>本周已记录路基填筑、承台模板安装及排水整理。</p><p>下周重点：{plan}</p><p>2项待核对，非正式交付件。完整正文见当前页面；正式导出沿用原报告流程。</p></>
      : panel === '整理记录' ? <p>固定演示：归集4份示例日报 → 分类整理 → 形成展示草稿。后台自动化与真实模型未执行。</p>
      : <><p>模拟来源：10月5日、6日的施工记录，包含路基填筑、承台模板安装与排水整理。</p><p>展示引用不作为真实工程证据，实际来源清单请使用真实报告入口。</p><button onClick={onReal}>查看真实报告 →</button></>}
      <button onClick={() => setPanel('')}>返回周报</button>
    </section></Drawer>}
  </div>
}
