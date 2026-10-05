import { useCallback, useEffect, useRef, useState } from 'react'
import { Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Chip, CircularProgress, Divider, Grid, Stack, Typography } from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { useLocation, useNavigate } from 'react-router-dom'
import { p6RiskApi, type P6RiskAction, type P6RiskResponse } from '../../api/p6RiskApi'
import { useClosureContext } from '../issue-warning/closureContext'
import MeasureDecisionWorkspace from '../decision/MeasureDecisionWorkspace'
import P6RiskActionDialog from './P6RiskActionDialog'
import P6ImpactMap from './P6ImpactMap'
import { sameFactCutoff, taskEvidenceLink } from '../../utils/taskEvidenceContext'
import { useUIContext } from '../../store/UIContext'
import { withReturnContext } from '../../utils/returnContext'
import ManagementAIPanel from '../home/ManagementAIPanel'

const number = (value: number | null | undefined, suffix = '') => value == null || !Number.isFinite(value)
  ? '未取得' : `${value.toLocaleString('zh-CN', { maximumFractionDigits: 2 })}${suffix}`
const taskLabel = (task: { task_code: string | null; task_name: string | null }) => [task.task_code, task.task_name].filter(Boolean).join(' · ') || '作业名称待核'
const utcLabel = (value: string) => value.replace('T', ' ').replace(/Z$/, '') + ' UTC'
const matchesCutoff = (actual: string, expected: string) => /^\d{4}-\d{2}-\d{2}$/.test(expected)
  ? actual?.startsWith(expected) : sameFactCutoff(actual, expected)
const evidenceLabels = { known: '同口径实绩已取得', missing: '实绩依据不足', incomparable: '实绩口径不可合并', excluded: '作业已排除' }
const constraints = { FS: '完成约束开始', SS: '开始约束开始', FF: '完成约束完成', SF: '开始约束完成' }

