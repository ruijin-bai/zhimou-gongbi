import { useState } from 'react'
import { Accordion, AccordionDetails, AccordionSummary, Button, Dialog, DialogActions, DialogContent, DialogTitle, Paper, Stack, Typography } from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { useNavigate } from 'react-router-dom'
import type { AINarrative, NarrativeMeasurement } from '../../types'
import { narrativeSourceLink } from '../../utils/narrativeGrounding'
import { useUIContext } from '../../store/UIContext'
import { withReturnContext } from '../../utils/returnContext'
type Claim = NonNullable<AINarrative['claims']>[number]
type Reference = Claim['references'][number]
const fields: Record<string, string> = { quantity: '工程量', net_quantity: '批准净实绩', unit: '计量单位', source_kind: '来源类别', completion: '完成情况', personnel: '人员', personnel_count: '人员数量', machinery: '机械', issues: '现场问题', total_quantity: '工程量', total_output_value: '产值', currency: '币种', amount: '金额', target_quantity: '目标量', occurrence_date: '发生日期', reported_days: '已报天数', entries_without_price: '缺少计价依据的实绩条数', work_task_name: '施工任务', process_name: '施工工序', planned_start: '计划开始日期', planned_end: '计划结束日期', as_of: '发生日期截点', fact_cutoff: '已知事实截点', start_date: '统计开始日期' }
function fieldLabel(path: string) {
  const parts = path.split('.'), leaf = parts[parts.length - 1] || path
  const prefix = path.startsWith('period.') ? '本期' : path.startsWith('cumulative.') ? '累计' : ''
  return prefix + (fields[leaf] || leaf)
}
const kinds: Record<string, string> = { actual_entry: '批准账本', daily_log: '冻结日报', work_task: '施工任务', ledger_snapshot: '冻结实绩', report_statistic: '报表统计', report: '冻结报告' }
const display = (value: unknown) => typeof value === 'string' ? value : JSON.stringify(value)
const periods: Record<NarrativeMeasurement['period'], string> = { configured: '截点配置', period: '本期', cumulative: '项目开累', annual: '本年度', previous_period: '前一等长日期窗', physical: '管理物理进度' }
const roles: Record<NarrativeMeasurement['role'], string> = { task_target_quantity: '目标量', approved_net_quantity: '批准净量', priced_amount: '已计价金额', entries_without_price: '缺价范围',
  internal_value: '内部产值', internal_value_known_subtotal: '内部产值已知小计', physical_actual_percent: '实际', physical_planned_percent: '同日期权威计划',
  physical_comparison_actual_percent: '同日期实际', physical_gap_pp: '同日期偏差', physical_coverage_percent: '权重数据覆盖率', physical_known_subscope_percent: '已知子范围实际' }
const sources: Record<string, string> = { real_capture: '现场采集', synthetic: '合成测试', demo: '演示', legacy_unknown: '来源待核',
  historical_internal_value_plus_approved_net_actual: '历史原记录/期初与批准净增量', confirmed_physical_basis: '已确认物理基准及计划点' }
