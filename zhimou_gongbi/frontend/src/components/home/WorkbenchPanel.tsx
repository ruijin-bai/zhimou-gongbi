import React, { useCallback, useEffect, useRef, useState } from 'react'
import { Alert, Box, Button, CircularProgress, Paper, Stack, TextField, Typography } from '@mui/material'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { workbenchApi, type WorkbenchModules, type WorkbenchSection, type WorkbenchResult, type ValueTotal, type WorkItem } from '../../api/workbench'
import { useAuth } from '../../hooks/useAuth'
import { useProject } from '../../store/ProjectContext'
import { useUIContext } from '../../store/UIContext'
import { sameFactCutoff } from '../../utils/taskEvidenceContext'
import { withReturnContext } from '../../utils/returnContext'
import type { HomeView } from './GreetingBar'
import CaptureQueues from './CaptureQueues'
import CaptureClueQueue from './CaptureClueQueue'
import ReturnToContext from '../common/ReturnToContext'
import ManagementAIPanel from './ManagementAIPanel'

const titles: Record<WorkbenchSection, string> = { summary: '产值概况', progress: '物理进度', attention: '重点事项', todos: '岗位待办', configuration: '后台配置缺口', reports: '近期报告', association: '后台待关联' }
const pct = (value: string) => value.includes('.') ? value.replace(/0+$/, '').replace(/\.$/, '') : value
const datePattern = /^\d{4}-\d{2}-\d{2}$/
const WorkbenchPanel: React.FC<{ view: HomeView }> = ({ view }) => {
  const { user, token, canCreateRecords, canReview, canEditReports } = useAuth(), { currentProject, projectKey } = useProject()
  const [params, setParams] = useSearchParams(), navigate = useNavigate(), { requestNavigation } = useUIContext()
  const projectId = currentProject?.id
  const asOf = params.get('as_of') || '', cutoff = params.get('fact_cutoff') || ''
  const [dayInput, setDayInput] = useState(asOf), [cutoffInput, setCutoffInput] = useState(cutoff)
  const scope = `${user?.id}:${user?.role}:${token}:${projectId}:${projectKey}:${asOf}:${cutoff}`
  const scopeRef = useRef(scope); scopeRef.current = scope
  const requests = useRef<Record<string, number>>({}), serial = useRef(0)
  const [snapshot, setSnapshot] = useState<{ scope: string; result: WorkbenchResult } | null>(null)
  const [pending, setPending] = useState<{ scope: string; sections: string[] }>({ scope: '', sections: [] })
  const [queryError, setQueryError] = useState(''), [now, setNow] = useState(Date.now())
  const [explainIssue, setExplainIssue] = useState<{ scope: string; id: string; title: string; href: string } | null>(null)
  const current = snapshot?.scope === scope ? snapshot.result : null
  const modules = current?.modules || {}, loading = pending.scope === scope ? pending.sections : []
  const from = `/dashboard?${params}`
  const go = (target: string, preserveDates = true) => {
    const url = new URL(target, location.origin)
    if (preserveDates && current) { url.searchParams.set('as_of', current.as_of); if (current.fact_cutoff) url.searchParams.set('fact_cutoff', current.fact_cutoff) }
    requestNavigation(() => navigate(withReturnContext(`${url.pathname}${url.search}`, from)))
  }
  const load = useCallback(async (section?: WorkbenchSection) => {
    if (!projectId) return
    const id = ++serial.current, key = section || 'all'; requests.current[key] = id
    if (!section) requests.current = { all: id }
    const allId = requests.current.all
    setPending(old => ({ scope, sections: [...new Set([...(old.scope === scope ? old.sections : []), key])] }))
    try {
      const { data } = await workbenchApi.get(projectId, asOf, cutoff, section)
      if (scopeRef.current !== scope || requests.current[key] !== id || (section && requests.current.all !== allId)) return
      if (data.project_id !== projectId || data.role !== user?.role || (asOf && data.as_of !== asOf) || !sameFactCutoff(data.fact_cutoff, cutoff)) throw new Error('工作台结果与当前项目、岗位或截点不一致')
      setSnapshot(old => ({ scope, result: { ...data, modules: { ...(section && old?.scope === scope ? old.result.modules : {}), ...data.modules } } }))
      if (!asOf) setDayInput(data.as_of)
    } catch (e) {
      if (scopeRef.current !== scope || requests.current[key] !== id || (section && requests.current.all !== allId)) return
      const message = e instanceof Error ? e.message : '工作台读取失败'
      const failed: WorkbenchModules = {}
      for (const name of section ? [section] : ['summary', 'progress', 'attention', 'todos', 'configuration', 'reports'] as WorkbenchSection[]) failed[name] = { state: 'failed', data: null, error: message }
      setSnapshot(old => ({ scope, result: { ...(old?.scope === scope ? old.result : { project_id: projectId, role: user?.role || '', as_of: asOf, fact_cutoff: cutoff || null, read_at: '', timezone: null, timezone_state: 'unknown', data_environment: '' }), modules: { ...(section && old?.scope === scope ? old.result.modules : {}), ...failed } } }))
    } finally {
      if (scopeRef.current === scope && requests.current[key] === id) setPending(old => ({ scope, sections: (old.scope === scope ? old.sections : []).filter(name => name !== key) }))
    }
  }, [scope, projectId, asOf, cutoff, user?.role])
  useEffect(() => { setSnapshot(null); setQueryError(''); setDayInput(asOf); setCutoffInput(cutoff); void load(); return () => { requests.current = {} } }, [load])
  useEffect(() => { const timer = setInterval(() => setNow(Date.now()), 30000); return () => clearInterval(timer) }, [])
  const query = () => {
    if (dayInput && !datePattern.test(dayInput)) { setQueryError('发生截点须为有效日期'); return }
    if (cutoffInput && (!Number.isFinite(Date.parse(cutoffInput)) || !/(Z|[+-]\d{2}:\d{2})$/.test(cutoffInput))) { setQueryError('事实截点须含时区，例如 2026-10-05T09:00:00Z'); return }
    setQueryError(''); const next = new URLSearchParams(params)
    if (dayInput) next.set('as_of', dayInput); else next.delete('as_of')
    if (cutoffInput) next.set('fact_cutoff', cutoffInput); else next.delete('fact_cutoff')
    if (next.toString() === params.toString()) void load(); else setParams(next)
  }
  const panel = (section: WorkbenchSection, children: React.ReactNode) => <Paper variant="outlined" sx={{ p: 2, minWidth: 0 }} data-testid={`workbench-${section}`}>
    <Stack direction="row" alignItems="center" gap={1} flexWrap="wrap"><Typography component="h2" variant="h6" sx={{ flex: 1 }}>{titles[section]}</Typography><Button size="small" disabled={loading.includes(section) || loading.includes('all')} onClick={() => load(section)}>重试{titles[section]}</Button></Stack>
    {loading.includes(section) || loading.includes('all') ? <Stack direction="row" gap={1} alignItems="center"><CircularProgress size={18} /><Typography variant="body2">正在读取…</Typography></Stack> : modules[section]?.state === 'failed' ? <Alert severity="warning">{modules[section]?.error || '当前数据未知，请重试'}</Alert> : !modules[section]?.data ? <Typography color="text.secondary">数据尚未读取</Typography> : children}
    {modules[section]?.read_at && <Typography variant="caption" color="text.secondary">读取 {modules[section]?.read_at}{now - Date.parse(modules[section]?.read_at || '') > 300000 ? ' · 数据已超过5分钟，请刷新核对' : ''}</Typography>}
  </Paper>
  const amounts = (values: ValueTotal[] | undefined, label: string, testId: string) => <Box sx={{ flex: 1, minWidth: 150 }}><Typography variant="caption" color="text.secondary">{label}</Typography><Box data-testid={testId}>{values?.length ? values.map((value, i) => <Box key={`${value.currency}-${i}`}><Typography fontWeight={700}>{value.amount == null ? '— 金额待核' : value.amount} {value.currency || '币种待核'}</Typography>{value.amount == null && value.known_subtotal != null && <Typography variant="caption">已知部分 {value.known_subtotal}；缺价 {value.missing_amount_records} 条</Typography>}</Box>) : <Typography fontWeight={700}>— 尚无已核定金额</Typography>}</Box></Box>
  const workRows = (items: WorkItem[] | undefined, empty: string) => items?.length ? items.map(item => <Box key={`${item.kind}:${item.id}`} sx={{ py: 1, borderBottom: 1, borderColor: 'divider', overflowWrap: 'anywhere' }}>
    <Typography fontWeight={600}>{item.title}</Typography><Typography variant="body2" color="text.secondary">{[item.reason, item.occurrence_date, item.owner_name ? `责任人：${item.owner_name}` : item.kind === 'issue' ? '责任待安排' : '', item.deadline ? `期限 ${item.deadline}` : ''].filter(Boolean).join(' · ')}</Typography>
    <Button size="small" onClick={() => go(item.href)}>{item.next_action}</Button>
    {canReview && item.kind === 'issue' && <Button size="small" onClick={() => setExplainIssue({ scope, id: item.id, title: item.title, href: item.href })}>解释此事项</Button>}
  </Box>) : <Typography sx={{ py: 1 }} color="text.secondary">{empty}</Typography>
  const summary = modules.summary?.data, progress = modules.progress?.data, attention = modules.attention?.data, todos = modules.todos?.data, config = modules.configuration?.data, reports = modules.reports?.data
  const viewer = user?.role === 'viewer', documenter = user?.role === 'documenter', manager = user?.role === 'manager' || user?.role === 'admin'
  const queue = params.get('queue')
  const stale = current?.read_at && now - Date.parse(current.read_at) > 300000
  return <Stack gap={2}>
    <ReturnToContext />
    <Paper variant="outlined" sx={{ p: 1.5 }}><Stack direction="row" gap={1} flexWrap="wrap" alignItems="center">
      <TextField label="工作台发生截点" type="date" value={dayInput} onChange={e => setDayInput(e.target.value)} size="small" InputLabelProps={{ shrink: true }} sx={{ width: 180 }} />
      <TextField label="事实截点（可选，含时区）" placeholder="2026-10-05T09:00:00Z" value={cutoffInput} onChange={e => setCutoffInput(e.target.value)} size="small" sx={{ width: { xs: '100%', sm: 270 } }} />
      <Button variant="outlined" onClick={query}>查询工作台</Button><Button disabled={loading.includes('all')} onClick={() => load()}>刷新全部</Button>
      {canCreateRecords && <Button variant="contained" onClick={() => requestNavigation(() => navigate('/daily-logs/new'))}>快速填报</Button>}
      {canReview && <Button onClick={() => setParams(new URLSearchParams({ ...Object.fromEntries(params), queue: 'association' }))}>后台待关联</Button>}
      {canReview && <Button onClick={() => setParams(new URLSearchParams({ ...Object.fromEntries(params), queue: 'clues' }))}>文字线索待处理</Button>}
      {!viewer && !documenter && <Button onClick={() => setParams(new URLSearchParams({ ...Object.fromEntries(params), queue: 'my-records' }))}>我的已受理记录</Button>}
    </Stack>{queryError && <Alert severity="error">{queryError}</Alert>}
      <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>发生截点 {current?.as_of || '待读取'} · 事实截点 {current?.fact_cutoff || '当前已发布事实'} · {current?.timezone || '项目时区未配置，默认UTC，可更正日期'} · {current?.data_environment === 'isolated' ? '隔离软件验收环境' : current?.data_environment === 'demo' ? '演示环境' : current?.data_environment === 'production' ? '业务环境' : '环境待核'} · 读取时间 {current?.read_at || '尚未读取'}</Typography>
      {stale && <Alert severity="info">所示数据已超过5分钟，请刷新后办理。已保存来源截点保持原值。</Alert>}
    </Paper>
    {queue && <Box><Button onClick={() => requestNavigation(() => { const next = new URLSearchParams(params); next.delete('queue'); next.delete('record_id'); setParams(next) })}>收起办理队列</Button>{queue === 'clues' && canCreateRecords ? <CaptureClueQueue key={scope + queue} /> : queue === 'association' && canReview ? <CaptureQueues key={scope + queue} association /> : queue === 'my-records' && !viewer && !documenter ? <CaptureQueues key={scope + queue} association={false} /> : <Alert severity="info">当前岗位没有此办理入口</Alert>}</Box>}
    {view === 'field' && !viewer && panel('todos', workRows(todos?.items, '当前没有个人待办，可以继续填报'))}
    {panel('summary', <><Typography variant="body2" color="text.secondary">已批准内部产值，按币种分别列示。工程量、成本、支付和业主认证另按各自记录处理。</Typography><Stack direction="row" gap={2} flexWrap="wrap" sx={{ mt: 1.5 }}>
      {amounts(summary?.approved_week_increment, summary?.period_label || '本周批准新增', 'workbench-week-value')}
      {amounts(summary?.annual_value, `${summary?.annual_year || '本年'}年度完成`, 'workbench-year-value')}
      {amounts(summary?.cumulative_value, '项目开累', 'workbench-cumulative-value')}
    </Stack>{summary?.opening_cutoff && <Typography variant="caption">期初截至 {summary.opening_cutoff}；仅累加截点后净增量，历史明细不重复累计。</Typography>}
      {!!summary?.week_entries_without_price && <Typography variant="body2">本周有 {summary.week_entries_without_price} 条价格未核定记录，不能把已知部分当作完整产值。</Typography>}
      <Button size="small" onClick={() => go('/project-control/ledger?view=tasks')}>查看批准账本</Button></>)}
    {current?.read_at && projectId && <ManagementAIPanel selection={{ project_id: projectId, as_of: current.as_of, fact_cutoff: current.fact_cutoff || current.read_at, issue_id: explainIssue?.scope === scope ? explainIssue.id : null }} title={explainIssue?.scope === scope ? explainIssue.title : '项目产值与物理进度概况'} returnTo={from} exactCutoff={!!cutoff} onClear={explainIssue?.scope === scope ? () => setExplainIssue(null) : undefined} onOpenSource={explainIssue?.scope === scope ? () => go(explainIssue.href) : undefined} />}
    <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', lg: '1fr 1fr' }, gap: 2 }}>
      {panel('attention', <>{workRows(attention?.items, '当前队列无事项；不等同于现场安全')}<Typography variant="caption" color="text.secondary">当前办理状态 · 共 {attention?.total ?? '—'} 项</Typography><Button size="small" onClick={() => go('/issues')}>查看现场整改</Button></>)}
      {view !== 'field' && !viewer && !documenter ? panel('todos', workRows(todos?.items, '当前没有需本岗位办理的记录')) : null}
      {panel('progress', <><Stack direction="row" gap={2} flexWrap="wrap"><Box><Typography variant="caption">实绩进度</Typography><Typography data-testid="workbench-physical" fontWeight={700}>{progress?.actual_percent == null ? '— 缺少完整依据' : `${pct(progress.actual_percent)}%`}</Typography></Box><Box><Typography variant="caption">同日期计划</Typography><Typography>{progress?.planned_percent == null ? '— 无权威计划点' : `${pct(progress.planned_percent)}%`}</Typography></Box><Box><Typography variant="caption">同日期偏差</Typography><Typography>{progress?.gap_pp == null ? '—' : `${pct(progress.gap_pp)}个百分点`}</Typography></Box></Stack>{progress?.comparison_as_of && <Typography variant="caption">比较日期 {progress.comparison_as_of} · 比较实绩 {progress.comparison_actual_percent ?? '—'}%</Typography>}{progress?.known_subscope_percent != null && progress.actual_percent == null && <Typography variant="body2">已知部分 {progress.known_subscope_percent}% · 权重覆盖 {progress.coverage_percent ?? '—'}%，不冒充全项目进度</Typography>}<Typography variant="body2" color="text.secondary">{progress?.basis ? `基准 ${progress.basis.baseline_ref} · 版本 ${progress.basis.version_number}` : '尚未确认物理进度基准；产值和报告仍可处理。'}</Typography><Button size="small" onClick={() => go('/project-control/plan?view=physical')}>查看物理进度依据</Button></>)}
    </Box>
    {manager && panel('configuration', <>{config?.items?.length ? config.items.map(item => <Box key={item.task_id} sx={{ py: 1, borderBottom: 1, borderColor: 'divider' }}><Typography fontWeight={600}>{item.title}</Typography><Typography variant="body2" color="text.secondary">{item.gaps.join('；')}</Typography><Button size="small" onClick={() => go(item.href)}>{item.next_action}</Button></Box>) : <Typography variant="body2">当前扫描没有待配置项</Typography>}<Typography variant="caption">开放任务 {config?.active_task_count ?? '—'} · 存在缺口 {config?.gap_task_count ?? '—'}{config?.coverage_state === 'partial_scan' ? `；只扫描前1000个，已知缺口 ${config.known_gap_task_count ?? '—'}` : ''} · 缺P6关联或物理进度目标不阻断产值</Typography></>)}
    {panel('reports', <>{reports?.items?.length ? reports.items.map(report => <Box key={report.id} sx={{ py: 1, borderBottom: 1, borderColor: 'divider' }}><Typography>{report.kind === 'monthly' ? '月报' : '周报'} · 修订 {report.revision} · {report.status === 'submitted' ? '已提交冻结' : '草稿'}</Typography><Typography variant="caption">{report.created_at}</Typography><Button size="small" onClick={() => go(report.href, false)}>{report.next_action}</Button></Box>) : <Typography variant="body2">{viewer || documenter ? '当前没有已提交报告' : '当前没有报告'}</Typography>}{canEditReports && reports?.can_generate && <Button size="small" onClick={() => go('/project-control/reports')}>编制产值周月报</Button>}</>)}
  </Stack>
}
export default WorkbenchPanel
