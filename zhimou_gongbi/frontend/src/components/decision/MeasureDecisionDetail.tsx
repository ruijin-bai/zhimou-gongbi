import { Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Chip, Stack, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Typography, useMediaQuery, useTheme } from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { useLocation, useNavigate } from 'react-router-dom'
import type { MeasureDecision } from '../../api/measureDecisions'
import { useClosureContext } from '../issue-warning/closureContext'
import { useUIContext } from '../../store/UIContext'
import MeasureTradeoffSummary from './MeasureTradeoffSummary'
import { withReturnContext } from '../../utils/returnContext'
const issueStatusLabels = { open: '已发现', dispatched: '已派发', rectifying: '整改中', resolved: '待复查', closed: '已销项', voided: '已作废' }

const value = (input: string | number | null | undefined, suffix = '') => input == null ? '未取得' : `${input}${suffix}`
const source = (kind: string) => ({ real_capture: '实地采集', demo: '演示资料', synthetic: '合成资料', legacy_unknown: '历史来源未核定' }[kind] || '来源未核定')
const assessments = { observed_improvement: '发现同口径改善差异', not_improved: '未改善', insufficient_evidence: '证据不足' }
export default function MeasureDecisionDetail({ decision, showIssueLink = true, effectReturnTo, effectNavigationDisabled = false }: { decision: MeasureDecision; showIssueLink?: boolean; effectReturnTo?: string; effectNavigationDisabled?: boolean }) {
  const navigate = useNavigate(), comparison = decision.comparison_snapshot
  const location = useLocation()
  const { key, projectId, user, isCurrent } = useClosureContext()
  const { requestNavigation } = useUIContext()
  const mobile = useMediaQuery(useTheme().breakpoints.down('sm'))
  const returnParams = new URLSearchParams(location.search)
  if (location.pathname.endsWith('/plan/p6')) returnParams.set('focus_decision_id', decision.id)
  const sourceReturnTo = effectReturnTo || `${location.pathname}?${returnParams}`
  const openSource = (target: string) => {
    if (!isCurrent(key) || effectNavigationDisabled) return
    requestNavigation(() => { if (isCurrent(key)) navigate(withReturnContext(target, sourceReturnTo)) })
  }
  const task = decision.context_snapshot.task_options.find(option => option.id === decision.work_task_id)
  const selected = comparison.results.find(option => option.option_id === decision.selected_option_id)
  const canRecordEffects = ['technician', 'project_manager', 'manager', 'admin'].includes(user?.role || '') &&
    decision.project_id === projectId && decision.context_snapshot.project_id === projectId &&
    decision.issue.project_id === projectId && decision.issue.id === decision.issue_id && decision.issue.work_task_id === decision.work_task_id && !!task &&
    decision.reviews.some(review => !!review.id && !!review.created_by && ['approve_review', 'return_review'].includes(review.action))
  const recordReviewEffects = () => {
    if (!canRecordEffects || effectNavigationDisabled || !isCurrent(key)) return
    const from = effectReturnTo || `${location.pathname}${location.search}`
    const params = new URLSearchParams({ view: 'effects', purpose: 'review', work_task_id: decision.work_task_id, from })
    requestNavigation(() => { if (isCurrent(key)) navigate(`/project-control/ledger?${params}`) })
  }
  return <Stack spacing={1.25} data-testid="measure-decision-detail" sx={{ minWidth: 0, overflowWrap: 'anywhere' }}>
    <Stack direction="row" gap={1} flexWrap="wrap" alignItems="center"><Typography variant="subtitle2">{selected?.name || '原选择待核'} · {task?.name || '施工任务名称待核'}</Typography><Chip size="small" label={issueStatusLabels[decision.issue.status] || '事项状态待核'} />{showIssueLink && <Button size="small" disabled={effectNavigationDisabled} onClick={() => {
      if (!isCurrent(key) || effectNavigationDisabled) return
      const returnParams = new URLSearchParams(location.search)
      if (location.pathname.endsWith('/plan/p6')) returnParams.set('focus_decision_id', decision.id)
      const target = withReturnContext(`/issues?issue_id=${encodeURIComponent(decision.issue_id)}`, `${location.pathname}?${returnParams}`)
      requestNavigation(() => { if (isCurrent(key)) navigate(target) })
    }}>查看责任办理</Button>}</Stack>
    <Typography variant="caption" color="text.secondary">施工截至 {decision.as_of} · 已知事实截至 {decision.fact_cutoff.replace('T', ' ')} UTC · 登记 {decision.created_at.replace('T', ' ').slice(0, 16)}</Typography>
    <Typography variant="body2">原数量 {value(comparison.input.remainingQuantity, ` ${comparison.input.unit || '单位未取得'}`)} · {comparison.quantity_basis === 'frozen_task' ? '所选任务的截点依据' : '人工假设'}{comparison.quantity_note ? `：${comparison.quantity_note}` : ''}</Typography>
    <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>选择理由：{decision.selection_reason}</Typography>
    <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>实施后复查目标：{decision.review_goal}</Typography>
    <MeasureTradeoffSummary frozen contextKey={decision.id} options={comparison.results.map(result => ({ id: result.option_id, name: result.name, days: result.total_shifts, cost: result.incremental_cost, currency: result.currency, valid: result.errors.length === 0 }))} />
    <Accordion disableGutters elevation={0} sx={{ '&:before': { display: 'none' } }}>
      <AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="body2">全部备选与原假设</Typography></AccordionSummary>
      <AccordionDetails sx={{ px: { xs: .5, sm: 2 } }}>{mobile ? <Stack spacing={1} data-testid="saved-measure-options">{comparison.results.map(result => {
        const assumption = comparison.input.measures.find(option => option.id === result.option_id)
        return <Box key={result.option_id} data-testid={`saved-measure-${result.option_id}`} sx={{ borderBottom: '1px solid', borderColor: 'divider', pb: 1 }}>
          <Typography variant="subtitle2">{result.name}{result.option_id === decision.selected_option_id && '（选中）'}</Typography>
          <Typography variant="body2">生产 {value(result.production_shifts)} / 总作业日 {value(result.total_shifts)}</Typography>
          <Typography variant="body2">增量费用：{value(result.incremental_cost, ` ${result.currency || ''}`)}</Typography>
          <Typography variant="caption" display="block">生产率 {value(assumption?.productivity, ` ${comparison.input.unit || ''}/作业日`)}；准备 {value(assumption?.preparationShifts)} 日；单次 {value(assumption?.mobilizationCost)}；每日 {value(assumption?.incrementalCostPerShift)}。</Typography>
          <Typography variant="caption" display="block">{assumption?.basis || '未填依据'}</Typography>
          {[...result.errors, ...result.gaps].map(message => <Typography key={message} variant="caption" color="warning.dark" display="block">{message}</Typography>)}
        </Box>
      })}</Stack> : <TableContainer sx={{ maxWidth: '100%' }}><Table size="small" aria-label="已保存的全部处置方案" sx={{ minWidth: 540 }}>
        <TableHead><TableRow><TableCell>方案</TableCell><TableCell>生产 / 总作业日</TableCell><TableCell>增量费用</TableCell><TableCell>原依据</TableCell></TableRow></TableHead>
        <TableBody>{comparison.results.map(result => { const assumption = comparison.input.measures.find(option => option.id === result.option_id); return <TableRow key={result.option_id} selected={result.option_id === decision.selected_option_id}>
          <TableCell>{result.name}{result.option_id === decision.selected_option_id && '（选中）'}{result.errors.map(error => <Typography key={error} variant="caption" color="error" display="block">{error}</Typography>)}</TableCell>
          <TableCell>{value(result.production_shifts)} / {value(result.total_shifts)}</TableCell><TableCell>{value(result.incremental_cost, ` ${result.currency || ''}`)}</TableCell>
          <TableCell sx={{ minWidth: 180 }}>生产率 {value(assumption?.productivity, ` ${comparison.input.unit || ''}/作业日`)}；准备 {value(assumption?.preparationShifts)} 日；单次 {value(assumption?.mobilizationCost)}；每日 {value(assumption?.incrementalCostPerShift)}。<Typography variant="caption" display="block">{assumption?.basis || '未填依据'}</Typography>{result.gaps.map(gap => <Typography key={gap} variant="caption" display="block">{gap}</Typography>)}</TableCell>
        </TableRow> })}</TableBody>
      </Table></TableContainer>}<Typography variant="caption">输入窗口 {value(comparison.input.availableShifts, ' 作业日')}；费用仅为原增量假设，留空为未知。</Typography></AccordionDetails>
    </Accordion>
    {decision.reviews.length ? decision.reviews.map(review => {
      const { observation, reported, comparison: result } = review.snapshot
      return <Box key={review.id} sx={{ borderLeft: '2px solid #DCE5EF', pl: 1.25 }} data-testid="measure-decision-review">
        <Typography variant="subtitle2">第 {review.issue_round} 轮独立复查 · {assessments[review.assessment]} · {review.action === 'approve_review' ? '销项' : '退回整改'}</Typography>
        <Typography variant="caption">观察 {observation.start_date} 至 {observation.end_date} · 已知事实截至 {observation.fact_cutoff.replace('T', ' ')} UTC</Typography>
        <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{review.note}</Typography>
        <Typography variant="body2">区间批准净量：{observation.ledger.actuals?.length ? observation.ledger.actuals.map((item, index) => <Box component="span" key={`${item.metric_code}:${item.unit}:${item.source_kind}:${index}`} sx={{ display: 'block' }}>{value(item.net_quantity)} {item.unit || '单位未知'} · {item.metric_code === 'quantity' ? '工程量' : item.metric_code === 'area' ? '面积' : '计量项已记录'} · {source(item.source_kind)}</Box>) : '未取得；不能补零'}</Typography>
        {observation.ledger.amounts?.map((item, index) => <Typography variant="caption" display="block" key={`${item.currency}:${item.source_kind}:${index}`}>账本已计价金额 {value(item.amount)} {item.currency || '币种未知'} · {source(item.source_kind)}（与岗位费用分开核对）</Typography>)}
        {!!observation.ledger.entries_without_price && <Typography variant="caption" color="warning.dark">区间另有 {observation.ledger.entries_without_price} 条记录缺单价或币种，已计价金额未覆盖全部工程量。</Typography>}
        {!!observation.ledger.approved_logs_without_ledger?.length && <Typography variant="caption" color="warning.dark">另有 {observation.ledger.approved_logs_without_ledger.length} 份批准日报未入账，实绩依据不完整。</Typography>}
        <Typography variant="body2">岗位复查输入：生产 {value(reported.production_shifts)} / 准备 {value(reported.preparation_shifts)} 作业日；费用 {value(reported.cost_amount, ` ${reported.currency || ''}`)}</Typography>
        <Typography variant="body2">费用范围：{reported.cost_scope === 'incremental_same_basis' ? '同原方案范围的增量费用' : reported.cost_scope === 'total_cost' ? '观察区间总费用；不与原增量费用作差额' : '范围待核；金额保留，费用差额未计算'}</Typography>
        <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>资源：{reported.resource_note || '未取得'}；测量依据：{reported.measurement_basis || '未取得'}</Typography>
        <Typography variant="body2">与原假设差额：生产 {value(result.production_shifts_delta)} / 总作业日 {value(result.total_shifts_delta)}；费用 {value(result.cost_delta, ` ${reported.currency || ''}`)}</Typography>
        {result.gaps.map(gap => <Typography key={gap} variant="caption" color="warning.dark" display="block">{gap}</Typography>)}
        <Typography variant="caption" color="text.secondary">{result.notice}</Typography>
        <Accordion disableGutters elevation={0} sx={{ '&:before': { display: 'none' } }}><AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="body2">回查本轮复查来源</Typography></AccordionSummary><AccordionDetails sx={{ px: { xs: .5, sm: 2 } }}>
          <Typography variant="caption" color="text.secondary">任务账本按观察结束日与事实截点打开；区间起点请与上方冻结记录核对。日报打开当前版本，不能替代本轮冻结依据。</Typography>
          <Stack direction="row" gap={.5} flexWrap="wrap" sx={{ mt: .5 }}>
            <Button size="small" disabled={effectNavigationDisabled} onClick={() => openSource(`/project-control/ledger?${new URLSearchParams({ view: 'tasks', project_id: decision.project_id, work_task_id: decision.work_task_id, focus_task_id: decision.work_task_id, as_of: observation.end_date, fact_cutoff: observation.fact_cutoff })}`)}>回查任务实绩</Button>
            {Array.isArray(observation.ledger.daily_log_ids) && observation.ledger.daily_log_ids.filter((id): id is string => typeof id === 'string' && !!id).map((id, index) => <Button key={id} size="small" disabled={effectNavigationDisabled} onClick={() => openSource(`/daily-logs/${encodeURIComponent(id)}`)}>日报 {index + 1}（当前版本）</Button>)}
            {review.review_image_id && <Button size="small" disabled={effectNavigationDisabled} onClick={() => openSource(`/images?focus=${encodeURIComponent(review.review_image_id!)}`)}>本轮复查影像</Button>}
          </Stack>
        </AccordionDetails></Accordion>
      </Box>
    }) : <Alert severity="info">尚无独立实施复查。保存或销项本身不代表已产生改善。</Alert>}
    {canRecordEffects && <Stack spacing={0.5} alignItems="flex-start">
      <Button size="small" variant="outlined" disabled={effectNavigationDisabled} onClick={recordReviewEffects}>记录本次复查使用效果</Button>
      <Typography variant="caption" color="text.secondary">只记录该复查流程的使用研究；任务仅预填，进入后仍需新建研究并冻结协议。施工日、批准净量和施工增量费用不会复制为软件使用工时、费用或因果效益。</Typography>
    </Stack>}
    <Accordion disableGutters elevation={0} sx={{ '&:before': { display: 'none' } }}><AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="caption">决定编号与固定出处</Typography></AccordionSummary><AccordionDetails>
      <Typography variant="caption" display="block">决定 {decision.id}；事项 {decision.issue_id}；任务 {decision.work_task_id}；工点 {decision.workpoint_id}；计划批次 {decision.import_id}；作业 {decision.p6_task_id}；依据摘要 {decision.context_sha256}</Typography>
      <Typography variant="caption" display="block">任务来源：{task ? source(task.source_kind) : '未取得'}；单位 {task?.unit || '未取得'}；确认映射 {task?.mappings?.length ?? '未取得'} 条。</Typography>
      <Typography variant="caption" display="block">原批准账本：{decision.context_snapshot.risk.evidence_refs.entry_ids.join('；') || '未取得'}；原确认映射：{decision.context_snapshot.risk.evidence_refs.mapping_ids.join('；') || '未取得'}。</Typography>
      {decision.reviews.map(review => {
        const ledger = review.snapshot.observation.ledger
        return <Typography key={review.id} variant="caption" display="block">第 {review.issue_round} 轮复查 {review.id} · 办理人 {review.created_by} · 本轮事项版本 {review.issue_version}；区间账本 {Array.isArray(ledger.entry_ids) ? ledger.entry_ids.join('；') || '未取得' : '未取得'}；日报 {Array.isArray(ledger.daily_log_ids) ? ledger.daily_log_ids.join('；') || '未取得' : '未取得'}；复查影像 {review.review_image_id || '未关联'}。</Typography>
      })}
    </AccordionDetails></Accordion>
  </Stack>
}
