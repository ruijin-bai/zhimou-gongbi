import { useEffect, useState, useRef } from 'react'
import { Alert, Button, Dialog, DialogTitle, DialogContent, DialogActions, Skeleton, Stack, Typography } from '@mui/material'
import DescriptionOutlined from '@mui/icons-material/DescriptionOutlined'
import FactCheckOutlined from '@mui/icons-material/FactCheckOutlined'
import CheckCircleOutlined from '@mui/icons-material/CheckCircleOutlined'
import TimelineOutlined from '@mui/icons-material/TimelineOutlined'
import MicNoneOutlined from '@mui/icons-material/MicNoneOutlined'
import AttachFileOutlined from '@mui/icons-material/AttachFileOutlined'
import AutoAwesomeOutlined from '@mui/icons-material/AutoAwesomeOutlined'
import ErrorRounded from '@mui/icons-material/ErrorRounded'
import { useNavigate } from 'react-router-dom'
import { useProject } from '../../store/ProjectContext'
import { useAuth } from '../../hooks/useAuth'
import { useUIContext } from '../../store/UIContext'
import { dailyLogsApi } from '../../api/dailyLogs'
import { reportsApi } from '../../api/reports'
import { imagesApi } from '../../api/images'
import AuthImage from '../image/AuthImage'
import type { DailyLog, DailyLogDetail, SiteImage } from '../../types'
import { DAILY_LOG_STATUS_LABELS } from '../../utils/constants'
import { withReturnContext, isContextReturnPath } from '../../utils/returnContext'
import { useCurrentDate } from '../../hooks/useCurrentDate'
import './ReportWorkbench.css'
import { WorkbenchIcon, ReportOutcomeIcon } from './WorkbenchIcon'
import { demoLogs, demoTasks } from './workbenchDemo'
import WeeklyReportPanel from './WeeklyReportPanel'

