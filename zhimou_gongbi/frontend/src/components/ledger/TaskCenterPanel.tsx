/**
 * TaskCenterPanel —— 以任务为中心的工作页（T14）
 *
 * ## 为什么按"任务"而不是按"表"
 * 现场的问题是"这个部位这道工序今天干到哪了、有什么证据、还差什么、谁在卡我"。
 * 而这些答案原本散在四处：计划在 P6 页、实绩在台账、证据在影像页、待办在异常看板。
 * 一屏之内看不到，就只能靠人在四个页面之间来回拼。
 *
 * ## 三条口径约束（都来自前面任务）
 * - **不补零**：没有实绩就显示"—"并说明原因（`data_gaps`），不显示 0；
 * - **跨单位不相加**：实绩按计量项与单位分行列出，不给一个假的总数；
 * - **未知值可见**：目标量/证据缺失都显式标出，而不是留白让人猜。
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Alert, Box, Button, Chip, CircularProgress, Paper, Stack, TextField, Typography, Dialog, DialogTitle, DialogContent, DialogActions, Accordion, AccordionSummary, AccordionDetails,
} from '@mui/material'
import RefreshIcon from '@mui/icons-material/Refresh'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { factLedgerApi, type ConstructionTask, type TaskActualGroup, type TaskCenterItem, type TaskTodo } from '../../api/factLedger'
import { useProject } from '../../store/ProjectContext'
import { useAuth } from '../../hooks/useAuth'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { ledgerSourceLabel } from '../../utils/ledgerLabels'
import { today } from '../../utils/dateUtils'
import TaskConfigDialog from './TaskConfigDialog'
import TaskFactSources from './TaskFactSources'
import { readTaskEvidenceContext, sameFactCutoff, taskSourceReturnLink } from '../../utils/taskEvidenceContext'
import { withReturnContext } from '../../utils/returnContext'
import { useUIContext } from '../../store/UIContext'
import ReturnToContext from '../common/ReturnToContext'
import TaskEvidenceChain from './TaskEvidenceChain'
import { taskNextAction, taskTodoStatusLabel, type EvidenceStageId } from '../../utils/taskEvidencePresentation'
import { colors } from '../../theme/tokens'

const errText = (e: unknown, fallback: string): string => {
  const anyE = e as { response?: { data?: { message?: string } }; message?: string }
  return anyE?.response?.data?.message || anyE?.message || fallback
}

const num = (value: number | null | undefined, unit: string | null = ''): string =>
  value === null || value === undefined ? '—' : `${value} ${unit || '· 单位待核'}`

const TaskCenterPanel: React.FC<{ asOf?: string }> = ({ asOf }) => {
  const { currentProject, projectKey } = useProject()
  const { user, token, canCreateRecords } = useAuth()
  const navigate = useNavigate()
  const { requestNavigation } = useUIContext()
  const [params] = useSearchParams()
  const context = readTaskEvidenceContext(params)
  const projectId = currentProject?.id
  const canManage = user?.role === 'admin' || user?.role === 'manager'
  const canViewPlan = canManage || user?.role === 'project_manager'
  const [occurrenceDate, setOccurrenceDate] = useState(asOf || (!context.fixed ? params.get('as_of') || '' : ''))
  const [editableCutoff, setFactCutoff] = useState(!context.fixed ? params.get('fact_cutoff') || '' : '')
  const [includeClosed, setIncludeClosed] = useState(!context.fixed && params.get('include_closed') === 'true')
  const factCutoff = context.fixed ? context.factCutoff : editableCutoff
  const effectiveAsOf = context.fixed ? context.asOf : asOf || occurrenceDate
  const contextError = context.error || (context.fixed && context.projectId !== projectId ? '来源研判属于另一项目，请切回来源项目或返回来源工作区；不读取当前项目的替代实绩。' : '')
  const targets = context.fixed ? context.ids.join('|') : ''
  const scope = `${user?.id || ''}:${user?.role || ''}:${token || ''}:${projectId || ''}:${projectKey}:${effectiveAsOf}:${factCutoff}:${targets}:${contextError}:${includeClosed}`
  const scopeRef = useRef(scope)
  scopeRef.current = scope
  const request = useRef(0)

  const [items, setItems] = useState<TaskCenterItem[]>([])
  const [notes, setNotes] = useState<string[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [onlyGaps, setOnlyGaps] = useState(false)
  const [query, setQuery] = useState('')
  const [stageFilter, setStageFilter] = useState<EvidenceStageId | 'all'>('all')
  const [selected, setSelected] = useState<TaskCenterItem | null>(null)
  const [sourceOffset, setSourceOffset] = useState(0)
  const [loadedScope, setLoadedScope] = useState('')
  const [tasks, setTasks] = useState<ConstructionTask[]>([])
  const [config, setConfig] = useState<{ task?: ConstructionTask; edit?: boolean; scope: string } | null>(null)
  const sections = useRef<Partial<Record<EvidenceStageId, HTMLDivElement | null>>>({})
  const plansFor = (item: TaskCenterItem) => item.plans ?? tasks.find(task => task.id === item.work_task_id)?.plans ?? []

  const load = useCallback(async () => {
    const token = ++request.current
    if (!projectId || contextError) { setItems([]); setTasks([]); setNotes([]); setLoading(false); setLoadedScope(scope); return }
    setLoading(true)
    setError('')
    setItems([]); setTasks([]); setSelected(null)
    try {
      const [res, configured] = await Promise.all([
        factLedgerApi.taskCenter({ project_id: projectId, as_of: effectiveAsOf || undefined, fact_cutoff: factCutoff || undefined, include_closed: context.fixed || includeClosed, work_task_id: context.fixed ? context.ids : undefined }),
        context.fixed ? Promise.resolve({ data: { items: [] as ConstructionTask[] } }) : factLedgerApi.listTasks({ project_id: projectId, include_closed: includeClosed }),
      ])
      if (token !== request.current || scopeRef.current !== scope) return
      if (res.data.project_id !== projectId || res.data.as_of !== (effectiveAsOf || null) || !sameFactCutoff(res.data.fact_cutoff, factCutoff) || res.data.items.some(item => item.project_id !== projectId || (context.fixed && !context.ids.includes(item.work_task_id)))) throw new Error('任务结果与当前项目、来源任务或截点不一致，请重新读取')
      setItems(res.data.items || [])
      setTasks(configured.data.items || [])
      setNotes(res.data.notes || [])
      const focus = params.get('focus_task_id') || (context.fixed && context.ids.length === 1 ? context.ids[0] : '')
      setSelected(res.data.items.find(item => item.work_task_id === focus) || null)
      setLoadedScope(scope)
    } catch (e) {
      if (token !== request.current || scopeRef.current !== scope) return
      setError(errText(e, '任务中心加载失败'))
      setItems([])
      setLoadedScope(scope)
    } finally {
      if (token === request.current && scopeRef.current === scope) setLoading(false)
    }
  }, [projectId, effectiveAsOf, factCutoff, scope, includeClosed, contextError, targets, params])

  useEffect(() => { load() }, [load, projectKey])
  useEffect(() => { setSelected(null); setConfig(null); setStageFilter('all'); return () => { request.current += 1 } }, [scope])

  const selectStage = (stage: EvidenceStageId) => {
    if (!selected) return
    if (stage === 'report') {
      const from = taskSourceReturnLink(params.toString(), selected.work_task_id, sourceOffset, { asOf: effectiveAsOf, factCutoff, includeClosed })
      const reportParams = new URLSearchParams({ date: effectiveAsOf || today() })
      requestNavigation(() => { setSelected(null); navigate(withReturnContext(`/project-control/reports?${reportParams}`, from)) })
      return
    }
    sections.current[stage]?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  const startRecord = (item: TaskCenterItem) => {
    if (!canCreateRecords || !projectId || item.project_id !== projectId || !item.workpoint_id || item.status !== 'open') return
    const recordParams = new URLSearchParams({ project_id: projectId, workpoint: item.workpoint_id, work_task_id: item.work_task_id, date: effectiveAsOf || today() })
    const from = taskSourceReturnLink(params.toString(), item.work_task_id, selected?.work_task_id === item.work_task_id ? sourceOffset : 0, { asOf: effectiveAsOf, factCutoff, includeClosed })
    requestNavigation(() => navigate(withReturnContext(`/daily-logs/new?${recordParams}`, from)))
  }

  const visible = useMemo(() => {
    let list = items
    if (stageFilter === 'plan') list = list.filter(item => !(item.plans ?? tasks.find(task => task.id === item.work_task_id)?.plans ?? []).length)
    if (stageFilter === 'evidence') list = list.filter(item => !item.evidence.has_evidence)
    if (stageFilter === 'actual') list = list.filter(item => !item.actuals.length)
    if (stageFilter === 'todo') list = list.filter(item => item.todos.length > 0)
    if (onlyGaps) list = list.filter((item) => item.data_gaps.length > 0 || item.todos.length > 0)
    const keyword = query.trim()
    if (keyword) {
      list = list.filter((item) =>
        (item.process_name || '').includes(keyword) ||
        item.process_code.includes(keyword) ||
        item.work_task_id.includes(keyword))
    }
    return list
  }, [items, tasks, stageFilter, onlyGaps, query])

  const selectedPlans = selected ? plansFor(selected) : []
  const nextAction = selected ? taskNextAction(selected, selectedPlans) : null
  const overview: { stage: EvidenceStageId | 'all'; label: string; count: number }[] = [
    { stage: 'all', label: '全部任务', count: items.length },
    { stage: 'plan', label: '待关联P6', count: items.filter(item => !plansFor(item).length).length },
    { stage: 'evidence', label: '缺影像引用', count: items.filter(item => !item.evidence.has_evidence).length },
    { stage: 'actual', label: '尚未入账', count: items.filter(item => !item.actuals.length).length },
    { stage: 'todo', label: '有关联待办', count: items.filter(item => item.todos.length > 0).length },
  ]

  if (contextError) return <Alert severity="warning">{contextError}</Alert>
  if ((loading || loadedScope !== scope) && !config) {
    return (
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, p: 4, color: '#5A6675' }}>
        <CircularProgress size={18} /> 正在加载任务中心…
      </Box>
    )
  }

  if (error && !config) {
    return (
      <Alert severity="error" action={<Button color="inherit" size="small" onClick={load}>重试</Button>}>
        {error}
      </Alert>
    )
  }

  if (!projectId) return <Alert severity="info">请先选择有权限的项目，再核对施工任务；尚未取得项目数据，不显示为零项。</Alert>

  return (
    <Box>
      {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
      {context.fixed && <Alert severity="info" sx={{ mb: 2 }}>正在核对来源研判的 {context.ids.length} 个关联施工任务；施工截至 {effectiveAsOf}，已知事实截至 {factCutoff} UTC。{context.ids.length > 1 ? '请逐项核对，多任务不默认选取一项。' : ''}{context.ids.some(id => !items.some(item => item.work_task_id === id)) ? '部分来源任务在当前截点不可用，不替换为其他任务。' : ''}</Alert>}
      <Paper variant="outlined" sx={{ mb: 2, overflow: 'hidden' }}>
        <Box sx={{ p: 1.5, bgcolor: colors.surfaceAlt }}>
          <Typography variant="subtitle1" fontWeight={700}>施工任务 · 履约证据与待办</Typography>
          <Typography variant="body2" color="text.secondary">同一任务核对计划、现场证据、批准量、处置与报告。</Typography>
        </Box>
        <Box sx={{ display: 'grid', gridTemplateColumns: { xs: 'repeat(3, minmax(0, 1fr))', md: 'repeat(5, minmax(0, 1fr))' } }} aria-label="任务关注事项筛选">
          {overview.map(stat => <Button key={stat.stage} onClick={() => setStageFilter(stat.stage)} aria-pressed={stageFilter === stat.stage}
            data-testid={`task-filter-${stat.stage}`} sx={{ p: 1.5, borderRadius: 0, border: '1px solid', borderColor: 'divider', justifyContent: 'space-between', gap: 1,
              bgcolor: stageFilter === stat.stage ? colors.infoBg : 'transparent' }}>
            <Typography variant="body2">{stat.label}</Typography><Typography variant="h6" fontWeight={700}>{stat.count}</Typography>
          </Button>)}
        </Box>
        <Typography variant="caption" color="text.secondary" sx={{ display: 'block', px: 1.5, py: 1 }}>任务计数可重叠；待办取当前状态，其余按事实截点核对。批准实绩非业主计量认证。</Typography>
      </Paper>
      <Paper variant="outlined" sx={{ p: 1.5, mb: 2 }}>
        <Stack direction="row" alignItems="center" gap={1.5} flexWrap="wrap">
          {canManage && !context.fixed && <Button size="small" variant="contained" disabled={!projectId} onClick={() => setConfig({ scope })}>创建施工任务</Button>}
          <TextField size="small" label="搜索工序或任务编号" value={query} onChange={(e) => setQuery(e.target.value)} sx={{ width: { xs: '100%', sm: 240 }, flexGrow: 1 }} />
          <Button size="small" variant={onlyGaps ? 'contained' : 'outlined'} onClick={() => setOnlyGaps((value) => !value)}>只看有缺口/待办</Button>
          {!context.fixed && <Button size="small" variant={includeClosed ? 'contained' : 'outlined'} onClick={() => setIncludeClosed(value => !value)}>包含已关闭任务</Button>}
          <Button size="small" startIcon={<RefreshIcon />} onClick={load}>刷新</Button>
        </Stack>
        <Accordion defaultExpanded={context.fixed} disableGutters elevation={0} sx={{ mt: 1, '&:before': { display: 'none' } }}>
          <AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="caption">核对历史截点{context.fixed ? ' · 来源研判已固定' : ''}</Typography></AccordionSummary>
          <AccordionDetails sx={{ px: 0 }}><Stack direction={{ xs: 'column', sm: 'row' }} gap={1.5}>
            <TextField size="small" type={factCutoff.length > 10 ? 'text' : 'date'} label="已知事实截至（UTC）" value={factCutoff} disabled={context.fixed} onChange={e => setFactCutoff(e.target.value)} InputLabelProps={{ shrink: true }} sx={{ width: { xs: '100%', sm: 280 } }} />
            <TextField size="small" type="date" label="施工实绩截至" value={effectiveAsOf} disabled={!!asOf || context.fixed} onChange={e => setOccurrenceDate(e.target.value)} InputLabelProps={{ shrink: true }} sx={{ width: { xs: '100%', sm: 180 } }} />
          </Stack></AccordionDetails>
        </Accordion>
      </Paper>
      <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap" sx={{ mb: 1 }}>
        <Typography variant="caption" color="text.secondary">当前显示 {visible.length} / {items.length} 项 · 施工截至 {effectiveAsOf || '不限'} · 已知事实截至 {factCutoff || '不限'}{factCutoff ? ' UTC' : ''}</Typography>
        {(stageFilter !== 'all' || onlyGaps || query) && <Button size="small" onClick={() => { setStageFilter('all'); setOnlyGaps(false); setQuery('') }}>清除列表筛选</Button>}
      </Stack>
      {visible.length === 0 && <Paper variant="outlined" sx={{ p: 5, textAlign: 'center', color: 'text.secondary' }}>{context.fixed && !items.length ? '来源任务在当前项目与截点未取得，不自动改查其他任务。' : items.length === 0 ? canManage ? '当前项目尚无施工任务，可先创建位置与工序，再关联 P6 作业。' : '当前项目尚无施工任务，请联系管理人员配置；旧日报仍可回查。' : '没有符合条件的任务'}</Paper>}
      <Stack spacing={1}>
        {visible.map((item) => <Paper key={item.work_task_id} variant="outlined" sx={{ p: 1.75 }} data-testid={`task-row-${item.work_task_id}`}>
          <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', lg: 'minmax(0, 1.1fr) minmax(0, 1fr) minmax(0, .8fr) auto' }, gap: 2, alignItems: 'center' }}>
            <Box sx={{ flex: 1, minWidth: 0 }}>
              <Typography variant="subtitle2">{item.process_name || item.process_code}</Typography>
              <Typography variant="caption" color="text.secondary">{item.process_code} · {ledgerSourceLabel(item.source_kind)} · {item.status === 'closed' ? '任务已关闭' : item.status === 'open' ? '任务进行中' : '状态待核'}</Typography>
              <Typography variant="body2" sx={{ mt: .5 }}>目标 {num(item.target_quantity, item.unit)}</Typography>
              <Typography variant="caption" color={plansFor(item).length ? 'text.secondary' : 'warning.dark'} display="block" sx={{ overflowWrap: 'anywhere' }}>P6：{plansFor(item).map(plan => `${plan.task_code}（分配 ${Math.round(plan.allocation_ratio * 10000) / 100}%）`).join('、') || '尚未关联'}</Typography>
            </Box>
            <Box sx={{ minWidth: 0 }}>
              <Typography variant="caption" color="text.secondary">已批准入账量 · 按来源分列</Typography>
              {item.actuals.length ? <>{item.actuals.slice(0, 2).map(group => <Box key={`${group.metric_code}:${group.unit}:${group.source_kind}`}>
                <Typography variant="body2" fontWeight={700}>{group.net_quantity} {group.unit}</Typography>
                <Typography variant="caption" color="text.secondary">{group.metric_code === 'quantity' ? '工程量' : group.metric_code} · {ledgerSourceLabel(group.source_kind)}</Typography>
              </Box>)}{item.actuals.length > 2 && <Typography variant="caption">另 {item.actuals.length - 2} 组，详情逐项核对</Typography>}</> : <Typography variant="body2" color="warning.dark">尚未入账 · 未知不补零</Typography>}
            </Box>
            <Box sx={{ minWidth: 0 }}>
              <Typography variant="body2">影像引用 {item.evidence.image_count} 张 · 来源日报 {item.evidence.daily_log_count} 份</Typography>
              <Stack direction="row" gap={1} flexWrap="wrap" sx={{ mt: 0.75 }}>{item.data_gaps.length > 0 && <Chip size="small" variant="outlined" color="warning" label={`数据缺口 ${item.data_gaps.length} 项`} />}{item.todos.length > 0 ? <Chip size="small" color="warning" variant="outlined" label={`待办 ${item.todos.length} 项`} /> : <Typography variant="caption" color="text.secondary">暂无关联待办</Typography>}</Stack>
              <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: .75 }}>{taskNextAction(item, plansFor(item)).text}</Typography>
            </Box>
            <Stack direction={{ xs: 'row', lg: 'column' }} spacing={1} flexWrap="wrap" alignItems="flex-start">
              {canCreateRecords && !context.fixed && <Button size="small" variant="contained" disabled={!item.workpoint_id || item.status !== 'open'} onClick={() => startRecord(item)}>记录本任务</Button>}
              {canManage && !context.fixed && <Button size="small" disabled={!tasks.some(task => task.id === item.work_task_id)} onClick={() => setConfig({ task: tasks.find(task => task.id === item.work_task_id), edit: true, scope })}>配置任务</Button>}
              {canManage && !context.fixed && <Button size="small" disabled={!tasks.some(task => task.id === item.work_task_id)} onClick={() => setConfig({ task: tasks.find(task => task.id === item.work_task_id), scope })}>关联 P6 作业</Button>}
              <Button size="small" variant="outlined" data-testid={`task-open-${item.work_task_id}`} onClick={() => setSelected(item)}>核对任务</Button>
            </Stack>
          </Box>
        </Paper>)}
      </Stack>
      {notes.length > 0 && <Accordion disableGutters elevation={0} sx={{ mt: 2, '&:before': { display: 'none' } }}><AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="caption">统计说明</Typography></AccordionSummary><AccordionDetails>{notes.map((note) => <Typography key={note} variant="body2" color="text.secondary">{note}</Typography>)}</AccordionDetails></Accordion>}
      <Dialog open={!!selected} onClose={() => setSelected(null)} maxWidth="lg" fullWidth scroll="paper" aria-labelledby="task-evidence-dialog-title">
        <DialogTitle id="task-evidence-dialog-title">施工任务核对</DialogTitle>
        {selected && <DialogContent dividers>
          <Typography variant="h6">{selected.process_name || selected.process_code}</Typography>
          <Typography variant="caption" color="text.secondary" sx={{ display: 'block', overflowWrap: 'anywhere', mb: 1 }}>施工截至 {effectiveAsOf || '不限'} · 已知事实截至 {factCutoff || '不限'}{factCutoff ? ' UTC' : ''}{context.fixed ? ' · 来源研判截点已固定' : ''}</Typography>
          <Stack direction="row" gap={1} flexWrap="wrap" alignItems="center"><Typography variant="body2" color="text.secondary">工序 {selected.process_code}</Typography><Chip size="small" variant="outlined" label={ledgerSourceLabel(selected.source_kind)} /></Stack>
          <TaskEvidenceChain item={selected} plans={selectedPlans} onSelect={selectStage} />
          {nextAction && <Paper variant="outlined" sx={{ p: 1.5, mb: 2, borderLeft: '3px solid', borderLeftColor: colors.primary }}>
            <Stack direction={{ xs: 'column', sm: 'row' }} gap={1} alignItems={{ sm: 'center' }}>
              <Box sx={{ flex: 1 }}><Typography variant="subtitle2">下一步核对</Typography><Typography variant="body2" color="text.secondary">{nextAction.text}</Typography></Box>
              <Button size="small" variant="outlined" onClick={() => selectStage(nextAction.stage)}>进入核对环节</Button>
            </Stack>
          </Paper>}
          <Box ref={(element: HTMLDivElement | null) => { sections.current.plan = element }} sx={{ scrollMarginTop: 16 }}>
          <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' }, gap: 2 }}>
            <Paper variant="outlined" sx={{ p: 2 }}><Typography variant="subtitle2">任务目标</Typography><Typography variant="h5" sx={{ mt: 1 }}>{num(selected.target_quantity, selected.unit)}</Typography>{selected.target_quantity === null && <Typography variant="body2" color="warning.main">尚未配置目标量，不能计算完成率。</Typography>}</Paper>
            <Paper variant="outlined" sx={{ p: 2 }}><Typography variant="subtitle2">来源证据</Typography><Typography variant="body2" sx={{ mt: 1 }}>影像 {selected.evidence.image_count} 张 · 日报 {selected.evidence.daily_log_count} 份</Typography><Typography variant="body2" color={selected.evidence.has_evidence ? 'text.secondary' : 'warning.main'}>{selected.evidence.has_evidence ? '已有绑定证据' : '未绑定现场影像，证据链尚不完整。'}</Typography></Paper>
          </Box>
          <Paper variant="outlined" sx={{ p: 2, mt: 2 }}><Typography variant="subtitle2">P6 计划关联</Typography>{selectedPlans.length ? selectedPlans.map(plan => <Box key={plan.mapping_id} sx={{ py: 1 }}><Typography variant="body2">{plan.task_code} · {plan.task_name} · 分配 {Math.round(plan.allocation_ratio * 10000) / 100}%</Typography><Typography variant="caption" color="text.secondary">{plan.file_name || '计划版本'} · 关联修订 {plan.version_number ?? '—'}</Typography>{canViewPlan && <Button size="small" onClick={() => {
            const from = taskSourceReturnLink(params.toString(), selected.work_task_id, sourceOffset, { asOf: effectiveAsOf, factCutoff, includeClosed })
            const target = `/project-control/plan/p6?${new URLSearchParams({ import_id: plan.import_id, risk_task_id: plan.p6_task_id, ...(effectiveAsOf ? { as_of: effectiveAsOf } : {}), ...(factCutoff ? { fact_cutoff: factCutoff } : {}) })}`
            requestNavigation(() => { setSelected(null); navigate(withReturnContext(target, from)) })
          }}>核对计划</Button>}</Box>) : <Typography variant="body2" color="warning.dark" sx={{ mt: 1 }}>尚未关联P6作业，当前任务仍可记录现场事实；计划偏差须补齐依据后判断。</Typography>}</Paper>
          {selected.pricing && <Paper variant="outlined" sx={{ p: 2, mt: 2 }}><Typography variant="subtitle2">计价依据</Typography><Typography variant="body2">{selected.pricing.unit_price === null ? '尚无确认单价' : `${selected.pricing.unit_price} ${selected.pricing.currency || '币种未确认'} / ${selected.unit || '单位未确认'}`}</Typography><Typography variant="caption" color="text.secondary">{selected.pricing.basis || '尚未记录清单编号及依据版本'}</Typography></Paper>}
          </Box>
          <Paper variant="outlined" sx={{ p: 2, mt: 2, scrollMarginTop: 16 }} ref={(element: HTMLDivElement | null) => { sections.current.actual = element }}>
            <Typography variant="subtitle2" sx={{ mb: 1 }}>已发布实绩 · 按计量项与单位分别核对</Typography>
            {selected.actuals.length ? selected.actuals.map((group: TaskActualGroup) => <Stack key={`${group.metric_code}-${group.unit}-${group.source_kind}`} direction="row" gap={2} flexWrap="wrap" sx={{ py: 1, borderBottom: '1px solid #EDF1F5' }}><Typography variant="body2" sx={{ flex: 1 }}>{group.metric_code === 'quantity' ? '工程量' : group.metric_code} · {ledgerSourceLabel(group.source_kind)}</Typography><Typography variant="body2" fontWeight={700}>{group.net_quantity} {group.unit}</Typography><Typography variant="caption" color="text.secondary">{group.entry_count} 笔</Typography></Stack>) : <Typography variant="body2" color="text.secondary">尚无已发布实绩；未知值不显示为零。</Typography>}
          </Paper>
          <Box ref={(element: HTMLDivElement | null) => { sections.current.evidence = element }} sx={{ scrollMarginTop: 16 }}>
            <TaskFactSources key={`${scope}:${selected.work_task_id}`} projectId={selected.project_id} taskId={selected.work_task_id} asOf={effectiveAsOf} factCutoff={factCutoff} includeClosed={includeClosed} onOffsetChange={setSourceOffset} />
          </Box>
          <Paper variant="outlined" sx={{ p: 2, mt: 2, scrollMarginTop: 16 }} ref={(element: HTMLDivElement | null) => { sections.current.todo = element }}><Typography variant="subtitle2" sx={{ mb: 1 }}>关联待办 · 当前处置状态</Typography>
            <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 1 }}>本页截点约束计划与实绩；以下为当前处置状态，不用于重建历史。暂无关联待办不能证明没有风险。</Typography>
            {selected.todos.length ? selected.todos.map((todo: TaskTodo, index) => <Box key={todo.id || index} sx={{ mb: 0.75 }}><Stack direction="row" gap={1} alignItems="center" flexWrap="wrap"><Typography variant="body2">{todo.title}</Typography><Chip size="small" variant="outlined" label={taskTodoStatusLabel(todo.status)} /></Stack><Typography variant="caption" color={todo.evidence_sufficient ? 'text.secondary' : 'warning.dark'}>{todo.evidence_sufficient ? '判断依据：证据充分' : '判断依据：证据不足/未报'}</Typography>{(todo.issue_id || (todo.id && canViewPlan)) && <Button size="small" onClick={() => {
            const from = taskSourceReturnLink(params.toString(), selected.work_task_id, sourceOffset, { asOf: effectiveAsOf, factCutoff, includeClosed })
            const target = todo.issue_id ? `/issues?issue_id=${encodeURIComponent(todo.issue_id)}` : `/project-control/warnings?warning_id=${encodeURIComponent(todo.id!)}`
            requestNavigation(() => { setSelected(null); navigate(withReturnContext(target, from)) })
          }}>继续处置</Button>}</Box>) : <Typography variant="body2" color="text.secondary">暂无关联待办，可继续在计划研判中核对数据覆盖与风险。</Typography>}</Paper>
          {selected.data_gaps.length > 0 && <Alert severity="warning" sx={{ mt: 2 }}>{selected.data_gaps.join('；')}</Alert>}
          <Paper variant="outlined" sx={{ p: 2, mt: 2 }}><Typography variant="subtitle2">报告交付 · 核对版本与来源</Typography><Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>报告按项目和周期汇总，请在来源清单核对本任务的实绩引用、批准修订及更正影响。已入账不代表已被报告引用。</Typography><Typography variant="caption" color="text.secondary" display="block">报告按自身冻结截点核对；本页日期只用于定位报告周期。</Typography><Button size="small" onClick={() => selectStage('report')} sx={{ mt: 1 }}>核对周期报告</Button></Paper>
          <Accordion disableGutters elevation={0} sx={{ '&:before': { display: 'none' } }}><AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="caption">任务标识</Typography></AccordionSummary><AccordionDetails><Typography variant="caption" color="text.secondary">{selected.work_task_id} · {selected.status || '未标注状态'}</Typography></AccordionDetails></Accordion>
        </DialogContent>}
        <DialogActions>{context.fixed && <ReturnToContext label="返回来源研判" />}<Button onClick={() => setSelected(null)}>返回清单</Button></DialogActions>
      </Dialog>
      {projectId && config && config.scope === scope && canManage && <TaskConfigDialog key={`${scope}:${config.task?.id || 'new'}:${config.edit ? 'edit' : 'map'}`} projectId={projectId} task={config.task} edit={config.edit} onClose={() => setConfig(null)} onChanged={() => { void load() }} />}
    </Box>
  )
}

export default TaskCenterPanel
