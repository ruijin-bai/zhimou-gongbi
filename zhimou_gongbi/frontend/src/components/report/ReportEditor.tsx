import React, { useState, useEffect, useRef } from 'react'
import {
  Box, TextField, Button, Grid, Paper, Typography,
  Alert, Tabs, Tab, Stack,
} from '@mui/material'
import SaveIcon from '@mui/icons-material/Save'
import SendIcon from '@mui/icons-material/Send'
import FileDownloadIcon from '@mui/icons-material/FileDownload'
import type { WeeklyReport, MonthlyReport } from '../../types'
import { reportsApi, reportSourcesApi } from '../../api/reports'
import { summarizeIntegrity, canSubmitReportFacts } from '../../utils/reportSources'
import LedgerSnapshotPanel from './LedgerSnapshotPanel'
import PlanComparisonPanel from './PlanComparisonPanel'
import ProgressMetricsPanel from './ProgressMetricsPanel'
import DataCompletenessAlert from './DataCompletenessAlert'
import IssuesBreakdownPanel from './IssuesBreakdownPanel'
import WorkpointBreakdownPanel from './WorkpointBreakdownPanel'
import EvidencePanel from './EvidencePanel'
import AINarrativePanel from './AINarrativePanel'
import { colors } from '../../theme/tokens'
import { ValueReportPanel, ReportFactDetails } from './ValueReportPanel'
import { useAuth } from '../../hooks/useAuth'
import ReportFieldNotesPanel from './ReportFieldNotesPanel'

interface Props {
  report: WeeklyReport | MonthlyReport | null
  type: 'weekly' | 'monthly'
  onSaved?: () => void
  readOnly?: boolean
  showExport?: boolean
  onDirtyChange?: (dirty: boolean) => void
  sourcePanel?: React.ReactNode
  sourceReturnTo?: string
  onBusyChange?: (busy: boolean) => void
  onDraftChange?: (data: Record<string, string>, reportId: string) => void
}

