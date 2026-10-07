/** DataAssetsPage — 已审核施工记录的结构化台账与配置化统计。 */
import ReturnToContext from '../components/common/ReturnToContext'
import React, { useCallback, useEffect, useState, useRef } from 'react'
import { Alert, Box, Button, Accordion, AccordionSummary, AccordionDetails, Checkbox, FormControlLabel, Paper, TextField, Typography } from '@mui/material'
import DataTable from '../components/common/DataTable'
import RefreshIcon from '@mui/icons-material/Refresh'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import PageHeader from '../components/common/PageHeader'
import WorkpointPicker from '../components/common/WorkpointPicker'
import ProvenancePanel from '../components/provenance/ProvenancePanel'
import { useProject } from '../store/ProjectContext'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { dataAssetsApi } from '../api/dataAssets'
import { dailyLogsApi } from '../api/dailyLogs'
import { workpointsApi } from '../api/workpoints'
import type { DataAssetOverview, Workpoint } from '../types'
import { useToastError } from '../hooks/useToastError'
import { exportApi } from '../api/export'
import { ledgerAmountText, ledgerSourceLabel } from '../utils/ledgerLabels'
import { getLiveToken } from '../api/client'
import { validateArchiveDownload } from '../utils/downloadArtifact'

const display = (value: any) => Array.isArray(value) ? value.join('、') : value === true ? '是' : value === false ? '否' : (value ?? '—')

