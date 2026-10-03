import React from 'react'
import { Alert, Box, Button, Paper, Stack, Typography } from '@mui/material'
import type { EffectMeasurement, EffectStudy } from '../../api/effects'
import { configurationOptionText, configurationPairId, configurationStageCodes, configurationStageLabels, matchesConfigurationStep, readPortableTemplate, type ConfigurationStageCode } from '../../api/effectReuse'
import { sourceLabels } from './StudyProtocolDialog'

export interface ConfigurationPhasesPanelProps {
  study: EffectStudy
  /** 完整队列，包括失败、拒答、未执行、回退和旧修订；不能传入成功筛选后的列表。 */
  records: EffectMeasurement[]
  canRecord: boolean
  busy?: boolean
  onRecordStep?: (stepCode: ConfigurationStageCode, pairId: string) => void
  participantName?: (userId: string) => string
}
// Numeric(18,6)按十进制整数累计，不用浮点相加，不把unknown转换为0。
const decimal = (value: string | null): bigint | null => {
  if (value === null || !/^\d{1,12}(?:\.\d{1,6})?$/.test(value)) return null
  const [whole, fraction = ''] = value.split('.')
  return BigInt(whole) * 1000000n + BigInt(fraction.padEnd(6, '0'))
}
const decimalText = (value: bigint) => {
  const fraction = (value % 1000000n).toString().padStart(6, '0').replace(/0+$/, '')
  return `${value / 1000000n}${fraction ? `.${fraction}` : ''}`
}
const sumValues = (values: Array<string | null>) => {
  let total = 0n, unknown = 0
  for (const value of values) { const parsed = decimal(value); if (parsed === null) unknown += 1; else total += parsed }
  return { known: decimalText(total), unknown }
}
const timeText = (values: Array<string | null>) => {
  if (!values.length) return '尚无记录'
  const result = sumValues(values)
  if (result.unknown === values.length) return `全部 ${result.unknown} 条未知`
  return result.unknown ? `已记录 ${result.known} 分；${result.unknown} 条未知，总计未知` : `${result.known} 分（声明）`
}
const independentPassed = (row: EffectMeasurement, study: EffectStudy) => {
  const review = row.quality_review
  return row.attempt_status === 'completed' && !!review && review.quality_result === 'accepted'
    && review.measurement_id === row.id && review.measurement_revision === row.revision
    && review.measurement_sha256 === row.measurement_sha256 && review.reviewed_by !== row.operator_id
    && review.study_version > row.study_version && review.study_version <= study.version
    && Object.keys(review.criteria_results).length === study.quality_criteria.length
    && study.quality_criteria.length > 0 && study.quality_criteria.every(criterion => review.criteria_results[criterion] === true)
}
const duplicateBillKeys = (records: EffectMeasurement[]) => {
  const counts = new Map<string, number>()
  for (const row of records) if (row.actual_cost !== null && row.currency && row.bill_reference) {
    const key = `${row.currency}:${row.bill_reference}`
    counts.set(key, (counts.get(key) || 0) + 1)
  }
  return new Set([...counts.entries()].filter(([, count]) => count > 1).map(([key]) => key))
}
const costText = (records: EffectMeasurement[], duplicateBills: Set<string>) => {
  if (!records.length) return '尚无记录'
  const groups = new Map<string, EffectMeasurement[]>()
  let unknownAmount = 0, unknownCurrency = 0
  for (const row of records) {
    if (decimal(row.actual_cost) === null) { unknownAmount += 1; continue }
    if (!row.currency || !/^[A-Z]{3}$/.test(row.currency)) { unknownCurrency += 1; continue }
    groups.set(row.currency, [...(groups.get(row.currency) || []), row])
  }
  const parts = [...groups.entries()].sort(([left], [right]) => left.localeCompare(right)).map(([currency, rows]) => {
    if (rows.some(row => row.bill_reference && duplicateBills.has(`${currency}:${row.bill_reference}`))) return `${currency} 账单重复，合计未知`
    return `${currency} ${sumValues(rows.map(row => row.actual_cost)).known}`
  })
  if (unknownAmount) parts.push(`${unknownAmount} 条金额未知`)
  if (unknownCurrency) parts.push(`${unknownCurrency} 条币种未知`)
  return parts.join('；') || '未知'
}
const statusLabels = { completed: '完成', failed: '失败', refused: '拒答', not_run: '未执行' }
const qualityLabels = { accepted: '独立通过声明', needs_revision: '需修改', rejected: '未通过', insufficient: '依据不足' }

