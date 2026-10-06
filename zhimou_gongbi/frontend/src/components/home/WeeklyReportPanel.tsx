import { useState } from 'react'
import { WorkbenchIcon } from './WorkbenchIcon'
import './WeeklyReportPanel.css'

type Props = { demo: boolean; projectName: string; date: string; canReport: boolean; onDaily: () => void; onReport: () => void }
const read = (key: string, fallback = '') => { try { return localStorage.getItem(key) || fallback } catch { return fallback } }

export default function WeeklyReportPanel({ demo, projectName, date, canReport, onDaily, onReport }: Props) {
  const [day, setDay] = useState<number | null>(null)
  const [versions, setVersions] = useState(false)
  const [notice, setNotice] = useState('')
  const [editing, setEditing] = useState(false)
  const [plan, setPlan] = useState(() => read('workbench-weekly-plan', '继续K15填筑与排水沟整理，责任人、日期待确认。'))
  const [quantities, setQuantities] = useState(() => [read('workbench-weekly-quantity-1'), read('workbench-weekly-quantity-2')])
  const [quantityEdit, setQuantityEdit] = useState<number | null>(null)
  const [reviewed, setReviewed] = useState(false)
  const save = () => {
    try { localStorage.setItem('workbench-weekly-plan', plan); quantities.forEach((value, index) => localStorage.setItem(`workbench-weekly-quantity-${index + 1}`, value)); setNotice('模拟草稿已保存到本机浏览器，未写入业务库。') }
    catch { setNotice('浏览器存储不可用，修改只保留在当前页面。') }
  }
  const sources = () => { setDay(0); setNotice('以下为模拟日报来源；真实来源请切换真实数据并进入报告交付。') }
  if (!demo) return <div className="ww-body ww-live"><header className="ww-title"><h2>施工周报</h2><span className="ww-demo">真实项目</span></header><p>{projectName} · {date}</p><div className="ww-source"><WorkbenchIcon name="report"/>来源与版本沿用原报告交付流程</div><h3>查看项目周报与来源快照</h3><p>首页尚未接入真实周报正文。请在报告交付中查看已保存版本，或生成草稿并核对来源；不以当前日报列表推断完整周报。</p><button className="ww-primary" disabled={!canReport} onClick={onReport}>打开报告交付 →</button>{!canReport && <p>当前岗位无报告交付权限，请由项目经理或资料员办理。</p>}</div>
  return <>
    <div className="ww-body">
      <header className="ww-title"><h2>施工周报</h2><div><span className="ww-auto"><WorkbenchIcon name="report"/>自动汇总草稿</span><button className="ww-version" aria-expanded={versions} onClick={() => setVersions(!versions)}>草稿 v3 <span>⌄</span></button></div></header>
      <p className="ww-project">{projectName} · 2026.10.05 — 10.11 <span className="ww-demo">模拟演示</span></p>
      {versions && <div className="ww-details"><strong>版本记录 · 模拟</strong><p>v3 · 当前展示草稿 · 10月6日09:26</p><p>历史版本与差异对比 · 待添加。已确认版本应保留来源快照。</p></div>}
      <div className="ww-source"><i className="ww-state ww-ok"><WorkbenchIcon name="check"/></i><span>已纳入2份确认日报 · 待确认1份 · 更新于10月6日09:26</span><button onClick={sources}>查看来源 →</button></div>
      <nav className="ww-days" aria-label="本周日报状态">{['一','二','三','四','五','六','日'].map((name, index) => <button key={name} className={`${index === 1 ? 'ww-today' : ''} ${index > 1 ? 'ww-future' : ''}`} disabled={index > 1} aria-pressed={day === index} aria-label={`周${name}10月${index + 5}日${index === 0 ? '已纳入2份' : index === 1 ? '待确认1份' : '未到日期'}`} onClick={() => setDay(day === index ? null : index)}><strong>周{name}</strong><span>10/{String(index + 5).padStart(2,'0')}</span>{index === 1 && <em>今日</em>}<i className={`ww-state ${index === 0 ? 'ww-ok' : index === 1 ? 'ww-pending' : 'ww-muted'}`}><WorkbenchIcon name={index === 0 ? 'check' : index === 1 ? 'clock' : 'minus'}/></i><b>{index === 0 ? '已纳入2份' : index === 1 ? '待确认1份' : '未到日期'}</b></button>)}</nav>
      <p className="ww-help"><WorkbenchIcon name="info"/>点选日期查看日报与来源。</p>
      {day !== null && <div className="ww-details"><strong>10月{day + 5}日 · 模拟日报</strong><p>{day === 0 ? 'K15路基填筑：2份确认日报，合计128 m³。仅用于界面展示。' : '今日日报尚待核对，未纳入已确认工程量。'}</p><button onClick={onDaily}>{day === 0 ? '查看日报面板' : '核对今日日报'} →</button></div>}
      <h3>一、本周施工汇总</h3>
      <div className="ww-table"><table><thead><tr><th>施工任务</th><th>已确认工程量</th><th>来源</th><th>操作</th></tr></thead><tbody>{['K15路基填筑','承台施工','现场排水'].map((task,index) => <tr key={task}><td>{task}</td><td>{index === 0 ? '128 m³' : quantityEdit === index ? <label className="ww-quantity"><input aria-label={`模拟${task}周报数量`} type="number" min="0" step="0.001" value={quantities[index-1]} onChange={e => { setQuantities(values => values.map((v,i) => i === index-1 ? e.target.value : v)); setReviewed(false) }}/><span>m³</span></label> : quantities[index-1] ? <span className="ww-warning">{quantities[index-1]} m³ · 待确认</span> : <span className="ww-warning">待补充</span>}</td><td><button onClick={sources}>{index === 0 ? '2份日报' : '1条记录'}</button></td><td><button onClick={() => index === 0 ? sources() : setQuantityEdit(quantityEdit === index ? null : index)}>{index === 0 ? '查看依据' : quantityEdit === index ? '收起编辑' : '补充数量'}</button></td></tr>)}</tbody></table></div>
      <p className="ww-help"><WorkbenchIcon name="info"/>仅汇总已确认数量；不同单位分别统计，未知不补零。</p>
      <h3>二、人员与机械</h3>
      <div className="ww-resources"><div><WorkbenchIcon name="people"/><span><strong>人员：</strong>按日记录，待核对</span><button onClick={() => { setDay(0); setNotice('模拟人员按日查看，当前未提供已确认人数，不计算累计人次。') }}>查看每日明细 →</button></div><div><WorkbenchIcon name="excavator"/><span><strong>机械：</strong>挖掘机、运输车辆</span><button onClick={() => setNotice('模拟影像可见设备，实际台数与投入时长待人工核对；不作为全天投入记录。')}>查看投入记录 →</button></div></div>
      <h3>三、本周问题与下周安排</h3>
      <div className="ww-facts"><div><strong><WorkbenchIcon name="warning"/>本周问题</strong><span>疑似防护缺项 · 待现场核查 · 责任人待确认</span><button onClick={() => setNotice('模拟问题：疑似防护缺项，尚未现场核实，不作为真实问题发布。真实办理沿用安质研判页面。')}>查看依据 →</button></div><div><strong><WorkbenchIcon name="calendar"/>下周安排</strong><span><small>AI建议</small>{editing ? <textarea aria-label="模拟周报下周安排" value={plan} onChange={e => { setPlan(e.target.value); setReviewed(false) }}/> : plan}</span><button onClick={() => setEditing(!editing)}>{editing ? '收起编辑' : '编辑安排'} →</button></div></div>
      <div className="ww-todos"><WorkbenchIcon name="warning"/><strong>待处理事项：</strong><button onClick={() => setDay(1)}>待确认1份日报 →</button><button onClick={() => setQuantityEdit(1)}>待补充2项数量 →</button></div>
      <p className="ww-help"><WorkbenchIcon name="info"/>新确认日报将提示更新差异，人工修改保留。自动更新联动待添加。</p>
      {notice && <div className="ww-notice" role="status">{notice}<button aria-label="关闭周报提示" onClick={() => setNotice('')}>×</button></div>}
    </div>
    <footer className="ww-footer"><span><i className="ww-state ww-ok"><WorkbenchIcon name="check"/></i>{reviewed ? '模拟待复核 · 尚未批准' : '自动生成草稿 · 尚未提交审批'}</span><div><button className="ww-outline" onClick={save}>保存草稿</button><button className="ww-primary" onClick={() => { setReviewed(true); setNotice('模拟复核预览：待确认日报和数量缺项仍保留，未提交真实审批、未计入实绩。') }}>提交复核</button><button onClick={() => window.print()}>预览</button></div><small>模拟数据，仅用于界面展示。</small></footer>
  </>
}