const DataAssetsPage: React.FC<{ embedded?: boolean }> = ({ embedded = false }) => {
  const { currentProject, projectKey } = useProject()
  const [searchParams] = useSearchParams()
  const toastError = useToastError()
  const navigate = useNavigate()
  const [data, setData] = useState<DataAssetOverview | null>(null)
  const [workpoints, setWorkpoints] = useState<Workpoint[]>([])
  const [workpointId, setWorkpointId] = useState(() => searchParams.get('workpoint_id') || '')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [factCutoff, setFactCutoff] = useState('')
  const request = useRef(0)
  const scope = `${currentProject?.id || ''}:${projectKey}:${workpointId}:${dateFrom}:${dateTo}:${factCutoff}`
  const currentScope = useRef(scope)
  currentScope.current = scope
  const [loading, setLoading] = useState(false)
  const [exporting, setExporting] = useState(false)
  const exportBusy = useRef(false)
  const mounted = useRef(true)
  useEffect(() => { mounted.current = true; return () => { mounted.current = false } }, [])
  const [page, setPage] = useState(0)
  const [showFields, setShowFields] = useState(false)
  const rowsPerPage = 25
  // 内容留底覆盖率：「你的数据有多少是可举证的」（回答"数据有没有被改过"）
  const [archive, setArchive] = useState<{
    total: number; intact: number; tampered: number; unsigned: number; coverage_percent: number
  } | null>(null)

  const load = useCallback(async () => {
    const ticket = ++request.current
    const fresh = () => ticket === request.current && scope === currentScope.current
    if (!currentProject?.id) { setData(null); return }
    setLoading(true)
    setData(null)
    try {
      const res = await dataAssetsApi.overview({ project_id: currentProject?.id, workpoint_id: workpointId || undefined, date_from: dateFrom || undefined, date_to: dateTo || undefined, fact_cutoff: factCutoff || undefined })
      if (!fresh()) return
      setData(res.data)
      setPage(0)
    } catch (err) {
      if (fresh()) toastError(err, '加载数据资产失败')
    } finally { if (fresh()) setLoading(false) }
  }, [currentProject?.id, workpointId, dateFrom, dateTo, factCutoff, scope, toastError])

  // 留底统计与台账筛选无关，按项目单独取；失败静默（不阻断台账）
  useEffect(() => {
    if (!currentProject?.id) { setArchive(null); return }
    let alive = true
    dailyLogsApi.verificationSummary(currentProject.id)
      .then((res) => { if (alive) setArchive(res.data || null) })
      .catch(() => { if (alive) setArchive(null) })
    return () => { alive = false }
  }, [currentProject?.id, projectKey])

  useEffect(() => { load(); return () => { request.current += 1 } }, [load, projectKey])
  useEffect(() => { setWorkpointId(searchParams.get('workpoint_id') || '') }, [searchParams])
  useEffect(() => {
    if (!currentProject?.id) return
    let alive = true
    setWorkpoints([])
    workpointsApi.list(undefined, currentProject.id).then((res) => { if (alive) setWorkpoints(res.data || []) }).catch(() => { if (alive) setWorkpoints([]) })
    return () => { alive = false }
  }, [currentProject?.id, projectKey])

  const downloadEvidence = async () => {
    if (!currentProject || exportBusy.current) return
    if (dateFrom && dateTo && dateFrom > dateTo) { toastError(new Error('开始日期不能晚于结束日期')); return }
    const capturedScope = scope
    const token = getLiveToken()
    const fresh = () => mounted.current && currentScope.current === capturedScope && token === getLiveToken()
    exportBusy.current = true
    setExporting(true)
    try {
      const blob = await exportApi.evidencePackage({ project_id: currentProject.id, workpoint_id: workpointId || undefined, date_from: dateFrom || undefined, date_to: dateTo || undefined, record_scope: 'approved_records', fact_cutoff: factCutoff || undefined })
      await validateArchiveDownload(blob)
      if (!fresh()) return
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `${currentProject.code || 'project'}_approved_records.zip`
      link.click()
      URL.revokeObjectURL(url)
    } catch (err) { if (fresh()) toastError(err, '导出证据包失败') } finally { exportBusy.current = false; setExporting(false) }
  }

  const ledgerColumns = [
    { key: 'date', label: '日期' },
    { key: 'workpoint_name', label: '分项' },
    { key: 'crew', label: '班组', render: (r: any) => r.crew || '—' },
    { key: 'quantity_done', label: '已入账净量', render: (r: any) => `${r.quantity_done ?? '—'} ${r.quantity_unit || ''}` },
    { key: 'daily_output_value', label: '已入账产值', render: (r: any) => ledgerAmountText(r.daily_output_value, r.currency) },
    { key: 'source_kind', label: '来源', render: (r: any) => ledgerSourceLabel(r.source_kind) },
    ...(showFields ? data?.fields || [] : []).map((field) => ({
      key: field.key,
      label: field.unit ? `${field.label}（${field.unit}）` : field.label,
      render: (r: any) => display(r.field_values[field.key]),
    })),
  ]

  return <Box><ReturnToContext />
    {!embedded && <PageHeader title="施工台账" subtitle="按分项和日期核对已审核记录，回查原始日报和现场影像。" />}
    <Paper sx={{ p: 2, mb: 2, display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center' }}>
      {/* 原为 602 项平铺下拉且无搜索；改用统一选择器（可搜索 + 层级路径） */}
      <WorkpointPicker
        workpoints={workpoints}
        value={workpointId}
        onChange={setWorkpointId}
        label="分项"
        allowEmpty
        emptyLabel="全部分项"
        sx={{ minWidth: { xs: '100%', sm: 300 } }}
      />
      <TextField size="small" label="开始日期" type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} InputLabelProps={{ shrink: true }} />
      <TextField size="small" label="结束日期" type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} InputLabelProps={{ shrink: true }} />
      <TextField size="small" label="已知事实截至（UTC）" type="date" value={factCutoff} onChange={(e) => setFactCutoff(e.target.value)} InputLabelProps={{ shrink: true }} />
      <Button variant="outlined" startIcon={<RefreshIcon />} onClick={load} disabled={loading}>{loading ? '刷新中…' : '刷新'}</Button>
      <Button variant="contained" onClick={downloadEvidence} disabled={!currentProject || exporting}>{exporting ? '打包中…' : '导出证据包'}</Button>
      <Typography variant="caption" color="text.secondary">导出当前筛选的已审核记录及影像；缺失文件列入清单。此包不是冻结报告，版本交付请到智能报告下载。</Typography>
    </Paper>

    <Paper variant="outlined" sx={{ p: 1.5, mb: 1.5, display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap' }}>
      <Typography variant="body2">已审核记录 <strong>{data?.summary.approved_log_count ?? '—'}</strong> 份 · 覆盖分项 <strong>{data?.summary.workpoint_count ?? '—'}</strong> 项</Typography>
      {(data?.ledger?.amounts || []).map(amount => <Typography key={`${amount.currency}:${amount.source_kind}`} variant="body2">{ledgerSourceLabel(amount.source_kind)}：{ledgerAmountText(amount.amount, amount.currency)}</Typography>)}
      {!data?.ledger?.amounts.length && <Typography variant="caption" color="text.secondary">当前筛选尚无有价格依据的已入账产值</Typography>}
      <FormControlLabel sx={{ ml: 'auto' }} control={<Checkbox size="small" checked={showFields} onChange={(_, checked) => setShowFields(checked)} />} label="显示扩展字段" />
    </Paper>
    {!!data?.ledger?.entries_without_price && <Alert severity="warning" sx={{ mb: 1.5 }}>
      {data.ledger.entries_without_price} 条实绩缺少计价依据，完整金额未知；已列金额仅为有价部分，不能作为完整产值。
    </Alert>}
    {!!data?.ledger?.approved_logs_without_ledger.length && <Alert severity="info" sx={{ mb: 1.5 }}>{data.ledger.approved_logs_without_ledger.length} 份已批准记录尚未形成实绩账本，正文可回查，不计入数量或产值。</Alert>}
    <Typography variant="subtitle2" sx={{ mb: 1 }}>施工记录 <Typography component="span" variant="caption" color="text.secondary">点击记录查看日报与佐证</Typography></Typography>
    <DataTable
      columns={ledgerColumns}
      rows={data?.records || []}
      rowKey={(r) => r.id}
      loading={loading}
      emptyText="暂无符合条件的已审核结构化记录"
      page={page}
      pageSize={rowsPerPage}
      total={data?.records.length || 0}
      onPageChange={setPage}
      onRowClick={(r) => navigate(`/daily-logs/${r.id}`)}
    />
    <Accordion disableGutters elevation={0} sx={{ mt: 2, border: '1px solid #E2E8F0', '&:before': { display: 'none' } }}>
      <AccordionSummary expandIcon={<ExpandMoreIcon />}>
        <Box><Typography variant="subtitle2">数据来源与完整性</Typography><Typography variant="caption" color="text.secondary">影像覆盖 {data?.quality?.evidence_coverage_rate == null ? '—' : `${data.quality.evidence_coverage_rate}%`} · 留底异常 {archive?.tampered ?? '—'} 项；演示、真实与未知来源分别列示</Typography></Box>
      </AccordionSummary>
      <AccordionDetails>
        <Alert severity={archive?.tampered ? 'warning' : 'info'} sx={{ mb: 1.5 }}>工程量按记录和单位核对，不跨分项合计。已审核记录不等同于业主计量认证。{archive?.tampered ? `有 ${archive.tampered} 份留底内容需核查。` : ''}</Alert>
        <Paper variant="outlined" sx={{ p: 1.5, mb: 1.5, display: 'flex', gap: 2, flexWrap: 'wrap' }}>
          <Typography variant="body2">结构化信息覆盖：{data?.quality?.structured_coverage_rate == null ? '—' : `${data.quality.structured_coverage_rate}%`}</Typography>
          <Typography variant="body2">内容留底覆盖：{archive == null ? '—' : `${archive.coverage_percent}%`}</Typography>
          {(data?.metrics || []).map((metric) => <Typography key={metric.key} variant="body2">{metric.label}：{display(metric.value)}{metric.unit || ''}</Typography>)}
        </Paper>
        <ProvenancePanel />
      </AccordionDetails>
    </Accordion>
  </Box>
}

export default DataAssetsPage
