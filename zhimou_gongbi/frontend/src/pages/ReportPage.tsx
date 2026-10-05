import React, { useState, useEffect, useRef } from 'react'
import { Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Paper, Stack, TextField, Typography } from '@mui/material'
import { useNavigate, useSearchParams } from 'react-router-dom'
import PageHeader from '../components/common/PageHeader'
import PeriodSelector, { PROJECT_LEVEL_VALUE } from '../components/report/PeriodSelector'
import ReportEditor from '../components/report/ReportEditor'
import ReportSourcesPanel from '../components/report/ReportSourcesPanel'
import { workpointsApi } from '../api/workpoints'
import { reportsApi, type ReportCorrectionImpact } from '../api/reports'
import { useProject } from '../store/ProjectContext'
import { useAuth } from '../hooks/useAuth'
import { useUIContext } from '../store/UIContext'
import { useToastError } from '../hooks/useToastError'
import type { Workpoint } from '../types'
import { today } from '../utils/dateUtils'
import { reportWeekRangeOf } from '../utils/weekRange'

const ReportPage: React.FC<{ embedded?: boolean }> = ({ embedded = false }) => {
  const { currentProject } = useProject()
  const { canEditReports, user } = useAuth()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const { showSnackbar, setUnsavedChanges } = useUIContext()
  const toastError = useToastError()
  const [kind, setKind] = useState<'weekly' | 'monthly'>(params.get('period') === 'monthly' ? 'monthly' : 'weekly')
  const [date, setDate] = useState(params.get('date') || today())
  const [historyPeriod, setHistoryPeriod] = useState('')
  const [scope, setScope] = useState(params.get('workpoint_id') || PROJECT_LEVEL_VALUE)
  const [asOf, setAsOf] = useState(params.get('as_of') || '')
  const [factCutoff, setFactCutoff] = useState(params.get('fact_cutoff') || '')
  const [workpoints, setWorkpoints] = useState<Workpoint[]>([])
  const [reports, setReports] = useState<any[]>([])
  const [reportOwner, setReportOwner] = useState('')
  const [selectedId, setSelectedId] = useState(params.get('focus') || '')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)
  const [busy, setBusy] = useState(false)
  const busyRef = useRef(false)
  const draftText = useRef<{ id: string; data: Record<string, string> } | null>(null)
  const [dirty, setDirty] = useState(false)
  const [editorBusy, setEditorBusy] = useState(false)
  const [editorEpoch, setEditorEpoch] = useState(0)
  const [revisionOpen, setRevisionOpen] = useState(false)
  const [reason, setReason] = useState('')
  const [impact, setImpact] = useState<ReportCorrectionImpact | null>(null)
  const [impactError, setImpactError] = useState('')
  const [impactLoading, setImpactLoading] = useState(false)
  const [impactEpoch, setImpactEpoch] = useState(0)
  const normalized = date.length === 7 ? `${date}-01` : date
  const [configuredStart, configuredEnd] = reportWeekRangeOf(new Date(`${normalized || today()}T12:00:00`), currentProject?.weekly_report_end_weekday)
  const reportListScope = `${user?.id}:${currentProject?.id}:${kind}:${scope}`
  const scopedReports = reportOwner === reportListScope ? reports : []
  const focusedReport = selectedId ? scopedReports.find(r => r.id === selectedId) : undefined
  const period = (kind === 'weekly' ? focusedReport?.week_start : focusedReport?.month) || historyPeriod || (kind === 'weekly' ? configuredStart : date.slice(0, 7))
  const start = kind === 'weekly' ? period : configuredStart
  const end = kind === 'weekly' && start !== configuredStart ? focusedReport?.week_end || scopedReports.find(r => r.week_start === start)?.week_end || configuredEnd : configuredEnd
  const scopeKey = `${user?.id}:${currentProject?.id}:${kind}:${scope}:${period}:${asOf}:${factCutoff}`
  const activeScope = useRef(scopeKey)
  activeScope.current = scopeKey
  const request = useRef(0)
  useEffect(() => {
    if (!currentProject) return
    let alive = true
    workpointsApi.list(undefined, currentProject.id).then(r => { if (alive) setWorkpoints(r.data || []) }).catch(() => { if (alive) setWorkpoints([]) })
    return () => { alive = false }
  }, [currentProject?.id])
  useEffect(() => {
    if (!currentProject) { setReports([]); setLoading(false); return }
    let alive = true
    const token = ++request.current
    setLoading(true); setError(''); setReports([]); setDirty(false)
    const promise = kind === 'weekly' ? reportsApi.listWeekly(scope === PROJECT_LEVEL_VALUE ? undefined : scope, currentProject.id) : reportsApi.listMonthly(scope === PROJECT_LEVEL_VALUE ? undefined : scope, currentProject.id)
    promise.then(r => { if (alive && token === request.current) { setReports(r.data.filter(item => item.project_id === currentProject.id && (scope === PROJECT_LEVEL_VALUE ? !item.workpoint_id : item.workpoint_id === scope))); setReportOwner(reportListScope) } })
      .catch(() => { if (alive) setError('报告加载失败，请重试') })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [user?.id, currentProject?.id, kind, scope, reload])
  useEffect(() => () => { activeScope.current = '' }, [])
  const current = scopedReports.filter(r => kind === 'weekly' ? r.week_start === period : r.month === period).sort((a, b) => (b.revision_number || 1) - (a.revision_number || 1))
  const selected = selectedId ? current.find(r => r.id === selectedId) || null : current[0] || null
  const latest = current[0]
  const selectionKey = `${scopeKey}:${selected?.id || ''}`
  const activeSelection = useRef(selectionKey)
  activeSelection.current = selectionKey
  useEffect(() => {
    setImpact(null); setImpactError('')
    if (!selected) { setImpactLoading(false); return }
    let alive = true
    const key = selectionKey
    setImpactLoading(true)
    reportsApi.correctionImpact(kind, selected.id).then(response => {
      if (alive && key === activeSelection.current) setImpact(response.data)
    }).catch(() => { if (alive && key === activeSelection.current) setImpactError('更正影响查询失败；尚不能确认该版本是否受影响。') })
      .finally(() => { if (alive && key === activeSelection.current) setImpactLoading(false) })
    return () => { alive = false }
  }, [selectionKey, kind, impactEpoch, reload])
  useEffect(() => () => { activeSelection.current = '' }, [])
  const correctionIds = new Set(impact?.corrections.map(item => item.id) || [])
  const coveredRevision = current.find(r => r.id !== selected?.id && r.ledger_snapshot?.correction &&
    correctionIds.size > 0 && [...correctionIds].every(id => r.ledger_snapshot.records.some((item: { source_kind: string; source_id: string }) => item.source_kind === 'actual_entry' && item.source_id === id)))
  const pendingManual = impact?.affected && !coveredRevision && latest?.status === 'draft'
  const periods = [...new Set(scopedReports.map(r => kind === 'weekly' ? r.week_start : r.month))].sort().reverse()
  useEffect(() => { setUnsavedChanges(dirty || editorBusy || busy, undefined, editorBusy || busy ? { message: '报告或 AI 建议正在处理中，请等待完成后离开。', blocked: true } : undefined); return () => setUnsavedChanges(false) }, [dirty, editorBusy, busy, setUnsavedChanges])
  useEffect(() => { const guard = (e: BeforeUnloadEvent) => { if (dirty) { e.preventDefault(); e.returnValue = '' } }; window.addEventListener('beforeunload', guard); return () => window.removeEventListener('beforeunload', guard) }, [dirty])
  const canLeave = () => !busyRef.current && !editorBusy && (!dirty || window.confirm('当前正文有未保存修改，确定离开并放弃这些修改？'))
  const change = (fn: () => void) => { if (canLeave()) { if (dirty) setEditorEpoch(v => v + 1); setDirty(false); setSelectedId(''); fn() } }
  const generate = async () => {
    if (!currentProject || !canEditReports || busyRef.current || editorBusy) return
    const key = activeScope.current
    busyRef.current = true; setBusy(true)
    try {
      if (dirty) {
        const pendingText = draftText.current
        if (!selected || selected.status !== 'draft' || !pendingText || pendingText.id !== selected.id) throw new Error('当前编辑尚未就绪，请稍后重试；内容仍保留')
        if (kind === 'weekly') await reportsApi.updateWeekly(selected.id, pendingText.data)
        else await reportsApi.updateMonthly(selected.id, pendingText.data)
        if (key !== activeScope.current) return
        setDirty(false)
      }
      const cutoffs = { as_of: asOf || undefined, fact_cutoff: factCutoff || undefined }
      const r = kind === 'weekly' ? await reportsApi.generateWeekly(start, scope === PROJECT_LEVEL_VALUE ? undefined : scope, currentProject.id, true, cutoffs) : await reportsApi.generateMonthly(period, scope === PROJECT_LEVEL_VALUE ? undefined : scope, currentProject.id, true, cutoffs)
      if (key === activeScope.current) { setSelectedId(r.data.id); setReload(v => v + 1); showSnackbar('本期草稿已准备，已保存的人工段落保留', 'success') }
    } catch (e) { if (key === activeScope.current) toastError(e, '生成失败') }
    finally { busyRef.current = false; setBusy(false) }
  }
  const revise = async () => {
    if (!selected || !canEditReports || busyRef.current || reason.trim().length < 3) return
    const key = activeScope.current
    busyRef.current = true; setBusy(true)
    try {
      const r = await reportsApi.createRevision(kind, selected.id, reason.trim())
      if (key === activeScope.current) { setRevisionOpen(false); setReason(''); setSelectedId(r.data.id); setReload(v => v + 1); showSnackbar('修订草稿已创建，继承原统计和来源；重算须另行确认', 'success') }
    } catch (e) { if (key === activeScope.current) toastError(e, '创建修订失败') }
    finally { busyRef.current = false; setBusy(false) }
  }
  const download = async (format: 'package' | 'excel') => {
    if (!selected || busyRef.current) return
    const key = activeSelection.current
    busyRef.current = true; setBusy(true)
    try { if (format === 'package') await reportsApi.downloadPackage(kind, selected.id, () => key === activeSelection.current); else await reportsApi.downloadExcel(kind, selected.id, () => key === activeSelection.current); if (key === activeSelection.current) showSnackbar('已开始下载所选版本', 'success') }
    catch (e) { if (key === activeSelection.current) toastError(e, '下载失败') }
    finally { busyRef.current = false; setBusy(false) }
  }
  const scopeName = scope === PROJECT_LEVEL_VALUE ? '项目汇总' : workpoints.find(w => w.id === scope)?.name || '所选分项'
  const sourceReturnParams = new URLSearchParams(params)
  sourceReturnParams.set('period', kind); sourceReturnParams.set('date', normalized); sourceReturnParams.set('workpoint_id', scope)
  if (selected) sourceReturnParams.set('focus', selected.id)
  const sourceReturnTo = `/project-control/reports?${sourceReturnParams}`
  return <Box>
    {!embedded && <PageHeader title="报告交付" subtitle="本期、年度与开累产值；工程量和其他事项按需要下钻" />}
    <Paper variant="outlined" sx={{ p: 2, mb: 2 }}>
      <PeriodSelector disabled={busy || editorBusy} periodType={kind} onPeriodTypeChange={next => change(() => { setKind(next); setHistoryPeriod('') })} dateValue={date} onDateChange={next => change(() => { setDate(next || today()); setHistoryPeriod('') })} workpointId={scope} onWorkpointChange={next => change(() => { setScope(next); setHistoryPeriod('') })} workpoints={workpoints} />
      {canEditReports && <Box component="details" sx={{ mt: 1 }}><Typography component="summary" variant="caption" sx={{ cursor: 'pointer' }}>生成截点（可选；默认整个周期与当前已知事实）</Typography><Stack direction={{ xs: 'column', sm: 'row' }} gap={1.5} sx={{ mt: 1 }}>
        <TextField size="small" type="date" label="报告发生截至" value={asOf} onChange={e => change(() => setAsOf(e.target.value))} disabled={busy || editorBusy} InputLabelProps={{ shrink: true }} helperText="须在所选周期内；已有版本仍显示原冻结截点" />
        <TextField size="small" label="报告事实截点（含时区）" value={factCutoff} onChange={e => change(() => setFactCutoff(e.target.value))} disabled={busy || editorBusy} placeholder="2026-10-05T09:00:00+01:00" helperText="留空采用当前已知事实；不会修改已有提交件" sx={{ minWidth: { sm: 340 } }} />
      </Stack></Box>}
      <Stack direction="row" gap={1.5} alignItems="center" flexWrap="wrap" sx={{ pt: 1.5, borderTop: '1px solid', borderColor: 'divider' }}>
        <Box sx={{ flex: 1, minWidth: 220 }}>
          <Typography fontWeight={700}>{kind === 'weekly' ? `${start} ～ ${end}` : period}</Typography>
          <Typography variant="body2" color="text.secondary">{scopeName} · {current.length ? `${current.length} 个版本` : '尚未生成'}</Typography>
        </Box>
        <TextField select size="small" label="查看已有周期" disabled={busy || editorBusy} value="" onChange={e => change(() => { setDate(kind === 'weekly' ? e.target.value : `${e.target.value}-01`); setHistoryPeriod(e.target.value) })} sx={{ minWidth: 160 }}><MenuItem value="">选择周期</MenuItem>{periods.map(p => <MenuItem value={p} key={p}>{p}</MenuItem>)}</TextField>
        {canEditReports && latest?.status !== 'submitted' && <Button variant={selected ? 'outlined' : 'contained'} disabled={busy || editorBusy || loading || !currentProject || (kind === 'weekly' && start !== configuredStart)} onClick={generate}>{busy ? '处理中…' : latest ? '按当前事实重算草稿' : '生成本期草稿'}</Button>}
      </Stack>
      {kind === 'weekly' && start !== configuredStart && <Typography variant="caption" color="text.secondary">当前查看历史报告原周期。按现项目周界生成新件时，请重新选择日期。</Typography>}
    </Paper>
    {error && <Alert severity="error" action={<Button onClick={() => setReload(v => v + 1)}>重试</Button>} sx={{ mb: 2 }}>{error}</Alert>}
    {!canEditReports && <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>{user?.role === 'viewer' ? '领导只读账号可查看已提交报告及冻结来源。' : '当前账号可核对与下载；报告编制与提交由项目管理岗位办理。'}</Typography>}
    {loading ? <Stack direction="row" gap={1}><CircularProgress size={18} />正在查找本期报告…</Stack> : !selected ? <Paper variant="outlined" sx={{ p: 4 }}><Typography fontWeight={600}>{selectedId ? '所选版本不在当前范围；未替换为其他版本' : '本期尚无报告'}</Typography><Typography color="text.secondary" variant="body2" sx={{ mt: 1 }}>选择已有周期查看历史件{canEditReports ? '，或生成本期草稿开始核对' : '；请项目管理岗位准备本期报告'}。</Typography></Paper> : <Box>
      <Paper variant="outlined" sx={{ p: 2, mb: 2 }}>
        <Stack direction="row" gap={1.5} alignItems="center" flexWrap="wrap">
          <Typography fontWeight={700}>{kind === 'weekly' ? '周报' : '月报'}</Typography>
          <TextField select size="small" label="报告版本" disabled={busy || editorBusy} value={selected.id} onChange={e => change(() => setSelectedId(e.target.value))} sx={{ minWidth: 170 }}>{current.map(r => <MenuItem key={r.id} value={r.id}>v{r.revision_number || 1} · {r.status === 'submitted' ? '已提交' : '草稿'}</MenuItem>)}</TextField>
          <Chip size="small" variant="outlined" color={selected.status === 'submitted' ? 'success' : 'default'} label={selected.status === 'submitted' ? '已提交 · 只读' : '草稿 · 待核对'} />
          <Box sx={{ flex: 1 }} />
          {canEditReports && selected.status === 'submitted' && selected.id === latest?.id && <Button variant="contained" disabled={busy} onClick={() => { setReason(''); setRevisionOpen(true) }}>创建修订</Button>}
          {user?.role !== 'viewer' && <Button variant="outlined" disabled={busy} onClick={() => download('excel')}>下载 Excel</Button>}
          {user?.role !== 'viewer' && <Button variant="text" disabled={busy || editorBusy || dirty} onClick={() => navigate(`/project-control/ledger?${new URLSearchParams({ view: 'effects', purpose: 'report', from: `/project-control/reports?${new URLSearchParams({ period: kind, date: normalized, workpoint_id: scope, focus: selected.id })}` })}`)}>记录本次使用效果</Button>}
          {user?.role !== 'viewer' && <Button variant="outlined" disabled={busy} onClick={() => download('package')}>下载完整证据包（含 manifest）</Button>}
        </Stack>
        {selected.revision_reason && <Typography variant="body2" color="text.secondary" sx={{ mt: 1.5 }}>修订原因：{selected.revision_reason}</Typography>}
        {dirty && <Typography variant="caption" color="warning.main" sx={{ mt: 1, display: 'block' }}>正文尚有未保存修改；下载内容以已保存版本为准。</Typography>}
      </Paper>
      {impactLoading && <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>正在核对实绩更正影响…</Typography>}
      {impactError && <Alert severity="warning" sx={{ mb: 2 }} action={<Button onClick={() => setImpactEpoch(v => v + 1)}>重试影响查询</Button>}>{impactError}</Alert>}
      {impact?.affected && <Alert severity="warning" sx={{ mb: 2 }}>
        <Typography variant="body2" fontWeight={600}>该版本受实绩更正影响，原数字与来源保留。</Typography>
        {impact.corrections.map(item => <Typography key={item.id} variant="caption" component="div" sx={{ overflowWrap: 'anywhere' }}>{item.reason || '已发布更正'} · {item.released_at} · {item.id}</Typography>)}
        {coveredRevision ? <Button disabled={busy || editorBusy} onClick={() => change(() => setSelectedId(coveredRevision.id))}>查看已重算修订 v{coveredRevision.revision_number}</Button> : <Typography variant="body2" sx={{ mt: 0.5 }}>{pendingManual ? '已有未提交人工修订，内容已保留且未自动重算。请核对后显式按当前事实重算草稿。' : '未发现覆盖本次更正的新修订；请项目管理岗位创建修订并显式重算。'}</Typography>}
      </Alert>}
      <ReportEditor key={`${kind}:${selected.id}:${editorEpoch}`} report={selected} type={kind} onSaved={() => { setDirty(false); setReload(v => v + 1) }} readOnly={!canEditReports || busy} showExport={false} onDirtyChange={setDirty} onBusyChange={setEditorBusy} onDraftChange={(data, id) => { draftText.current = { id, data } }} sourceReturnTo={sourceReturnTo}
        sourcePanel={<ReportSourcesPanel key={`${kind}:${selected.id}`} kind={kind} reportId={selected.id} returnTo={sourceReturnTo} valueReport={!!selected.ledger_snapshot?.value_report} />} />
    </Box>}
    <Dialog open={revisionOpen} onClose={() => !busy && setRevisionOpen(false)} maxWidth="sm" fullWidth><DialogTitle>创建新的报告修订</DialogTitle><DialogContent><Typography variant="body2" sx={{ mb: 2 }}>保留原件，复制其冻结统计、来源和正文为新草稿。普通修订不会改用当前事实；需更新量值时再显式确认重算。</Typography><TextField autoFocus fullWidth multiline minRows={3} label="修订原因（至少 3 字）" value={reason} onChange={e => setReason(e.target.value)} inputProps={{ maxLength: 500 }} /></DialogContent><DialogActions><Button disabled={busy} onClick={() => setRevisionOpen(false)}>取消</Button><Button variant="contained" disabled={busy || reason.trim().length < 3} onClick={revise}>{busy ? '创建中…' : '创建修订草稿'}</Button></DialogActions></Dialog>
  </Box>
}
export default ReportPage
