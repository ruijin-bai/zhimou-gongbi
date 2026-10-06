import React, { useEffect, useState } from 'react'
import { Alert, Box, Button, CircularProgress, Pagination, Paper, Stack, Typography } from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import { useSearchParams, useNavigate } from 'react-router-dom'
import ReportCenterDemo from '../components/reports/ReportCenterDemo'
import PageHeader from '../components/common/PageHeader'
import DailyLogTable from '../components/dailyLog/DailyLogTable'
import { dailyLogsApi } from '../api/dailyLogs'
import { useProject } from '../store/ProjectContext'
import { useAuth } from '../hooks/useAuth'
import type { DailyLog } from '../types'

const RealDailyLogListPage: React.FC<{ embedded?: boolean }> = ({ embedded = false }) => {
  const { currentProject } = useProject()
  const { canReview, canCreateRecords } = useAuth()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const status = params.get('status') || ''
  const [logs, setLogs] = useState<DailyLog[]>([])
  const [counts, setCounts] = useState<Record<string, number>>({})
  const [sort, setSort] = useState<'date' | 'attention'>('date')
  const [page, setPage] = useState(1)
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)
  useEffect(() => { setPage(1) }, [status, sort])
  useEffect(() => {
    if (!currentProject) { setLogs([]); setTotal(0); setCounts({}); setLoading(false); return }
    let alive = true
    setLoading(true); setError(''); setLogs([])
    Promise.all([dailyLogsApi.list({ project_id: currentProject.id, status: status || undefined, page, page_size: 25, sort }), dailyLogsApi.statusCounts({ project_id: currentProject.id })])
      .then(([list, c]) => { if (alive) { setLogs(list.data.items); setTotal(list.data.total); setCounts(c.data) } })
      .catch(() => { if (alive) setError('日报加载失败，请重试') })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [currentProject?.id, status, sort, page, reload])
  const setStatus = (next: string) => {
    const updated = new URLSearchParams(params)
    if (next) updated.set('status', next); else updated.delete('status')
    setParams(updated); setPage(1)
  }
  const primaryAction = canCreateRecords
    ? <Button variant="contained" startIcon={<AddIcon />} onClick={() => navigate('/daily-logs/new')}>新建日报</Button>
    : canReview ? <Button variant="contained" onClick={() => navigate('/review')}>进入证据复核</Button> : undefined
  const stageHint: Record<string, string> = {
    draft: '草稿可继续填写；保存完成后提交复核。',
    returned: '根据退回意见补充或修正，再提交复核。',
    pending_review: canReview ? '逐条核对施工事实与现场影像，再批准或退回。' : '已提交的记录等待复核，期间不可修改。',
    submitted: '已批准的施工记录用于管理汇总，保留原始影像与审批信息。',
  }
  return <Box>
    {!embedded ? <PageHeader title="施工日报" subtitle="按施工日期与分项查找记录，跟进填写和复核状态" action={primaryAction} /> : <Box sx={{ mb: 2 }}>{primaryAction}</Box>}
    {error && <Alert severity="error" action={<Button onClick={() => setReload(v => v + 1)}>重试</Button>} sx={{ mb: 2 }}>{error}</Alert>}
    <Paper variant="outlined" sx={{ p: { xs: 1.5, md: 2 }, overflow: 'hidden' }}>
      <Stack direction={{ xs: 'column', sm: 'row' }} alignItems={{ sm: 'center' }} spacing={1} sx={{ mb: 1.5, minHeight: 28 }}>
        <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>{stageHint[status] || '先处理草稿与退回件；已批准记录可随时查看。'}</Typography>
        {canReview && canCreateRecords && <Button size="small" onClick={() => navigate('/review')}>进入证据复核</Button>}
        {loading && <Stack direction="row" alignItems="center" spacing={0.75}><CircularProgress size={14} /><Typography variant="caption" color="text.secondary">查询中</Typography></Stack>}
      </Stack>
      <DailyLogTable logs={logs} statusFilter={status} onStatusChange={setStatus} sortMode={sort} onSortChange={setSort} counts={counts} />
      <Stack direction={{ xs: 'column', sm: 'row' }} alignItems={{ xs: 'flex-start', sm: 'center' }} justifyContent="space-between" spacing={1} sx={{ mt: 2, pt: 1.5, borderTop: '1px solid #E2E8F0' }}>
        <Typography variant="caption" color="text.secondary">共 {total} 条 · 每页 25 条</Typography>
        <Pagination count={Math.max(1, Math.ceil(total / 25))} page={page} onChange={(_, value) => setPage(value)} disabled={loading} size="small" />
      </Stack>
    </Paper>
  </Box>
}

const DailyLogListPage: React.FC<{ embedded?: boolean }> = ({ embedded = false }) => {
  const [params, setParams] = useSearchParams()
  const real = embedded || params.get('mode') === 'real' || ['status','from','date','workpoint_id'].some(key => params.has(key))
  return real ? <>{!embedded && <Button size="small" sx={{ mb: 1 }} onClick={() => setParams({ mode: 'demo' })}>返回模拟展示</Button>}<RealDailyLogListPage embedded={embedded}/></> : <ReportCenterDemo onReal={() => setParams({ mode: 'real' })}/>
}
export default DailyLogListPage
