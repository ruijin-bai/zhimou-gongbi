import React, { useCallback, useEffect, useState } from 'react'
import { Alert, Box, Button, Chip, Paper, Stack, Typography } from '@mui/material'
import RefreshIcon from '@mui/icons-material/Refresh'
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
  const load = useCallback(async () => {
    setLoading(true)
    try { setData((await exceptionsApi.overview(currentProject?.id)).data) } catch (e) { toastError(e, '加载异常处置清单失败') } finally { setLoading(false) }
  }, [currentProject?.id, toastError])
  useEffect(() => { load() }, [load, projectKey])
  return <Box>
    <Paper sx={{ p: 2, mb: 2, display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
      <Typography variant="body2" color="text.secondary">优先展示今天必须处理的重大风险、逾期整改、待复查、低置信识别和无影像日报。</Typography>
      <Button size="small" variant="outlined" startIcon={<RefreshIcon />} onClick={load} disabled={loading} sx={{ ml: 'auto' }}>刷新</Button>
    </Paper>
    <Stack direction="row" spacing={1} sx={{ mb: 2 }}>
      {(['critical', 'warning', 'info'] as const).map((s) => <Chip key={s} label={`${severityLabel[s]} ${data?.summary[s] ?? 0}`} sx={{ bgcolor: `${severityColor[s]}16`, color: severityColor[s], fontWeight: 700 }} />)}
    </Stack>
    {(data?.items || []).map((item) => <Alert key={`${item.kind}-${item.entity_id}`} severity={item.severity === 'critical' ? 'error' : item.severity === 'warning' ? 'warning' : 'info'} sx={{ mb: 1.25 }} action={<Button color="inherit" size="small" onClick={() => navigate(item.route)}>处理</Button>}>
      <Typography variant="body2" fontWeight={700}>{item.title}</Typography>
      <Typography variant="caption">{item.workpoint_name} · {item.detail}</Typography>
    </Alert>)}
    {!loading && !data?.items.length && <Paper sx={{ p: 5, textAlign: 'center', color: '#5A6675' }}>当前没有需要优先处置的异常</Paper>}
  </Box>
}

export default ExceptionBoardPage
