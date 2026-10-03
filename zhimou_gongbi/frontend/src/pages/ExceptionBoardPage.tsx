import React, { useCallback, useEffect, useState } from 'react'
import { Alert, Box, Button, Chip, Paper, Stack, Typography, Tabs, Tab, CircularProgress } from '@mui/material'
import RefreshIcon from '@mui/icons-material/Refresh'
import PageHeader from '../components/common/PageHeader'
import { useNavigate } from 'react-router-dom'
import { exceptionsApi, type ExceptionOverview } from '../api/exceptions'
import { useProject } from '../store/ProjectContext'
import { useToastError } from '../hooks/useToastError'

const severityColor = { critical: '#C0392B', warning: '#D97706', info: '#1565A0' }
const severityLabel = { critical: '立即处置', warning: '待处理', info: '待完善' }

const ExceptionBoardPage: React.FC = () => {
  const { currentProject, projectKey } = useProject()
  const toastError = useToastError()
  const navigate = useNavigate()
  const [data, setData] = useState<ExceptionOverview | null>(null)
  const [loading, setLoading] = useState(false)
  const [kind, setKind] = useState('all')
  const load = useCallback(async () => {
    if (!currentProject?.id) { setData(null); return }
    setLoading(true)
    try { setData((await exceptionsApi.overview(currentProject?.id)).data) } catch (e) { toastError(e, '加载异常处置清单失败') } finally { setLoading(false) }
  }, [currentProject?.id, toastError])
  useEffect(() => { load() }, [load, projectKey])
  const labels = { issue: '现场整改', recognition: '识别待核实', daily_log: '日报待补证据' }
  const visible = (data?.items || []).filter((item) => kind === 'all' || item.kind === kind)
  return <Box>
    <PageHeader title="今日待处置" subtitle="按事项进入对应工作页，优先处理重大风险、逾期整改和资料缺口。" action={<Button size="small" startIcon={<RefreshIcon />} onClick={load} disabled={loading}>刷新</Button>} />
    <Stack direction="row" spacing={1} sx={{ mb: 2, flexWrap: 'wrap' }}>
      {(['critical', 'warning', 'info'] as const).map((severity) => <Chip key={severity} label={`${severityLabel[severity]} ${data?.summary[severity] ?? '—'}`} sx={{ bgcolor: `${severityColor[severity]}12`, color: severityColor[severity] }} />)}
    </Stack>
    <Tabs value={kind} onChange={(_, next) => setKind(next)} variant="scrollable" sx={{ mb: 2, borderBottom: '1px solid #E2E8F0' }}><Tab value="all" label="全部事项" />{Object.entries(labels).map(([value, label]) => <Tab key={value} value={value} label={label} />)}</Tabs>
    {loading ? <Box sx={{ p: 4, textAlign: 'center' }}><CircularProgress size={22} /></Box> : <Stack spacing={1}>
      {visible.map((item) => <Paper key={`${item.kind}-${item.entity_id}`} variant="outlined" sx={{ p: 1.75 }}>
        <Stack direction={{ xs: 'column', sm: 'row' }} gap={2} alignItems={{ xs: 'stretch', sm: 'center' }}>
          <Box sx={{ flex: 1 }}>
            <Stack direction="row" alignItems="center" gap={1} sx={{ mb: 0.75 }}><Chip size="small" variant="outlined" label={labels[item.kind]} /><Typography variant="caption" sx={{ color: severityColor[item.severity] }}>{severityLabel[item.severity]}</Typography><Typography variant="caption" color="text.secondary">{item.occurred_at?.slice(0, 10) || '未注明日期'}</Typography></Stack>
            <Typography variant="subtitle2">{item.title}</Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>{item.workpoint_name} · {item.detail}</Typography>
          </Box>
          <Button variant="outlined" size="small" onClick={() => navigate(item.route)} sx={{ alignSelf: { xs: 'flex-start', sm: 'center' } }}>前往{labels[item.kind]}</Button>
        </Stack>
      </Paper>)}
      {!visible.length && <Alert severity="info">{kind === 'all' ? '当前没有需要优先处置的事项。' : '此类别暂无待处置事项。'}</Alert>}
    </Stack>}
  </Box>
}

export default ExceptionBoardPage