const measurementLabel = (row: NarrativeMeasurement) => `${periods[row.period]}${roles[row.role]}`
const measurementObject = (row: NarrativeMeasurement) => row.role.startsWith('physical_') ? `${row.scope_name || '确认权重范围'} · 基准版本${row.basis_version ?? '待核'} · 截至${row.comparison_as_of || '待核'}` : row.work_task_id ? row.object_name || '任务名称待核' : row.workpoint_id ? '当前部位范围' : '当前项目范围'
const measurementValue = (row: NarrativeMeasurement) => `${row.value} ${row.currency || ({ m3: 'm³', m2: 'm²' } as Record<string, string>)[row.unit || ''] || row.unit || ''}`.trim()
const measurementSource = (row: NarrativeMeasurement) => row.source_kind ? sources[row.source_kind] || '来源待核' : row.role === 'entries_without_price' ? '全来源范围' : '来源待核'
function amountNotes(claims: Claim[]) {
  const notes = new Map<string, string>()
  for (const claim of claims) for (const [index, row] of (claim.measurements || []).entries()) {
    if (row.role !== 'priced_amount') continue
    const gap = row.entries_without_price
    const known = typeof gap === 'number' && Number.isInteger(gap) && gap >= 0
    const reference = claim.references.find(ref => row.fact_ids.includes(ref.fact_id) && ref.field === `${row.period}.entries_without_price` && ref.value === gap)
    const scopeKnown = [row.project_id, row.start_date, row.as_of, row.fact_cutoff].every(value => typeof value === 'string' && value.trim())
    // Share wording only for the same known deficit and its exact frozen scope/reference.
    const key = known && scopeKnown && reference && /^[a-f0-9]{64}$/i.test(reference.source_sha256) ? JSON.stringify([row.project_id, row.workpoint_id, row.work_task_id, row.period, row.start_date, row.as_of, row.fact_cutoff, gap, reference.fact_id, reference.source_sha256]) : `${claim.id}:${row.measurement_id}:${index}`
    const text = !known ? `${periods[row.period]}缺价范围待核，金额完整性未知；不代表支付或结算。` : gap > 0 ? `${periods[row.period]}报告全范围缺价 ${gap} 条；各币种仅列已计价金额，不代表支付或结算。` : `${periods[row.period]}金额分币种列示，不代表支付或结算。`
    notes.set(key, text)
  }
  return [...notes.entries()]
}
function MeasurementDetails({ row }: { row: NarrativeMeasurement }) {
  return <Stack spacing={.5}>
    <Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>{measurementObject(row)}</Typography>
    <Typography variant="subtitle1" sx={{ fontWeight: 600, overflowWrap: 'anywhere' }}>{measurementValue(row)}</Typography>
    {row.source_kind && <Typography variant="caption" color="text.secondary">资料来源：{sources[row.source_kind] || '来源待核'}</Typography>}
    {row.role === 'task_target_quantity' && <Typography variant="caption" color="text.secondary">任务配置目标，不代表已完成量或合同认证量。</Typography>}
    {row.role === 'approved_net_quantity' && <Typography variant="caption" color="text.secondary">批准账本净量包含撤销和更正，不等于业主计量认证。{row.metric_code !== 'quantity' ? '指标口径须另行核对。' : ''}</Typography>}
    {row.role === 'priced_amount' && <Typography variant="caption" color="text.secondary">按币种与资料来源单独列示，不换汇、不合计不同币种。{row.entries_without_price == null ? '缺价范围待核，不能视为完整金额。' : row.entries_without_price > 0 ? `${periods[row.period]}报告全范围有${row.entries_without_price}条缺单价或币种记录，金额仅列已计价部分；此缺口不归属于单一任务、来源或币种。` : '所列金额来自已计价账本，不等于支付或结算。'}</Typography>}
    {row.role === 'entries_without_price' && <Typography variant="caption" color="text.secondary">报告全范围缺单价或币种的记录条数，不归属于单一任务、来源或币种。</Typography>}
    {row.role.startsWith('internal_value') && <Typography variant="caption" color="text.secondary">原粒度历史、期初和截点后批准净增量；年度与项目开累分别计算。{row.role === 'internal_value_known_subtotal' ? '完整产值未知，所列仅为已知小计。' : ''}内部产值不等于成本、支付或业主认证。</Typography>}
    {row.role.startsWith('physical_') && <Typography variant="caption" color="text.secondary">按已确认权重及同日期计划点计算，不推算延期天数或完工日期。{row.role === 'physical_known_subscope_percent' ? '仅已知子范围，不能代替全范围进度。' : ''}</Typography>}
  </Stack>
}
type Selection = { kind: 'reference'; reference: Reference } | { kind: 'measurement'; measurement: NarrativeMeasurement; references: Reference[]; text: string }
export default function NarrativeClaimSources({ claims, section, returnTo = '', contextLabel = '本报告' }: { claims: Claim[]; section: Claim['section']; returnTo?: string; contextLabel?: string }) {
  const [selection, setSelection] = useState<Selection | null>(null)
  const navigate = useNavigate()
  const { requestNavigation } = useUIContext()
  const rows = claims.filter(claim => claim.section === section)
  if (!rows.length) return null
  const notes = amountNotes(rows)
  const reference = selection?.kind === 'reference' ? selection.reference : selection?.references[0] || null
  const measurement = selection?.kind === 'measurement' ? selection.measurement : null
  let link = measurement?.work_task_id ? narrativeSourceLink('work_task', measurement.work_task_id) : reference ? narrativeSourceLink(reference.source_kind, reference.source_id) : null
  if (link && measurement?.work_task_id) {
    const [path, query] = link.split('?'), params = new URLSearchParams(query)
    params.set('project_id', measurement.project_id)
    if (measurement.as_of) params.set('as_of', measurement.as_of)
    if (measurement.fact_cutoff) params.set('fact_cutoff', measurement.fact_cutoff)
    link = `${path}?${params}`
  }
  const linkLabel = link?.startsWith('/daily-logs/') ? '核对当前日报' : link?.includes('focus_task_id=') ? '核对当前施工任务' : '查看当前施工账本'
  const close = () => setSelection(null)
  return <>
    <Stack spacing={1}>{rows.map(claim => {
      const measures = claim.measurements || []
      const covered = new Set(measures.flatMap(row => row.fact_ids))
      const remainingRefs = claim.references.filter(ref => !covered.has(ref.fact_id))
      const prefix = claim.section === 'risks' ? '待核判断：' : claim.section === 'next_plan' ? '待确认措施：' : '待核建议：'
      const text = claim.kind === 'proposal' && typeof claim.explanation === 'string' ? prefix + claim.explanation : claim.text
      return <div key={claim.id}>
        {(claim.kind === 'proposal' || !measures.length) && <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{text}</Typography>}
        {!!measures.length && <Stack spacing={.5} sx={{ mt: claim.kind === 'proposal' ? .5 : 0 }}>{measures.map(row => <Paper key={row.measurement_id} data-testid="narrative-measurement" data-measurement-id={row.measurement_id} variant="outlined" sx={{ p: .75, minWidth: 0 }}>
          <Stack direction="row" alignItems="flex-start" spacing={.75}>
            <Button size="small" sx={{ p: 0, minWidth: 0, flex: 1, justifyContent: 'flex-start', textAlign: 'left', whiteSpace: 'normal', lineHeight: 1.5, fontSize: 12 }} onClick={() => setSelection({ kind: 'measurement', measurement: row, references: claim.references.filter(ref => row.fact_ids.includes(ref.fact_id)), text: claim.text })}>依据：{measurementLabel(row)}</Button>
            <Typography variant="body2" sx={{ fontWeight: 600, fontVariantNumeric: 'tabular-nums', maxWidth: '45%', overflowWrap: 'anywhere', textAlign: 'right' }}>{measurementValue(row)}</Typography>
          </Stack>
          <Stack direction="row" alignItems="flex-start" spacing={.75} sx={{ mt: .25 }}>
            <Typography variant="caption" color="text.secondary" sx={{ flex: 1, minWidth: 0, overflowWrap: 'anywhere' }}>{measurementObject(row)}</Typography>
            <Typography variant="caption" color="text.secondary" sx={{ maxWidth: '50%', overflowWrap: 'anywhere', textAlign: 'right' }}>资料来源：{measurementSource(row)}</Typography>
          </Stack>
        </Paper>)}</Stack>}
        <Stack direction="row" gap={.5} flexWrap="wrap" sx={{ mt: .25 }}>{remainingRefs.map(ref => <Button key={ref.fact_id} size="small" sx={{ px: .5, minWidth: 0, fontSize: 12 }} onClick={() => setSelection({ kind: 'reference', reference: ref })}>依据：{fieldLabel(ref.field)}</Button>)}</Stack>
      </div>
    })}{notes.map(([key, text]) => <Typography key={key} variant="caption" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>{text}</Typography>)}</Stack>
    <Dialog open={!!selection} onClose={close} fullWidth maxWidth="sm">
      <DialogTitle>核对这条建议的依据</DialogTitle>
      <DialogContent>{selection && <Stack spacing={1.5}>
        {measurement ? <><Typography variant="subtitle2">{measurementLabel(measurement)}</Typography><MeasurementDetails row={measurement} /></> : reference && <>
          <Typography variant="subtitle2">{kinds[reference.source_kind] || reference.source_kind} · {fieldLabel(reference.field)}</Typography>
          <Typography sx={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{reference.value === undefined ? '原记录由办理岗位查阅；此处保留冻结引用。' : display(reference.value)}</Typography>
        </>}
        <Typography variant="body2" color="text.secondary">这里显示{contextLabel}冻结的依据。数值、单位和范围可核对，建议是否适合现场仍由你判断。</Typography>
        {link && <Typography variant="caption" color="text.secondary">回查打开业务记录的当前内容；上方冻结依据保留在{contextLabel}，当前内容不能替代原依据。</Typography>}
        <Accordion disableGutters elevation={0}><AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="caption">查看追溯信息</Typography></AccordionSummary><AccordionDetails><Typography variant="caption" component="div" sx={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>
          {measurement && <>量值引用：{measurement.measurement_id}<br />项目：{measurement.project_id}<br />部位：{measurement.workpoint_id || '报告项目范围'}<br />施工任务：{measurement.work_task_id || '不归属于单一任务'}<br />指标口径：{measurement.metric_code || '不适用'}<br />统计起点：{measurement.start_date || '未设置期间起点'}<br />施工截至：{measurement.as_of || '待核'}<br />已知事实截至：{measurement.fact_cutoff || '待核'}<br /></>}
          {(selection.kind === 'measurement' ? selection.references : [selection.reference]).map(ref => <div key={ref.fact_id}>对象：{ref.source_id}<br />事实引用：{ref.fact_id}<br />冻结摘要：{ref.source_sha256}</div>)}
          {selection.kind === 'measurement' && <>冻结正文：<br />{selection.text}</>}
        </Typography></AccordionDetails></Accordion>
      </Stack>}</DialogContent>
      <DialogActions><Button onClick={close}>返回建议</Button>{link && <Button onClick={() => { const target = link; if (target) requestNavigation(() => { close(); navigate(withReturnContext(target, returnTo)) }) }}>{linkLabel}</Button>}</DialogActions>
    </Dialog>
  </>
}