/** 异常 → 潜在依赖节点 → 固定依据/缺口 → 用户确认的协调事项。 */
export default function P6RiskPanel({ projectId, importId, taskId, asOf, factCutoff, fileName, refreshKey = 0, onTaskChange, onBusyChange }: {
  projectId: string
  importId: string
  taskId: string
  asOf: string
  factCutoff?: string
  fileName?: string
  refreshKey?: number
  onTaskChange: (taskId: string) => void
  onBusyChange?: (busy: boolean) => void
}) {
  const { key, projectId: currentProjectId, user, isCurrent } = useClosureContext()
  const navigate = useNavigate()
  const location = useLocation()
  const { requestNavigation } = useUIContext()
  const scope = `${key}:${projectId}:${importId}:${taskId}:${asOf}:${factCutoff || ''}:${refreshKey}`
  const liveScope = useRef(scope)
  liveScope.current = scope
  const [read, setRead] = useState<{ scope: string; data?: P6RiskResponse; error?: string } | null>(null)
  const [retry, setRetry] = useState(0)
  const [action, setAction] = useState<{ scope: string; title: string; measures: string; sourceNote: string } | null>(null)
  const [saved, setSaved] = useState<{ scope: string; id: string } | null>(null)
  const [actionBusy, setActionBusy] = useState(false)
  const [expandedScope, setExpandedScope] = useState('')
  const reportBusy = useCallback((busy: boolean) => { setActionBusy(busy); onBusyChange?.(busy) }, [onBusyChange])
  const canRegister = ['project_manager', 'manager', 'admin'].includes(user?.role || '')
  useEffect(() => {
    const controller = new AbortController()
    let active = true
    setRead(null); setAction(null); setSaved(null); setActionBusy(false)
    if (currentProjectId !== projectId || !isCurrent(key)) return () => controller.abort()
    p6RiskApi.get(importId, { project_id: projectId, p6_task_id: taskId, as_of: asOf, fact_cutoff: factCutoff || undefined }, controller.signal)
      .then(response => {
        if (!active || !isCurrent(key) || liveScope.current !== scope) return
        const data = response.data
        if (!data || data.project_id !== projectId || data.import_id !== importId || data.p6_task_id !== taskId || data.as_of !== asOf ||
          (factCutoff && !matchesCutoff(data.fact_cutoff, factCutoff))) throw new Error('研判结果与当前项目、计划版本、作业或截点不一致，请重新读取')
        setRead({ scope, data })
      }).catch(reason => {
        if (active && !controller.signal.aborted && isCurrent(key) && liveScope.current === scope) setRead({ scope, error: reason?.message || '关键节点研判读取失败' })
      })
    return () => { active = false; controller.abort() }
  }, [scope, retry, projectId, currentProjectId, importId, taskId, asOf, factCutoff, key, isCurrent])
  const validRead = read?.scope === scope && currentProjectId === projectId && isCurrent(key) ? read : null
  if (validRead?.error) return <Alert severity="error" action={<Button color="inherit" size="small" onClick={() => setRetry(value => value + 1)}>重试研判</Button>}>{validRead.error}。已有计划和实绩保留，读取失败不能当作没有风险。</Alert>
  const data = validRead?.data
  if (!data) return <Stack direction="row" spacing={1} alignItems="center" sx={{ py: 3 }}><CircularProgress size={18} /><Typography variant="body2">正在核对当前作业的异常与依赖节点…</Typography></Stack>
  const successors = [...data.successors].sort((a, b) => Number(b.is_milestone === true) - Number(a.is_milestone === true))
  const visibleSuccessors = expandedScope === scope ? successors : successors.slice(0, 3)
  const nameById = new Map([[taskId, taskLabel(data)], ...data.successors.map(task => [task.p6_task_id, taskLabel(task)] as [string, string])])
  const nodeName = (id: string) => nameById.get(id) || '计划作业名称待核'
  const actual = data.actual
  const authority = data.authority
  const node = data.node_progress
  const primaryReasons = data.reasons.filter(reason => ['P6_TASK_OVERDUE', 'P6_FLOAT_EXHAUSTED', 'FACT_MISSING', 'FACT_INCOMPARABLE', 'TASK_EXCLUDED'].includes(reason.code))
  const managerActions = [...data.manager_actions].sort((a, b) => Number(a.code === 'VERIFY_INPUTS') - Number(b.code === 'VERIFY_INPUTS'))
  const openAction = (suggestion: Pick<P6RiskAction, 'label' | 'detail'>) => {
    if (!canRegister || actionBusy || !isCurrent(key) || liveScope.current !== scope) return
    setAction({ scope, title: `${taskLabel(data)}：${suggestion.label}`, measures: `计划版本：${fileName || '当前选定导入版本'}；施工截至 ${data.as_of}；已知事实截至 ${utcLabel(data.fact_cutoff)}。\n研判：${data.headline}\n${suggestion.detail}\n依赖范围仅提示潜在影响，影响天数与完工日期待核；请确认责任人、期限与实施条件。`, sourceNote: `批次 ${data.import_id}；作业 ${data.p6_task_id}；施工截至 ${data.as_of}；事实截至 ${data.fact_cutoff}；规则 ${data.rule_version}；源文件 SHA-256 ${data.evidence_refs.source_sha256 || '未核定'}；账本引用 ${data.evidence_refs.entry_ids.join(', ') || '未取得'}；确认映射 ${data.evidence_refs.mapping_ids.join(', ') || '未取得'}；路径关系 ${data.evidence_refs.relation_ids.join(', ') || '未取得'}。` })
  }
  const taskButton = (id: string) => <Button key={id} size="small" disabled={actionBusy} onClick={() => { if (isCurrent(key) && liveScope.current === scope) onTaskChange(id) }}>{nodeName(id)}</Button>
  const missing = data.missing_inputs.join('；') || '完整工作日历与计划曲线尚未核定，影响天数和完工日期待核。'
  const evidenceLink = taskEvidenceLink({ projectId, importId, taskId, asOf: data.as_of, factCutoff: data.fact_cutoff, workTaskIds: data.evidence_refs.work_task_ids })
  const sourceParams = new URLSearchParams(location.search)
  sourceParams.set('import_id', importId); sourceParams.set('risk_task_id', taskId)
  sourceParams.set('as_of', data.as_of); sourceParams.set('fact_cutoff', data.fact_cutoff)
  const riskReturn = `/project-control/plan/p6?${sourceParams}`
  return <Stack spacing={2} sx={{ minWidth: 0 }} aria-label="关键节点研判结果">
    <Box sx={{ borderLeft: '3px solid', borderColor: data.severity === 'critical' ? 'error.main' : data.severity === 'warning' ? 'warning.main' : 'primary.main', pl: 1.5 }}>
      <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap">
        <Chip size="small" color={data.severity === 'critical' ? 'error' : data.severity === 'warning' ? 'warning' : 'default'} variant="outlined" label={data.severity === 'critical' ? '优先协调' : data.severity === 'warning' ? '需要关注' : '继续核对'} />
        <Typography variant="subtitle1" fontWeight={700}>{data.headline}</Typography>
      </Stack>
      <Typography variant="body2" sx={{ mt: .75 }}>{taskLabel(data)}</Typography>
      <Typography variant="body2" sx={{ mt: .5 }}>已入账 {number(actual.net_quantity)} {actual.unit || '单位待核'} / 目标 {number(actual.target_quantity)} {actual.unit || '单位待核'} · 任务目标完成比例 {number(actual.actual_percent, '%')}</Typography>
      <Typography variant="caption" color="text.secondary">固定计划：{fileName || '当前选定导入版本'} · 施工截至 {data.as_of} · 已知事实截至 {utcLabel(data.fact_cutoff)}</Typography>
    </Box>
    {primaryReasons.length > 0 && <Box><Typography variant="subtitle2">当前异常依据</Typography><Stack spacing={.75} sx={{ mt: .75 }}>{primaryReasons.map((reason, i) => <Typography key={`${reason.code}:${i}`} variant="body2"><Box component="span" fontWeight={600}>{reason.label}</Box>{reason.code !== 'P6_FLOAT_EXHAUSTED' && `：${reason.detail}`}</Typography>)}</Stack></Box>}
    {!authority.plan_known_at_cutoff && <Alert severity="info">此计划在所选已知事实截点尚不可知，不能用后来导入的计划替当时作出判断。</Alert>}
    {node && <Box data-testid="p6-node-progress" sx={{ border: '1px solid #E2E8F0', p: 1.25 }}>
      <Typography variant="subtitle2">{node.is_milestone ? node.event === 'start' ? '开始里程碑' : '完成里程碑' : '作业完成日期'}</Typography>
      <Typography variant="body2">{node.due_source === 'baseline' ? '基线' : node.due_source === 'target' ? '目标' : '计划'}日期：{node.due_date || '未取得'} · 来源实际日期：{node.actual_date || '未取得'}</Typography>
      <Typography variant="body2" sx={{ mt: .5 }}>{node.calendar_day_difference != null
        ? `已发生日期差：${node.calendar_day_difference > 0 ? '+' : ''}${node.calendar_day_difference} 日历日`
        : node.elapsed_calendar_days != null ? `截至 ${data.as_of} 未完成，已过 ${node.elapsed_calendar_days} 日历日`
        : node.state === 'complete_date_unknown' ? '批准量已达目标；实际完成日期未取得。'
        : node.state === 'completed' ? '来源实际事件已取得；计划日期未取得，日期差未知。'
        : node.state === 'not_due' ? '批准量未达目标，尚未过计划日期。' : '实际事件或批准量依据不足，完成状态未知。'}</Typography>
      <Typography variant="caption" color="text.secondary">来源为选定 P6 版本实际事件或同截点批准量；日历日差不表示工作日、预计延期或全网影响。</Typography>
    </Box>}
    <P6ImpactMap data={data} disabled={actionBusy} onSelect={id => { if (isCurrent(key) && liveScope.current === scope) onTaskChange(id) }} />
    <Box>
      <Typography variant="subtitle2">可能受影响的节点 / 里程碑</Typography>
      <Typography variant="caption" color="text.secondary">沿已解析关系核对依赖，点击作业继续研判；“可达”不等于已发生延误。</Typography>
      {successors.length === 0 ? <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>尚未取得可解析的后续节点，不能据此认定没有影响。</Typography> : <Stack spacing={1} sx={{ mt: 1 }}>{visibleSuccessors.map(task => <Box key={task.p6_task_id} sx={{ border: '1px solid #E2E8F0', p: 1.25, overflowWrap: 'anywhere' }}>
        <Stack direction="row" alignItems="center" flexWrap="wrap" gap={.5}>{taskButton(task.p6_task_id)}{task.is_milestone === true && <Chip size="small" color="primary" variant="outlined" label={task.milestone_type === 'start' ? '开始里程碑' : task.milestone_type === 'finish' ? '完成里程碑' : '里程碑'} />}</Stack>
        <Typography variant="body2" sx={{ mt: .25 }}>{task.implication}</Typography>
        <Box component="ol" aria-label={`${taskLabel(task)}的依赖路径`} sx={{ pl: 2.5, mb: 0, mt: .75 }}>{task.path.map((edge, i) => <Box component="li" key={`${edge.relation_id}:${i}`} sx={{ mb: .5 }}>
          <Stack direction="row" gap={.25} alignItems="center" flexWrap="wrap">{taskButton(edge.predecessor_id)}<Typography variant="caption" color="text.secondary">→ {constraints[edge.relation_type]} →</Typography>{taskButton(edge.successor_id)}</Stack>
        </Box>)}</Box>
        <Accordion disableGutters elevation={0} sx={{ '&:before': { display: 'none' }, bgcolor: 'transparent' }}><AccordionSummary expandIcon={<ExpandMoreIcon />} sx={{ px: 0, minHeight: 30 }}><Typography variant="caption">路径约束出处</Typography></AccordionSummary><AccordionDetails sx={{ px: 0 }}>{task.path.map((edge, i) => <Typography key={`${edge.relation_id}:${i}`} variant="caption" sx={{ display: 'block' }}>{edge.relation_type} · {edge.statement} · lag {number(edge.lag_hours, ' 小时')}</Typography>)}</AccordionDetails></Accordion>
      </Box>)}</Stack>}
      {successors.length > 3 && <Button size="small" disabled={actionBusy} sx={{ mt: .75 }} onClick={() => setExpandedScope(expandedScope === scope ? '' : scope)}>{expandedScope === scope ? '收起后继清单' : `展开其余 ${successors.length - 3} 个后继`}</Button>}
      {(data.network.has_cycle || data.network.truncated || data.network.unresolved_relation_count > 0) && <Typography variant="caption" color="warning.dark" sx={{ display: 'block', mt: 1 }}>{[data.network.has_cycle && '关系包含循环', data.network.truncated && '本次依赖范围未完整展开', data.network.unresolved_relation_count > 0 && `${data.network.unresolved_relation_count} 条关系尚未可靠解析`].filter(Boolean).join('；')}，请回查源计划。</Typography>}
    </Box>
    <Typography variant="caption" color="text.secondary">以上为潜在依赖范围；工作日历与计划曲线待核，不据此认定影响天数或正式完工日期。</Typography>
    <Divider />
    <Box>
      <Typography variant="subtitle2">先核对实绩来源</Typography>
      <Typography variant="body2" color="text.secondary" sx={{ my: .75 }}>沿本次研判关联的施工任务，核对批准量、来源日报及影像；保留同一施工日期与事实截点，回查后可返回当前计划版本和作业。</Typography>
      {evidenceLink ? <Button size="small" variant="outlined" disabled={actionBusy} onClick={() => { if (isCurrent(key) && liveScope.current === scope) requestNavigation(() => navigate(withReturnContext(evidenceLink, riskReturn))) }}>核对批准实绩与证据</Button> : <Typography variant="body2" color="warning.dark">未取得可回查的施工任务或固定截点；请先核定计划关联，不能据此猜配实绩。</Typography>}
    </Box>
    <Box>
      <Typography variant="subtitle2">经理下一步</Typography>
      {managerActions.length === 0 ? <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>暂无可依据当前资料提出的处置建议，请先补齐关键依据。</Typography> : <Stack spacing={1} sx={{ mt: 1 }}>{managerActions.map((suggestion, i) => <Box key={`${suggestion.code}:${i}`} sx={{ bgcolor: '#F7F9FC', p: 1.25 }}>
        <Typography variant="body2" fontWeight={600}>{suggestion.label}</Typography><Typography variant="body2" color="text.secondary" sx={{ mt: .5 }}>{suggestion.detail}</Typography>
        <Stack direction="row" gap={1} flexWrap="wrap" sx={{ mt: .75 }}>{canRegister && <Button size="small" variant="outlined" disabled={actionBusy} onClick={() => openAction(suggestion)}>登记协调事项</Button>}{suggestion.target_p6_task_ids.slice(0, 3).map(id => taskButton(id))}{suggestion.target_p6_task_ids.length > 3 && <Typography variant="caption" color="text.secondary" sx={{ alignSelf: 'center' }}>另有 {suggestion.target_p6_task_ids.length - 3} 个对象，见后继清单</Typography>}</Stack>
      </Box>)}</Stack>}
      {!canRegister && <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>当前角色只读研判，请由具备权限的项目管理人员办理。</Typography>}
    </Box>
    <MeasureDecisionWorkspace key={scope} projectId={projectId} importId={importId} taskId={taskId} asOf={data.as_of} factCutoff={data.fact_cutoff} workTaskName={taskLabel(data)} canRegister={canRegister} onBusyChange={reportBusy} />
    {saved?.scope === scope && <Alert severity="success" action={<Button color="inherit" size="small" disabled={actionBusy} onClick={() => {
      if (isCurrent(key) && liveScope.current === scope) requestNavigation(() => navigate(withReturnContext(`/issues?issue_id=${encodeURIComponent(saved.id)}`, riskReturn)))
    }}>查看办理</Button>}>协调事项已登记，后续处置和复核在现场整改留痕。</Alert>}
    <Accordion disableGutters elevation={0} sx={{ '&:before': { display: 'none' } }}>
      <AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="caption">核查依据与读取边界</Typography></AccordionSummary>
      <AccordionDetails><Stack spacing={.75}>
        <Grid container spacing={1}>
          {[
            ['当前任务实绩', `${number(actual.net_quantity)} ${actual.unit || '单位待核'} / 目标 ${number(actual.target_quantity)} ${actual.unit || '单位待核'}`, evidenceLabels[actual.evidence_status]],
            ['任务目标完成比例', number(actual.actual_percent, '%'), '任务量比例；不代表 P6 计划曲线偏差'],
            ['P6 导出关键标记', authority.is_critical == null ? '未知' : authority.is_critical ? '是' : '否', '源计划导出标记，系统未重算 CPM'],
            ['P6 导出总浮时', number(authority.total_float_hours, ' 小时'), `自由浮时：${number(authority.free_float_hours, ' 小时')}`],
          ].map(([label, value, hint]) => <Grid item xs={12} sm={6} key={label}><Box sx={{ border: '1px solid #E2E8F0', p: 1.25 }}><Typography variant="caption" color="text.secondary">{label}</Typography><Typography variant="body2" fontWeight={600}>{value}</Typography><Typography variant="caption" color="text.secondary">{hint}</Typography></Box></Grid>)}
        </Grid>
        <Typography variant="body2" color="warning.dark">需补核：{missing}</Typography>
        {data.reasons.map((reason, i) => <Typography key={`${reason.code}:${i}`} variant="body2">{reason.label}：{reason.detail}</Typography>)}
        <Typography variant="body2">源计划：{authority.source_verification === 'captured' ? '原始记录已保存' : '历史来源未核定'} · 数据日期：{data.evidence_refs.data_date || '未记录'} · 作业原文件行：{data.evidence_refs.source_row_number ?? '未保存'}</Typography>
        <Typography variant="body2">已发布账本 {data.evidence_refs.entry_ids.length} 条 · 确认映射 {data.evidence_refs.mapping_ids.length} 条 · 路径关系 {data.evidence_refs.relation_ids.length} 条。</Typography>
        <Typography variant="body2">日历：{authority.calendar_status === 'raw_only' ? '仅保留原文，工作时段与例外日尚未解码' : '缺少日历依据'}；计划曲线未取得。</Typography>
        <Typography variant="body2">日期线性位置：{number(authority.planned_percent_reference, '%')}（参考）；计划曲线偏差、影响天数、完工预测均未取得。</Typography>
      </Stack></AccordionDetails>
    </Accordion>
    <ManagementAIPanel key={scope} selection={{ project_id: projectId, as_of: data.as_of, fact_cutoff: data.fact_cutoff, p6_import_id: importId, p6_task_id: taskId }} title={`当前计划作业：${taskLabel(data)}`} returnTo={riskReturn} exactCutoff />
    {action?.scope === scope && <P6RiskActionDialog key={`${scope}:${action.title}`} contextKey={scope} title={action.title} measures={action.measures} sourceNote={action.sourceNote} workTaskIds={data.evidence_refs.work_task_ids} onClose={() => setAction(null)} onSaved={issue => { setAction(null); setSaved({ scope, id: issue.id }) }} onBusyChange={reportBusy} />}
  </Stack>
}