const RecordHistory: React.FC<{ rows: EffectMeasurement[]; study: EffectStudy; participantName?: (id: string) => string }> = ({ rows, study, participantName }) => <Box component="details" sx={{ mt: 0.5, minWidth: 0 }}>
  <Typography component="summary" variant="caption" sx={{ cursor: 'pointer', color: '#174A77' }}>查看本步全部记录（含修订 {rows.length} 条）</Typography>
  <Stack spacing={0.75} sx={{ mt: 0.75 }}>{rows.map(row => <Box key={row.id} sx={{ pl: 1, borderLeft: '2px solid #DDE5EF' }}>
    <Typography variant="caption" display="block" sx={{ overflowWrap: 'anywhere' }}>{row.pair_id} · {row.method === 'manual' ? '人工' : '系统'} · {statusLabels[row.attempt_status]} · 修订 {row.revision}{row.current_revision ? '（当前）' : '（历史，不沿用通过结论）'}{row.fallback_for_id ? ' · 人工回退' : ''}</Typography>
    <Typography variant="caption" display="block" sx={{ overflowWrap: 'anywhere' }}>操作人：{participantName?.(row.operator_id) || '研究参与人'}；{sourceLabels[row.source_kind]}；{row.quality_review ? qualityLabels[row.quality_review.quality_result] : '尚无独立质量复核'}{row.quality_review?.quality_result === 'accepted' && !independentPassed(row, study) ? '（精确通过条件不足）' : ''}；复核历史 {row.all_reviews.length} 条</Typography>
    <Typography variant="caption" display="block" sx={{ overflowWrap: 'anywhere' }}>人工工作：{row.human_labor_minutes === null ? '未知' : `${row.human_labor_minutes} 分`}；等待：{row.wait_minutes === null ? '未知' : `${row.wait_minutes} 分`}；费用：{row.actual_cost === null ? '未知' : `${row.actual_cost} ${row.currency || '币种未知'}`}（均为记录声明）</Typography>
  </Box>)}</Stack>
</Box>