export default function ReportWorkbench() {
  const calendarDate = useCurrentDate()
  const { currentProject, loading: projectLoading } = useProject()
  const { user } = useAuth()
  const { requestNavigation } = useUIContext()
  const navigate = useNavigate()
  const [demo, setDemo] = useState(() => localStorage.getItem('workbench-mode') !== 'live')
  const [logs, setLogs] = useState<DailyLog[]>([])
  const [photos, setPhotos] = useState<SiteImage[]>([])
  const [weeklyCount, setWeeklyCount] = useState<number | null>(null)
  const [loading, setLoading] = useState(false)
  const [errors, setErrors] = useState<string[]>([])
  const [reload, setReload] = useState(0)
  const [tab, setTab] = useState<'daily' | 'weekly'>('daily')
  const [pending, setPending] = useState('')
  const [demoQuantity, setDemoQuantity] = useState(() => localStorage.getItem('workbench-demo-quantity') || '')
  const [demoUnit, setDemoUnit] = useState(() => localStorage.getItem('workbench-demo-unit') || 'm³')
  const [demoPersonnel, setDemoPersonnel] = useState(() => localStorage.getItem('workbench-demo-personnel') || '')
  const [demoMachinery, setDemoMachinery] = useState(() => localStorage.getItem('workbench-demo-machinery') || '')
  const [demoPlan, setDemoPlan] = useState(() => localStorage.getItem('workbench-demo-plan') || '')
  const [demoMatched, setDemoMatched] = useState(() => localStorage.getItem('workbench-demo-matched') === 'true')
  const [demoSubmitted, setDemoSubmitted] = useState(() => localStorage.getItem('workbench-demo-status') === 'pending_review')
  const [sourceOpen, setSourceOpen] = useState(false)
  const [sourceLog, setSourceLog] = useState<DailyLogDetail | null>(null)
  const [sourceTarget, setSourceTarget] = useState<DailyLog | undefined>()
  const [sourceError, setSourceError] = useState('')
  const sourceRequest = useRef(0)
  const [updated, setUpdated] = useState('')
  useEffect(() => {
    try { localStorage.setItem('workbench-demo-matched', String(demoMatched)); localStorage.setItem('workbench-demo-status', demoSubmitted ? 'pending_review' : 'draft') } catch { /* local preview remains usable when storage is unavailable */ }
  }, [demoMatched, demoSubmitted])
  const canManage = ['project_manager', 'manager', 'admin'].includes(user?.role || '')
  const canReport = canManage || user?.role === 'documenter'
  const canEdit = canManage || user?.role === 'technician'
  const go = (path: string) => requestNavigation(() => navigate(isContextReturnPath(path) ? withReturnContext(path, '/dashboard') : path))
  useEffect(() => {
    if (demo) { setLogs(demoLogs); setPhotos([]); setWeeklyCount(4); setLoading(false); setErrors([]); setUpdated('09:26'); return }
    setLogs([]); setPhotos([]); setWeeklyCount(null)
    if (!currentProject) return
    let active = true
    setLoading(true)
    setErrors([])
    const fetchData = async () => {
      const result = await Promise.allSettled([
        dailyLogsApi.list({ project_id: currentProject.id, page_size: 20, sort: 'date' }),
        imagesApi.list({ project_id: currentProject.id, page_size: 3 }),
        canReport ? reportsApi.listWeekly(undefined, currentProject.id) : Promise.resolve(null),
      ])
      if (!active) return
      const failed: string[] = []
      if (result[0].status === 'fulfilled') setLogs(result[0].value.data.items)
      else { setLogs([]); failed.push('日报加载失败') }
      if (result[1].status === 'fulfilled') setPhotos(result[1].value.data.items)
      else { setPhotos([]); failed.push('影像加载失败') }
      if (result[2].status === 'fulfilled') setWeeklyCount(result[2].value?.data.length ?? null)
      else { setWeeklyCount(null); failed.push('周报加载失败') }
      setErrors(failed)
      setLoading(false)
      setUpdated(new Date().toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' }))
    }
    void fetchData()
    return () => { active = false }
  }, [currentProject?.id, reload, canReport, demo, calendarDate])
  const date = demo ? '2026-10-06' : calendarDate
  const projectName = demo ? '莱基疏港路 LOT2' : currentProject?.name || '尚未选择项目'
  const todayLogs = logs.filter(log => log.date === date)
  const selected = todayLogs[0] || logs[0]
  const rows = todayLogs.length ? todayLogs : selected ? [selected] : []
  const demoTodo = demoLogs.filter((_,index) => !demoSubmitted && (index === 0 ? !demoQuantity.trim() || !Number.isFinite(Number(demoQuantity)) || Number(demoQuantity) < 0 : index === 1 ? !demoMatched : !demoPlan.trim()))
  const todo = demo ? demoTodo : logs.filter(log => log.status === 'draft' || log.status === 'returned' || (canManage && log.status === 'pending_review')).slice(0, 3)
  const edit = (log?: DailyLog) => demo ? setPending('模拟日报核对：K15路基填筑的数量与依据、现场排水数量、明日安排尚待补充。演示记录仅供视觉展示，不提交业务审批。切换真实数据后可进入原日报编辑与复核流程。') : log ? go(`/daily-logs/${log.id}?from=%2Fdashboard`) : go('/daily-logs')
  const locate = (log: DailyLog | undefined, field: string) => {
    if (!demo) { if (log) go(`/daily-logs/${log.id}?from=%2Fdashboard&focus_field=${field}`); else edit(); return }
    if (field === 'work_task_id') { setPending('模拟任务匹配：选择K15路基填筑作为资料所属任务；只影响本页演示。'); return }
    const element = document.querySelector<HTMLInputElement>(field === 'quantity_done' ? '[aria-label="模拟填筑数量"]' : '[aria-label="模拟明日安排"]')
    element?.scrollIntoView({block:'center',behavior:'smooth'}); element?.focus()
  }
  const saveDemo = () => {
    try { localStorage.setItem('workbench-demo-quantity', demoQuantity); localStorage.setItem('workbench-demo-plan', demoPlan); localStorage.setItem('workbench-demo-unit',demoUnit); localStorage.setItem('workbench-demo-personnel',demoPersonnel); localStorage.setItem('workbench-demo-machinery',demoMachinery); setPending('模拟修改已保存到本机浏览器；未写入业务库，未提交审批。') }
    catch { setPending('本机存储不可用，修改只保留在当前页面，请勿关闭。') }
  }
  const showSources = async (log?: DailyLog) => {
    setSourceOpen(true); setSourceLog(null); setSourceError(''); setSourceTarget(log)
    const request = ++sourceRequest.current
    if (demo) return
    if (!log) { setSourceError('当前暂无日报来源，请先选择项目或创建日报。'); return }
    try { const result = await dailyLogsApi.getDetail(log.id)
      if (request !== sourceRequest.current) return
      if (result.data.project_id !== currentProject?.id) { setSourceError('来源不属于当前项目，已停止展示。'); return }
      setSourceLog(result.data)
    } catch { if (request === sourceRequest.current) setSourceError('来源读取失败，请重试；未使用模拟图片替代原件。') }
  }
  useEffect(() => {
    const refresh = () => { if (!demo && document.visibilityState === 'visible') setReload(value => value + 1) }
    window.addEventListener('focus',refresh); document.addEventListener('visibilitychange',refresh)
    return () => { window.removeEventListener('focus',refresh); document.removeEventListener('visibilitychange',refresh); sourceRequest.current += 1 }
  }, [demo, currentProject?.id])
  const submit = () => {
    if (!demo) { edit(selected); return }
    if (!demoQuantity.trim() || !Number.isFinite(Number(demoQuantity)) || Number(demoQuantity) < 0 || !demoPlan.trim() || !demoMatched) { setPending('模拟复核未提交：请补充有效数量和明日安排，并确认资料所属任务。实际审批仍使用原日报流程。'); return }
    try { localStorage.setItem('workbench-demo-quantity',demoQuantity); localStorage.setItem('workbench-demo-plan',demoPlan); localStorage.setItem('workbench-demo-unit',demoUnit); localStorage.setItem('workbench-demo-personnel',demoPersonnel); localStorage.setItem('workbench-demo-machinery',demoMachinery) } catch { /* preview remains in memory */ }
    setDemoSubmitted(true); setPending('模拟复核预览：已标记待复核，尚未批准，不计入真实周报或实绩账本。')
  }
  const report = () => demo ? setTab('weekly') : canReport ? go('/project-control/reports') : setPending('周报汇总：当前岗位无报告交付权限，请由项目经理或资料员办理。')
  const wait = (name: string) => setPending(`${name} · 待添加。当前可通过已有日报、影像和报告页面继续办理。`)
  return <div className="report-workbench">
    <div className="wb-mode"><span>{demo ? '概念演示 · 模拟数据与AI生成图像' : '真实项目数据'}</span><button onClick={() => { localStorage.setItem('workbench-mode', demo ? 'live' : 'demo'); setDemo(!demo) }}>{demo ? '切换真实数据' : '查看模拟效果'}</button></div>
    <header className="wb-heading">
      <div><h1>智能工作台</h1><p>{demo ? '手机资料自动同步，日报周报持续整理。' : '现场资料统一查看，日报周报有据可查。'}</p></div>
      <div className="wb-outcomes">
        <article>{demo ? <ReportOutcomeIcon/> : <DescriptionOutlined/>}<div><h3>今日日报{demo && ' · 草稿已更新'}</h3><p>{demo ? '新增照片3张' : !currentProject ? '未选择项目' : loading ? '正在读取' : errors.some(e => e.startsWith('日报')) ? '日报未成功加载' : `已读取 ${todayLogs.length} 份 · ${date}`}</p>{demo && <span className="wb-amber">2项信息待补充</span>}<Button onClick={() => edit(todayLogs[0])}>核对日报 →</Button></div></article>
        <article>{demo ? <ReportOutcomeIcon weekly/> : <FactCheckOutlined/>}<div><h3>本周周报{demo && ' · 持续汇总'}</h3><p>{demo ? '已纳入2份已确认日报' : weeklyCount === null ? '请进入报告页查看' : '项目已保存 ' + weeklyCount + ' 份周报'}</p>{demo && <small className="wb-week-note">本日日报确认后可纳入</small>}<Button onClick={report}>查看汇总 →</Button></div></article>
      </div>
    </header>
    <div className="wb-sync"><CheckCircleOutlined/><span>{demo ? '手机资料已同步 · 新增照片3张 · 日报草稿已更新 09:26（模拟）' : !currentProject ? '选择项目后查看所属日报与现场资料' : loading ? '正在读取项目资料…' : errors.length ? '部分资料未成功加载，请重试' : `项目资料已读取 · 最近刷新 ${updated}`}</span><button onClick={() => setReload(v => v + 1)} disabled={(!demo && !currentProject) || loading}>刷新资料</button><button onClick={() => wait('手机实时同步与自动生成执行记录')}>执行详情⌄</button></div>
    {errors.length > 0 && <Alert severity="error" action={<Button onClick={() => setReload(v => v + 1)}>重试</Button>}>{errors.join('；')}</Alert>}
    <div className="wb-columns">
      <section className={`wb-panel wb-report ${tab === 'weekly' ? 'wb-weekly-report' : ''}`}>
        <nav className="wb-tabs" aria-label="报告类型"><button aria-selected={tab === 'daily'} onClick={() => setTab('daily')}>今日日报</button><button aria-selected={tab === 'weekly'} onClick={() => setTab('weekly')}>本周周报</button></nav>
        {tab === 'weekly' ? <WeeklyReportPanel demo={demo} projectName={projectName} date={date} canReport={canReport} onDaily={() => setTab('daily')} onReport={() => go('/project-control/reports')} /> : <><div className="wb-report-body">
          <div className="wb-report-title"><div><h2>{'施工日报'}</h2><p>{projectName} · {demo ? '2026年10月6日' : selected?.date || date}</p></div><div className="wb-tags"><span>{demo && tab === 'daily' ? (demoSubmitted ? '模拟 · 待复核' : 'AI草稿 · 待复核') : selected && tab === 'daily' ? DAILY_LOG_STATUS_LABELS[selected.status] : '尚无记录'}</span>{selected && tab === 'daily' && <><button className="wb-version" onClick={() => edit(selected)} aria-label="查看日报版本">第{selected.revision_number || selected.version}版 <span>⌄</span></button>{demo && <span className="wb-source-count"><WorkbenchIcon name="photo"/> 照片8 <WorkbenchIcon name="microphone"/> 语音2 <WorkbenchIcon name="note"/> 现场备注1</span>}<button onClick={() => void showSources(selected)}>查看来源</button></>}</div></div>
          {loading || (!demo && projectLoading) ? <Skeleton variant="rounded" height={270}/> : <>
          <h3 className="wb-section-title">一、施工内容</h3>
          <div className="wb-table-scroll"><table><colgroup><col className="wb-col-number"/><col className="wb-col-task"/><col className="wb-col-record"/><col className="wb-col-quantity"/><col className="wb-col-source"/></colgroup><thead><tr><th className="wb-number">序号</th><th>施工任务</th><th>现场记录</th><th>数量与依据</th><th>来源</th></tr></thead><tbody>{rows.length ? rows.map((log,index) => <tr key={log.id}><td className="wb-number">{index+1}</td><td>{log.construction_part || log.workpoint_name || '分项待补充'}</td><td>{log.process || '工序待补充'}<small>{demo ? log.ai_generated ? 'AI提取' : '员工填写' : log.ai_generated ? 'AI生成记录，需核对' : '施工记录'}</small></td><td>{demo && log.id === 'demo-1' ? <label className="wb-quantity"><input aria-label="模拟填筑数量" placeholder="补充数量" value={demoQuantity} onChange={e => { setDemoQuantity(e.target.value); setDemoSubmitted(false) }}/><select aria-label="模拟工程量单位" value={demoUnit} onChange={e => { setDemoUnit(e.target.value); setDemoMatched(false); setDemoSubmitted(false) }}>{['m³','m²','m','t','kg','个','台','项'].map(unit => <option value={unit} key={unit}>{unit}</option>)}</select></label> : log.quantity_done == null ? <span className="wb-amber">{demo && log.id === 'demo-2' ? '待现场核对' : demo && log.id === 'demo-3' ? '未记录数量' : '数量待补充'}</span> : `${log.quantity_done} ${log.quantity_unit || '单位待补充'}`}<button onClick={() => edit(log)}>{demo ? '添加依据' : canEdit ? '核对 / 补充' : '查看依据'}</button></td><td><button onClick={() => void showSources(log)}>{demo && index === 1 ? <WorkbenchIcon name="microphone"/> : <WorkbenchIcon name="photo"/>} {demo ? `[${index+1}]` : log.image_count ?? '—'}</button></td></tr>) : <tr><td colSpan={5}><div className="wb-empty"><DescriptionOutlined/><h3>{currentProject ? '暂无施工日报' : '先选择或配置项目'}</h3><p>{currentProject ? '先在现场感知整理影像，再使用现有日报流程记录施工事实。' : '通过顶部选择项目；空环境请先在项目配置中建立项目与施工分项。'}</p>{!currentProject && canManage && <Button onClick={() => go('/settings/project')}>配置项目</Button>}<Button onClick={() => go('/images')}>查看现场资料</Button>{canEdit && <Button onClick={() => go('/daily-logs/new')}>新建日报</Button>}</div></td></tr>}</tbody></table></div>
          <div className="wb-fact wb-resources"><h3>二、人员与机械</h3><div className="wb-resources-body">
            {demo && <p className="wb-resource-observation"><span>影像观察 · 模拟</span>可见挖掘机、运输车辆；不代表全天投入数量。</p>}
            <div className="wb-resource-fields"><label><span>现场人数（人）</span>{demo ? <input type="number" min="0" step="1" aria-label="模拟现场人数" placeholder="待人工补充" value={demoPersonnel} onChange={e => { setDemoPersonnel(e.target.value); setDemoSubmitted(false) }}/> : <span>{selected?.personnel_count == null ? '未记录人数' : `${selected.personnel_count} 人`}{selected?.personnel ? ` · ${selected.personnel}` : ''}</span>}</label><label><span>实际机械投入</span>{demo ? <input aria-label="模拟机械投入" placeholder="填写设备及台数" value={demoMachinery} onChange={e => { setDemoMachinery(e.target.value); setDemoSubmitted(false) }}/> : <span>{selected?.machinery || '未记录机械投入'}</span>}</label></div>
          </div><div className="wb-resource-actions"><button onClick={() => void showSources(selected)}><WorkbenchIcon name="photo"/> 查看来源</button>{!demo && canEdit && <button onClick={() => selected ? go(`/daily-logs/${selected.id}?focus_field=personnel&from=%2Fdashboard`) : edit()}>核对投入</button>}</div></div>
          <div className="wb-fact"><h3>三、明日安排</h3><div>{demo ? <input className="wb-plan-input" aria-label="模拟明日安排" placeholder="请写或口述明日施工安排…" value={demoPlan} onChange={e => { setDemoPlan(e.target.value); setDemoSubmitted(false) }}/> : selected?.next_day_plan || '尚未记录明日安排。'}</div><button className={demo ? 'wb-mic-button' : undefined} onClick={() => demo ? wait('语音补充明日安排') : edit(selected)} aria-label={demo ? '语音补充明日安排' : undefined}>{demo ? <MicNoneOutlined/> : canEdit ? '核对 / 补充' : '查看记录'}</button></div>
          <div className="wb-legend"><span>AI提取</span> 建议需核对 <span>人工记录</span> 来源可查看 <span>独立审批</span> 沿用原审批流程</div>
          </>}
        </div>
        <footer className="wb-report-footer"><span><CheckCircleOutlined/> {demo ? '模拟草稿 · 未提交审批 · 最后更新 09:26' : '数据来自当前项目 · 操作保留原流程'}</span><Button variant="outlined" onClick={() => demo ? saveDemo() : edit(selected)}>{demo ? '保存修改' : '全部日报'}</Button><Button variant="contained" startIcon={<WorkbenchIcon name="send"/>} onClick={submit}>{demo ? '提交复核' : canEdit ? '编辑 / 提交复核' : '查看日报'}</Button></footer></>}
      </section>
      <aside className="wb-side">
        <section className="wb-panel"><div className="wb-panel-heading"><h3>待我处理 <span>{(!demo && !currentProject) || loading || errors.some(e => e.startsWith('日报')) ? '—' : todo.length}</span></h3><button onClick={() => go(canManage ? '/review' : '/daily-logs')}>查看全部 →</button></div>{todo.length ? todo.map(log => <article className="wb-task" key={log.id}><ErrorRounded/><div><h4>{demo ? demoTasks[demoLogs.findIndex(item => item.id === log.id)].title : log.construction_part || log.workpoint_name || '施工记录'}</h4><p>{demo ? demoTasks[demoLogs.findIndex(item => item.id === log.id)].note : `${log.date} · ${DAILY_LOG_STATUS_LABELS[log.status]}`}</p></div><button onClick={() => demo ? locate(log, ['quantity_done','work_task_id','next_day_plan'][demoLogs.findIndex(item => item.id === log.id)]) : log.quantity_done == null ? locate(log,'quantity_done') : !log.work_task_id ? locate(log,'work_task_id') : !log.next_day_plan ? locate(log,'next_day_plan') : edit(log)}>{demo ? ['定位字段','确认匹配','补充'][demoLogs.findIndex(item => item.id === log.id)] : '打开记录'}</button></article>) : <div className="wb-side-empty">{loading ? '正在读取待办…' : '当前没有可显示的日报待办'}</div>}</section>
        <section className="wb-panel"><div className="wb-panel-heading"><h3>本次同步资料</h3><button onClick={() => go('/images')}>查看全部 →</button></div><div className="wb-photos">{demo && [0,1,2].map(index => <button key={index} onClick={() => void showSources(selected)} aria-label={`模拟施工图片${index+1}`}><div className={`wb-demo-photo wb-cell-${index}`}/></button>)}{photos.map(photo => <button key={photo.id} onClick={() => go(`/images?focus=${encodeURIComponent(photo.id)}&from=%2Fdashboard`)} aria-label={`查看${photo.original_filename || '现场影像'}`}><AuthImage imageId={photo.id} kind="thumbnail" alt={photo.original_filename || '现场影像'} errorFallback={<span>原件不可用</span>}/></button>)}</div><div className="wb-photo-footer"><p className="wb-photo-note">{demo ? <>张工 · 手机上传 · 09:24<br/>已关联K15路基，日报字段已更新</> : photos.length ? '已上传资料；关联及来源核对请进入影像中心。' : '暂无上传资料，手机与电脑采集共用项目影像。'}</p><Button onClick={() => go('/images')}>对照新增资料</Button></div></section>
      </aside>
    </div>
    <section className="wb-panel wb-analysis"><h3>需要关注的分析</h3><div>
      <article><h4>安质研判</h4>{demo ? <div className="wb-analysis-photo wb-demo-photo wb-cell-3"/> : <FactCheckOutlined/>}<div className="wb-analysis-copy"><span className="wb-amber">{demo ? '疑似防护缺项 · 待现场核查' : '专项安全分析 · 待添加'}</span><p>{demo ? <>位置：K2+300 附近<br/>来源：影像 IMG_3281<br/>发现时间：2026-10-06 09:14</> : '现场问题、证据核查与整改处置'}</p></div><Button onClick={() => user?.role === 'documenter' ? wait('安质问题办理') : go('/issues')}>查看依据</Button></article>
      <article><h4>进度洞察</h4>{demo ? <div className="wb-analysis-photo wb-demo-photo wb-cell-4"/> : <TimelineOutlined/>}<div className="wb-analysis-copy"><span className="wb-amber">{demo ? 'P6任务已关联，批量实绩待补' : '计划与批准实绩对照'}</span><p>{demo ? <>当前不计算完成率<br/>关联任务：箱涵安装<br/>计划时间：2026-10-01 ~ 2026-10-15</> : '缺少依据时不计算完成率'}</p></div><Button onClick={() => canManage ? go('/project-control/plan/p6') : wait('当前岗位的P6分析入口')}>核对任务</Button></article>
    </div></section>
    <details className="wb-runtime"><summary>来源与运行记录 <span className="wb-runtime-caption">交融调用、资料版本与修改记录可查看</span><span className="wb-runtime-right">来源可追查 · 审批不自动执行</span></summary><p>日报版本、影像来源与独立审批沿用现有页面。手机实时推送、后台定时成稿和统一Agent执行记录待添加。</p><Button onClick={() => void showSources(selected)}>日报来源与版本</Button>{user?.role === 'admin' && <Button onClick={() => go('/settings/ai-model')}>模型配置</Button>}</details>
    <button className="wb-assistant" onClick={() => wait('项目助理指令入口')}><AutoAwesomeOutlined/> 让项目助理处理一项工作… <span><AttachFileOutlined/><WorkbenchIcon name="send"/></span></button>
    <Dialog open={sourceOpen} fullWidth maxWidth="md" onClose={() => { sourceRequest.current += 1; setSourceOpen(false) }}><DialogTitle>日报来源与证据{demo && ' · 模拟展示'}</DialogTitle><DialogContent>
      {demo ? <Stack spacing={2}><Alert severity="info">以下为AI生成图片和模拟来源，不作为真实工程证据。</Alert><div className="wb-photos">{[0,1,2].map(index => <div key={index} className={`wb-demo-photo wb-cell-${index}`} style={{height:160,flex:1}}/>)}</div><Typography>第3版 · K15路基填筑 · 2026-10-06</Typography><Typography>模拟数量：{demoQuantity || '待补充'} {demoUnit}；明日安排：{demoPlan || '待补充'}；现场人数：{demoPersonnel || '待补充'}；机械投入：{demoMachinery || '待补充'}；任务匹配：{demoMatched ? '已确认（模拟）' : '待确认'}。</Typography></Stack> : sourceError ? <Alert severity="error" action={<Button onClick={() => void showSources(sourceTarget)}>重试读取</Button>}>{sourceError}</Alert> : !sourceLog ? <Skeleton height={160}/> : <Stack spacing={2}><Typography>{sourceLog.construction_part || sourceLog.workpoint_name} · {sourceLog.date} · 第{sourceLog.revision_number || sourceLog.version}版</Typography><Alert severity="info">当前绑定影像和固定AI观察用于核对；当前内容不替代历史发布快照。</Alert>{sourceLog.images.length ? sourceLog.images.map(photo => <Button key={photo.id} onClick={() => go(`/images?focus=${encodeURIComponent(photo.id)}&from=%2Fdashboard`)}>{photo.original_filename || '现场影像'} · 查看原件与观察</Button>) : <Typography>暂无绑定影像，不能据此推断已有证据。</Typography>}<Button onClick={() => edit(sourceLog)}>打开日报核对与版本记录</Button></Stack>}
    </DialogContent><DialogActions><Button onClick={() => { sourceRequest.current += 1; setSourceOpen(false) }}>关闭来源</Button></DialogActions></Dialog>
    <Dialog open={!!pending} onClose={() => setPending('')}><DialogTitle>功能说明</DialogTitle><DialogContent>{pending}</DialogContent><DialogActions>{pending.startsWith('模拟任务匹配') && <Button onClick={() => { setDemoMatched(true); setPending('资料已匹配K15路基填筑（模拟），未修改真实任务。') }}>确认K15路基填筑</Button>}<Button onClick={() => setPending('')}>知道了</Button></DialogActions></Dialog>
  </div>
}
