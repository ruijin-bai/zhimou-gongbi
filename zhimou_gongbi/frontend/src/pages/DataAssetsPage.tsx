/** DataAssetsPage — 已审核施工记录的结构化台账与配置化统计。 */
import React, { useCallback, useEffect, useState } from 'react'
import { Alert, Box, Button, Card, CardContent, Grid, MenuItem, Paper, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField, Typography, TablePagination } from '@mui/material'
import RefreshIcon from '@mui/icons-material/Refresh'
import PageHeader from '../components/common/PageHeader'
import { useProject } from '../store/ProjectContext'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { dataAssetsApi } from '../api/dataAssets'
import { workpointsApi } from '../api/workpoints'
import type { DataAssetOverview, Workpoint } from '../types'
import { useToastError } from '../hooks/useToastError'
import { exportApi } from '../api/export'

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
  const [loading, setLoading] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [page, setPage] = useState(0)
  const rowsPerPage = 25

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const res = await dataAssetsApi.overview({ project_id: currentProject?.id, workpoint_id: workpointId || undefined, date_from: dateFrom || undefined, date_to: dateTo || undefined })
      setData(res.data)
      setPage(0)
    } catch (err) {
      toastError(err, '加载数据资产失败')
    } finally { setLoading(false) }
  }, [currentProject?.id, workpointId, dateFrom, dateTo, toastError])

  useEffect(() => { load() }, [load, projectKey])
  useEffect(() => { setWorkpointId(searchParams.get('workpoint_id') || '') }, [searchParams])
  useEffect(() => {
    if (!currentProject?.id) return
    workpointsApi.list(undefined, currentProject.id).then((res) => setWorkpoints(res.data || [])).catch(() => setWorkpoints([]))
  }, [currentProject?.id, projectKey])

  const downloadEvidence = async () => {
    if (!currentProject) return
    setExporting(true)
    try {
      const blob = await exportApi.evidencePackage({ project_id: currentProject.id, workpoint_id: workpointId || undefined, date_from: dateFrom || undefined, date_to: dateTo || undefined })
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `${currentProject.code || 'project'}_evidence_package.zip`
      link.click()
      URL.revokeObjectURL(url)
    } catch (err) { toastError(err, '导出证据包失败') } finally { setExporting(false) }
  }

  return <Box>
    {!embedded && <PageHeader title="数据资产与分析" subtitle="仅统计已审核日报；每项指标均可回溯至分部分项、日期和原始影像" />}
    <Paper sx={{ p: 2, mb: 2, display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center' }}>
      <TextField select size="small" label="分部分项" value={workpointId} onChange={(e) => setWorkpointId(e.target.value)} sx={{ minWidth: 190 }}>
        <MenuItem value="">全部分部分项</MenuItem>
        {workpoints.map((wp) => <MenuItem key={wp.id} value={wp.id}>{wp.name}</MenuItem>)}
      </TextField>
      <TextField size="small" label="开始日期" type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} InputLabelProps={{ shrink: true }} />
      <TextField size="small" label="结束日期" type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} InputLabelProps={{ shrink: true }} />
      <Button variant="outlined" startIcon={<RefreshIcon />} onClick={load} disabled={loading}>{loading ? '刷新中…' : '刷新'}</Button>
      <Button variant="contained" onClick={downloadEvidence} disabled={!currentProject || exporting}>{exporting ? '打包中…' : '导出证据包'}</Button>
    </Paper>

    <Grid container spacing={2} sx={{ mb: 2 }}>
      <Grid item xs={6} md={3}><Card><CardContent><Typography variant="caption" color="text.secondary">已审核日报</Typography><Typography variant="h4" color="primary">{data?.summary.approved_log_count ?? 0}</Typography></CardContent></Card></Grid>
      <Grid item xs={6} md={3}><Card><CardContent><Typography variant="caption" color="text.secondary">覆盖分部分项</Typography><Typography variant="h4" color="primary">{data?.summary.workpoint_count ?? 0}</Typography></CardContent></Card></Grid>
      <Grid item xs={6} md={3}><Card><CardContent><Typography variant="caption" color="text.secondary">影像证据覆盖率</Typography><Typography variant="h4" color="primary">{data?.quality?.evidence_coverage_rate == null ? '—' : `${data.quality.evidence_coverage_rate}%`}</Typography><Typography variant="caption" color="text.secondary">{data?.quality?.evidence_ready_count ?? 0} 份可追溯</Typography></CardContent></Card></Grid>
      <Grid item xs={6} md={3}><Card><CardContent><Typography variant="caption" color="text.secondary">结构化统计可用率</Typography><Typography variant="h4" color="primary">{data?.quality?.structured_coverage_rate == null ? '—' : `${data.quality.structured_coverage_rate}%`}</Typography><Typography variant="caption" color="text.secondary">{data?.quality?.structured_ready_count ?? 0} 份可汇总</Typography></CardContent></Card></Grid>
      {(data?.metrics || []).slice(0, 6).map((metric) => <Grid item xs={6} md={3} key={metric.key}><Card><CardContent>
        <Typography variant="caption" color="text.secondary">{metric.label} · {metric.aggregation === 'sum' ? '累计' : metric.aggregation === 'avg' ? '平均' : metric.aggregation === 'count' ? '记录数' : '最新'}</Typography>
        <Typography variant="h5" sx={{ color: '#1565A0' }}>{display(metric.value)} <Typography component="span" variant="caption">{metric.unit}</Typography></Typography>
        <Typography variant="caption" color="text.secondary">样本 {metric.sample_count} 条</Typography>
      </CardContent></Card></Grid>)}
    </Grid>

    {data?.summary.approved_log_count ? <Alert severity={(data.quality?.evidence_coverage_rate === 100 && data.quality?.structured_coverage_rate === 100) ? 'success' : 'warning'} sx={{ mb: 2 }}>
      数据质量门禁：影像证据和结构化统计均完整的日报才适合用于项目及公司决策。点击下方台账可回看原始日报与影像。
    </Alert> : null}

    <Typography variant="h6" sx={{ mb: 1, color: '#1F2933' }}>结构化信息台账</Typography>
    <TableContainer component={Paper} sx={{ maxHeight: 560 }}>
      <Table stickyHeader size="small">
        <TableHead><TableRow>
          <TableCell>日期</TableCell><TableCell>分部分项</TableCell><TableCell>班组</TableCell><TableCell>工程量</TableCell><TableCell>产值（元）</TableCell>
          {(data?.fields || []).map((field) => <TableCell key={field.key}>{field.label}{field.unit ? `（${field.unit}）` : ''}</TableCell>)}
        </TableRow></TableHead>
        <TableBody>
          {(data?.records || []).slice(page * rowsPerPage, (page + 1) * rowsPerPage).map((record) => <TableRow key={record.id} hover onClick={() => navigate(`/daily-logs/${record.id}`)} sx={{ cursor: 'pointer' }} title="查看原始日报与绑定影像">
            <TableCell>{record.date}</TableCell><TableCell>{record.workpoint_name}</TableCell><TableCell>{record.crew || '—'}</TableCell>
            <TableCell>{record.quantity_done ?? '—'} {record.quantity_unit || ''}</TableCell><TableCell>{record.daily_output_value ?? '—'}</TableCell>
            {(data?.fields || []).map((field) => <TableCell key={field.key}>{display(record.field_values[field.key])}</TableCell>)}
          </TableRow>)}
          {!loading && (data?.records || []).length === 0 && <TableRow><TableCell colSpan={5 + (data?.fields.length || 0)} align="center" sx={{ py: 5, color: '#5A6675' }}>暂无符合条件的已审核结构化记录</TableCell></TableRow>}
        </TableBody>
      </Table>
    </TableContainer>
    <TablePagination
      component="div"
      count={data?.records.length || 0}
      page={page}
      onPageChange={(_, next) => setPage(next)}
      rowsPerPage={rowsPerPage}
      rowsPerPageOptions={[rowsPerPage]}
      labelDisplayedRows={({ from, to, count }) => `${from}-${to} / ${count}`}
    />
  </Box>
}

export default DataAssetsPage