const ConfigurationPhasesPanel: React.FC<ConfigurationPhasesPanelProps> = ({ study, records, canRecord, busy = false, onRecordStep, participantName }) => {
  if (study.purpose !== 'configuration') return null
  const template = readPortableTemplate(study.protocol.portable_template)
  if (!template) return <Alert severity="info">本研究没有有效的受控配置模板，暂不能展示九步计划。请建立配置研究并明确计划选项，历史协议不会自动转换成可复制配置。</Alert>
  // 关联错项目/研究/冻结摘要的返回记录整体拒绝，不生成误导的部分统计。
  const invalidScope = records.some(row => row.project_id !== study.project_id || row.study_id !== study.id
    || row.protocol_sha256 !== study.protocol_sha256 || row.quality_sha256 !== study.quality_sha256 || row.study_version > study.version)
  if (invalidScope) return <Alert severity="error">配置记录与当前项目或冻结协议不一致，已拒绝统计。请重新读取当前研究。</Alert>
  const current = records.filter(row => row.current_revision)
  const duplicateBills = duplicateBillKeys(current)
  const unassigned = records.filter(row => !configurationStageCodes.some(code => matchesConfigurationStep(row.pair_id, code))).length
  return <Paper variant="outlined" sx={{ p: { xs: 1.25, sm: 1.5 }, minWidth: 0 }}><Stack spacing={1.25}>
    <Typography variant="subtitle2">目标项目配置 · 九步计划与实施记录</Typography>
    <Typography variant="body2" color="text.secondary">{sourceLabels[study.source_kind]}。模板复制只建立计划；逐步记录实际操作并独立核对，一条完成或通过记录不代表项目已落地。</Typography>
    <Box sx={{ minWidth: 0 }}>
      <Box sx={{ display: { xs: 'none', md: 'grid' }, gridTemplateColumns: 'minmax(180px,1.1fr) minmax(220px,1.4fr) minmax(180px,1.1fr) minmax(150px,1fr) 96px', gap: 1, px: 1, py: 0.75, bgcolor: '#F4F8FC', color: '#174A77' }}>
        {['计划选项', '完整尝试与独立核对', '人工工时 / 等待', '费用声明（分币种）', '登记'].map(label => <Typography key={label} variant="caption" sx={{ fontWeight: 600 }}>{label}</Typography>)}
      </Box>
      {configurationStageCodes.map(code => {
        const rows = records.filter(row => matchesConfigurationStep(row.pair_id, code))
        const attempts = rows.filter(row => row.current_revision)
        const accepted = attempts.filter(row => independentPassed(row, study)).length
        const completed = attempts.filter(row => row.attempt_status === 'completed').length
        const statuses = { failed: 0, refused: 0, not_run: 0 }
        for (const row of attempts) if (row.attempt_status !== 'completed') statuses[row.attempt_status] += 1
        const notAccepted = attempts.filter(row => row.attempt_status === 'completed' && !!row.quality_review && row.quality_review.quality_result !== 'accepted').length
        const labor = attempts.map(row => row.human_labor_minutes)
        const wait = attempts.map(row => row.wait_minutes !== null && row.time_basis.wait_minutes ? row.wait_minutes : null)
        return <Box key={code} sx={{ display: 'grid', gridTemplateColumns: { xs: 'minmax(0,1fr)', md: 'minmax(180px,1.1fr) minmax(220px,1.4fr) minmax(180px,1.1fr) minmax(150px,1fr) 96px' }, gap: { xs: 0.75, md: 1 }, px: 1, py: 1, borderBottom: '1px solid #E6EBF1', minWidth: 0 }}>
          <Box sx={{ minWidth: 0 }}><Typography variant="body2" sx={{ fontWeight: 600 }}>{configurationStageLabels[code]}</Typography><Typography variant="caption" sx={{ overflowWrap: 'anywhere' }}>{configurationOptionText(template.configuration[code])}</Typography></Box>
          <Box sx={{ minWidth: 0 }}>
            <Typography variant="body2">全部尝试 {attempts.length} · 含修订 {rows.length}</Typography>
            <Typography variant="caption" display="block">完成待核 {completed - accepted} · 独立通过 {accepted}</Typography>
            <Typography variant="caption" display="block">失败 {statuses.failed} · 拒答 {statuses.refused} · 未执行 {statuses.not_run}</Typography>
            {!!notAccepted && <Typography variant="caption" color="text.secondary" display="block">待核中含需修改 / 未通过 / 依据不足 {notAccepted} 条</Typography>}
            {!!rows.length && <RecordHistory rows={rows} study={study} participantName={participantName} />}
          </Box>
          <Box sx={{ minWidth: 0 }}><Typography variant="caption" display="block" sx={{ overflowWrap: 'anywhere' }}>人工：{timeText(labor)}</Typography><Typography variant="caption" display="block" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>等待另列：{timeText(wait)}</Typography></Box>
          <Typography variant="caption" sx={{ overflowWrap: 'anywhere' }}><Box component="span" sx={{ display: { xs: 'inline', md: 'none' } }}>费用声明：</Box>{costText(attempts, duplicateBills)}</Typography>
          <Button variant="outlined" size="small" sx={{ alignSelf: 'start', justifySelf: 'start', whiteSpace: 'nowrap' }} disabled={busy || !canRecord || !onRecordStep || study.status !== 'frozen'} onClick={() => { if (canRecord && !busy && study.status === 'frozen') onRecordStep?.(code, configurationPairId(code)) }}>登记本步工作</Button>
        </Box>
      })}
    </Box>
    {!!unassigned && <Alert severity="info">另有 {unassigned} 条记录未绑定九步配对标识，保留在研究完整队列中，未自动归入某一步。</Alert>}
    <Typography variant="caption" color="text.secondary">统计以当前不可变修订为准，所有旧修订可展开核对。人工包括主动工作、复核与返工，等待单列；未知不补零。费用为分币种声明，未认证或换算。独立通过仅指本条精确版本的人工质量声明。</Typography>
  </Stack></Paper>
}
export default ConfigurationPhasesPanel