const ReportEditor: React.FC<Props> = ({ report, type, onSaved, readOnly = false, showExport = true, onDirtyChange, sourcePanel, sourceReturnTo, onBusyChange, onDraftChange }) => {
  const { user } = useAuth()
  const [data, setData] = useState<Record<string, string>>({})
  const originalData = useRef<Record<string, string>>({})
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [tab, setTab] = useState('body')
  const [assistantOpen, setAssistantOpen] = useState(false)
  const [assistantBusy, setAssistantBusy] = useState(false)
  useEffect(() => { onBusyChange?.(saving || assistantBusy) }, [saving, assistantBusy, onBusyChange])
  useEffect(() => () => { onBusyChange?.(false) }, [onBusyChange])
  const actionInFlight = useRef(false)
  const activeReport = useRef('')
  activeReport.current = report ? `${type}:${report.id}` : ''

  useEffect(() => {
    activeReport.current = report ? `${type}:${report.id}` : ''
    setError('')
    if (report) {
      const initial = {
        progress: report.progress || '',
        personnel_summary: report.personnel_summary || '',
        machinery_summary: report.machinery_summary || '',
        materials_summary: report.materials_summary || '',
        issues_summary: report.issues_summary || '',
        next_week_plan: type === 'weekly' ? (report as WeeklyReport).next_week_plan || '' : '',
        next_month_plan: type === 'monthly' ? (report as MonthlyReport).next_month_plan || '' : '',
      }
      originalData.current = initial
      setData(initial)
    }
    return () => { activeReport.current = '' }
  }, [report, type])

  useEffect(() => { onDirtyChange?.(JSON.stringify(data) !== JSON.stringify(originalData.current)) }, [data, onDirtyChange])
  useEffect(() => { if (report) onDraftChange?.({ ...data }, report.id) }, [data, report?.id, onDraftChange])

  const handleChange = (field: string, value: string) => {
    if (readOnly || report?.status === 'submitted' || actionInFlight.current) return
    setData((prev) => ({ ...prev, [field]: value }))
  }

  const persistReport = async (submit: boolean) => {
    if (readOnly || !report || report.status === 'submitted' || actionInFlight.current || assistantBusy) return
    const scope = activeReport.current
    actionInFlight.current = true
    setSaving(true)
    setError('')
    let stage = '保存'
    try {
      if (submit) {
        stage = '来源核验'
        const [response, impact] = await Promise.all([reportSourcesApi.integrity(type, report.id, true), reportsApi.correctionImpact(type, report.id)])
        if (scope !== activeReport.current) return
        if (impact.data.affected) {
          setError('未提交：该稿仍受已发布实绩更正影响。正文已保留，请核对后显式重算草稿。')
          return
        }
        const integrity = summarizeIntegrity(response.data)
        if (!canSubmitReportFacts(response.data)) {
          setError(`未提交：${integrity.reasons.join('；')}。正文仍保留；请核对来源并显式重算草稿。`)
          return
        }
        stage = '保存'
      }
      if (type === 'weekly') {
        await reportsApi.updateWeekly(report.id, data)
      } else {
        await reportsApi.updateMonthly(report.id, data)
      }
      // 切换报表后，旧请求不能继续提交或刷新新报表。
      if (scope !== activeReport.current) return
      if (submit) {
        stage = '提交'
        if (type === 'weekly') await reportsApi.submitWeekly(report.id)
        else await reportsApi.submitMonthly(report.id)
      }
      if (scope !== activeReport.current) return
      onSaved?.()
    } catch (err: any) {
      if (scope === activeReport.current) {
        const detail = err?.response?.data?.message || err?.message || '请稍后重试'
        setError(`${stage}失败：${detail}。${stage === '提交' ? '已保存的草稿仍保留，请刷新状态后重试。' : '未提交报表，编辑内容仍保留。'}`)
      }
    } finally {
      actionInFlight.current = false
      setSaving(false)
    }
  }

  // 材料栏现场常被填成工程量（m³）。报表必须正名，不能把 m³ 标成「材料使用」。
  const materialsLabel =
    report?.materials_kind === 'quantity'
      ? '工程量（日报「材料使用」栏填报值）'
      : report?.materials_kind === 'mixed'
        ? '材料使用 / 工程量（混合填报）'
        : '材料使用'

  const fields = [
    { key: 'progress', label: '进展摘要', rows: 4 },
    { key: 'personnel_summary', label: '人员投入', rows: 3 },
    { key: 'machinery_summary', label: '机械投入', rows: 3 },
    { key: 'materials_summary', label: materialsLabel, rows: 3 },
    { key: 'issues_summary', label: '问题汇总', rows: 3 },
    { key: type === 'weekly' ? 'next_week_plan' : 'next_month_plan', label: type === 'weekly' ? '下周计划' : '下月计划', rows: 3 },
  ]

  if (!report) return null

  const periodLabel = type === 'weekly' ? '本周' : '本月'

  const locked = readOnly || report.status === 'submitted'
  const valueReport = report.value_report || report.ledger_snapshot?.value_report
  const physical = report.physical_progress || report.ledger_snapshot?.physical_progress
  const resources = report.resource_observations || report.ledger_snapshot?.resource_observations
  const mainFields = valueReport ? [
    { key: 'progress', label: '管理说明（可直接编辑）', rows: 3 },
    { key: type === 'weekly' ? 'next_week_plan' : 'next_month_plan', label: '下期事项（可选）', rows: 2 },
  ] : fields
  const section = (title: string, content: React.ReactNode, hint?: string) => (
    <Box sx={{ p: 2, mb: 2, border: '1px solid', borderColor: 'divider', borderRadius: 1, bgcolor: colors.surface }}>
      <Typography variant="subtitle2" fontWeight={700} sx={{ mb: hint ? 0.5 : 1.5 }}>{title}</Typography>
      {hint && <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>{hint}</Typography>}
      {content}
    </Box>
  )
  return <Box>
    {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
    {!valueReport && <DataCompletenessAlert periodLabel={periodLabel} expectedDays={report.expected_days} reportedDays={report.reported_days} missingDates={report.missing_dates} />}
    {(report as WeeklyReport).period_basis === 'legacy_period' && <Alert severity="info" sx={{ mb: 2 }}>此历史周报保持原期间；标准周一起点为 {(report as WeeklyReport).canonical_week_start}，原件未改名或覆盖。</Alert>}
    <Paper variant="outlined" sx={{ mb: 2 }}>
      <Tabs value={tab} onChange={(_, next) => setTab(next)} variant="scrollable" scrollButtons="auto" aria-label="报告核对内容">
        <Tab disabled={saving || assistantBusy} value="body" label="报告正文" />
        <Tab disabled={saving || assistantBusy} value="checks" label={valueReport ? '工程量与管理详情' : '汇总核对'} />
        <Tab disabled={saving || assistantBusy} value="sources" label="来源与可选附件" />
      </Tabs>
    </Paper>
    <Box sx={{ display: tab === 'body' ? 'block' : 'none' }}>
      {valueReport && <ValueReportPanel value={valueReport} type={type} />}
      {!!report.ledger_snapshot?.preserved_manual_fields?.length && <Alert severity="info" sx={{ mb: 2 }}>重生成已保留人工修改的段落；计算表采用本次截点的新值。</Alert>}
      {!!report.ledger_snapshot?.value_changes?.length && <Box component="details" sx={{ mb: 2 }}><Typography component="summary" variant="body2" sx={{ cursor: 'pointer' }}>查看重生成金额变化</Typography>
        {report.ledger_snapshot.value_changes.map(row => <Typography key={row.metric} variant="body2">{({ period: '本期', annual: '年度', cumulative: '开累' })[row.metric]}：{row.previous.map(v => `${v.amount ?? '未知'} ${v.currency}`).join('；') || '未提供'} → {row.current.map(v => `${v.amount ?? '未知'} ${v.currency}`).join('；') || '未提供'}</Typography>)}
      </Box>}
      <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mb: 1.5 }}>
        <Box><Typography fontWeight={700}>{type === 'weekly' ? '周报正文' : '月报正文'}</Typography><Typography variant="body2" color="text.secondary">{locked ? '已保存正文，可选中复制。' : '核对事实后修改正文，保存草稿或提交本版本。'}</Typography></Box>
        <Button variant={assistantOpen ? 'outlined' : 'text'} disabled={saving || assistantBusy} onClick={() => setAssistantOpen(v => !v)}>AI 综述与计划建议</Button>
      </Stack>
      <Grid container spacing={2}>
        <Grid item xs={12} lg={assistantOpen ? 8 : 12}>
          <Paper variant="outlined" sx={{ p: 2.5 }}>
            <Grid container spacing={2.5}>
              {mainFields.map((field, i) => <Grid item xs={12} md={!valueReport && (i === 1 || i === 2) ? 6 : 12} key={field.key}>
                <Typography component="label" htmlFor={`report-field-${field.key}`} variant="body2" fontWeight={600} sx={{ display: 'block', mb: 0.75 }}>{field.label}</Typography>
                <TextField id={`report-field-${field.key}`} fullWidth size="small" multiline minRows={field.rows} maxRows={10} value={data[field.key] || ''} onChange={e => handleChange(field.key, e.target.value)} disabled={saving}
                  InputProps={{ readOnly: locked }} inputProps={{ 'aria-label': field.label }}
                  helperText={field.key === 'personnel_summary' ? '原资源计数口径；无人员身份和工时依据，不认证为人天。' : field.key === 'machinery_summary' ? '原资源计数口径；无设备身份和班次依据，不认证为台班。' : undefined}
                  sx={{ '& .MuiOutlinedInput-root': { bgcolor: locked ? colors.surfaceAlt : colors.surface } }} />
              </Grid>)}
            </Grid>
            {valueReport && <Box component="details" sx={{ mt: 2 }}><Typography component="summary" variant="body2" sx={{ cursor: 'pointer' }}>补充事项与资源原文（可选）</Typography>
              <Stack spacing={2} sx={{ mt: 2 }}>{fields.filter(field => !mainFields.some(main => main.key === field.key)).map(field => <TextField key={field.key} fullWidth size="small" multiline minRows={2} maxRows={8} label={field.label}
                value={data[field.key] || ''} onChange={e => handleChange(field.key, e.target.value)} disabled={saving} InputProps={{ readOnly: locked }} />)}</Stack>
            </Box>}
          </Paper>
        </Grid>
        {assistantOpen && <Grid item xs={12} lg={4}><AINarrativePanel reportId={report.id} type={type} narrative={report.ai_narrative} sourceReturnTo={sourceReturnTo} disabled={locked || saving} onBusyChange={setAssistantBusy} onApplySummary={text => { if (!data.progress.trim() || window.confirm('用 AI 综述替换现有进展摘要？采用后仍可人工修改，保存前请核对。')) handleChange('progress', text) }} onApplyNextPlan={text => handleChange(type === 'weekly' ? 'next_week_plan' : 'next_month_plan', text)} /></Grid>}
      </Grid>
    </Box>
    {tab === 'checks' && <Box>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>以下汇总属于当前报告版本；核对本期数据后，再回到正文完成编制。</Typography>
      {valueReport ? <ReportFactDetails value={valueReport} physical={physical} resources={resources} /> : report.ledger_snapshot ? <LedgerSnapshotPanel snapshot={report.ledger_snapshot} /> : <>
        <Alert severity="warning" sx={{ mb: 2 }}>历史报告未保存账本统计快照，以下为原件口径；未知币种与来源不得补认，需在新修订中显式重算。</Alert>
        {section('工程量与产值', <ProgressMetricsPanel periodLabel={periodLabel} completionPercent={report.completion_percent} completionPercentStart={report.completion_percent_start} progressDelta={report.progress_delta} totalQuantity={report.total_quantity} quantityUnit={report.quantity_unit} cumulativeQuantity={report.cumulative_quantity} contractQuantity={report.contract_quantity} totalOutputValue={report.total_output_value} cumulativeOutputValue={report.cumulative_output_value} contractValue={report.contract_value} showContractRatio={!!report.workpoint_id} />)}
        {section('计划兑现', <PlanComparisonPanel status={report.plan_status} items={report.plan_comparison} targetQuantity={report.target_quantity} targetOutputValue={report.target_output_value} quantityRate={report.plan_quantity_rate} outputRate={report.plan_output_rate} periodLabel={periodLabel} />, '逐分项核对计划与实际，避免不同单位工程量相加。')}
        {section('分项汇总', <WorkpointBreakdownPanel breakdown={report.workpoint_breakdown} periodLabel={periodLabel} />)}
      </>}
      {section('现场问题', <IssuesBreakdownPanel stats={report.issue_stats} periodLabel={periodLabel} />)}
    </Box>}
    {tab === 'sources' && <Box>
      <ReportFieldNotesPanel notes={report.ledger_snapshot?.field_notes} returnTo={sourceReturnTo} />
      {sourcePanel || <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>来源清单请在报告交付页面核对。</Typography>}
      {section('报告影像附件', <EvidencePanel reportId={report.id} type={type} evidence={report.evidence} disabled={saving} showDownload={user?.role !== 'viewer'} />, '照片与附件可选；已提交版本保持只读。')}
    </Box>}
    {(!locked || showExport) && <Paper variant="outlined" sx={{ position: 'sticky', bottom: 0, zIndex: 2, p: 1.5, mt: 2, borderColor: 'divider' }}>
      <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap">
        <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>{locked ? '所选版本已提交' : '提交会自动保存当前正文。AI 正在生成时，请等待生成完成。'}</Typography>
        {showExport && <Button variant="outlined" startIcon={<FileDownloadIcon />} onClick={async () => { try { await reportsApi.downloadPackage(type, report.id) } catch { setError('下载失败，请稍后重试。') } }}>下载完整证据包（含 manifest）</Button>}
        {!locked && <Button variant="outlined" startIcon={<SaveIcon />} onClick={() => persistReport(false)} disabled={saving || assistantBusy}>{saving ? '保存中...' : '保存草稿'}</Button>}
        {!locked && <Button variant="contained" startIcon={<SendIcon />} onClick={() => persistReport(true)} disabled={saving || assistantBusy}>{saving ? '处理中...' : '提交'}</Button>}
      </Stack>
    </Paper>}
  </Box>
}
export default ReportEditor
