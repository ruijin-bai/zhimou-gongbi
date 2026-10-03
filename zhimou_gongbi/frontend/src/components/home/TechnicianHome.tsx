import React, { useEffect, useState } from 'react'
import { Alert, Box, Button, Chip, Paper, Typography, Stack } from '@mui/material'
import { useNavigate } from 'react-router-dom'
import { dailyLogsApi } from '../../api/dailyLogs'
import type { ReportCandidates } from '../../api/dailyLogs'
import { imagesApi } from '../../api/images'
import { useProject } from '../../store/ProjectContext'
import type { DailyLog } from '../../types'
import { today } from '../../utils/dateUtils'
import { DAILY_LOG_STATUS_LABELS } from '../../utils/constants'
import { EmptyHint, ListRow, LoadingRows, MoreLink, SectionCard } from './shared'

const TechnicianHome: React.FC = () => {
  const { currentProject } = useProject()
  const navigate = useNavigate()
  const [candidates, setCandidates] = useState<ReportCandidates | null>(null)
  const [unfinished, setUnfinished] = useState<DailyLog[]>([])
  const [unassigned, setUnassigned] = useState<number | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)
  useEffect(() => {
    if (!currentProject) return
    let alive = true
    setLoading(true); setError('')
    Promise.all([
      dailyLogsApi.reportCandidates({ project_id: currentProject.id, limit: 8 }),
      dailyLogsApi.list({ project_id: currentProject.id, status: 'returned', page_size: 5 }),
      dailyLogsApi.list({ project_id: currentProject.id, status: 'draft', page_size: 5 }),
      imagesApi.list({ project_id: currentProject.id, unassigned: true, page_size: 1 }),
    ]).then(([c, r, d, i]) => { if (alive) { setCandidates(c.data); setUnfinished([...r.data.items, ...d.data.items]); setUnassigned(i.data.total) } })
      .catch(() => { if (alive) setError('今日工作加载失败，请重试') })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [currentProject?.id, reload])
  const items = candidates?.candidates || []
  return <Stack spacing={2}>
    <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
      <Button variant="contained" onClick={() => navigate('/daily-logs/new')}>记录今日施工</Button>
      <Button onClick={() => navigate('/images?view=upload')}>上传现场影像</Button>
      <Button component="a" href="/mobile/">手机采集入口</Button>
    </Stack>
    {error && <Alert severity="error" action={<Button onClick={() => setReload(v => v + 1)}>重试</Button>}>{error}</Alert>}
    <SectionCard title="需要继续的日报" hint="优先修改退回件，再完成未提交草稿" flush action={<MoreLink to="/daily-logs" text="全部日报" />}>
      {loading ? <LoadingRows /> : error ? <EmptyHint text="待办未成功加载" hint="请重试后查看记录状态" /> : unfinished.length === 0 ? <EmptyHint text="没有待修改或未提交的日报" hint="可以开始记录今日施工" /> : unfinished.map(log => <ListRow key={log.id} emphasis={log.status === 'returned'} title={log.construction_part || log.workpoint_name || '未填写分项'} meta={`${log.date} · ${DAILY_LOG_STATUS_LABELS[log.status]} · 影像 ${log.image_count || 0} 张`} action={<Button onClick={() => navigate(`/daily-logs/${log.id}`)}>{log.status === 'returned' ? '修改退回件' : '继续草稿'}</Button>} />)}
    </SectionCard>
    <Paper variant="outlined" sx={{ p: 1.5 }}><Stack direction="row" alignItems="center" gap={1} flexWrap="wrap"><Typography variant="body2" sx={{ flex: 1 }}>影像整理：先确认部位，再关联日报。</Typography><Chip variant="outlined" size="small" label={`未指定分项 ${unassigned == null ? '—' : unassigned} 张`} onClick={() => navigate('/images?unassigned=true')} /><MoreLink to="/issues" text="跟进现场整改" /></Stack></Paper>
    <Box component="details"><Typography component="summary" variant="body2" fontWeight={600} sx={{ cursor: 'pointer', mb: 1.5 }}>按近期施工记录选择分项</Typography>
    <SectionCard title={`可记录的施工部位 · ${today()}`} hint="根据近期施工和计划推荐，供选择；不代表正式分派任务总数" flush action={<MoreLink to="/daily-logs" text="查看全部日报" />}>
      {loading ? <LoadingRows /> : items.length === 0 ? <EmptyHint text="暂无建议分项" hint="仍可手动新建日报，不必等待 AI 或计划推荐" /> : items.map(item => {
        const label = item.log_status ? DAILY_LOG_STATUS_LABELS[item.log_status as keyof typeof DAILY_LOG_STATUS_LABELS] || item.log_status : '未开始'
        const action = item.log_status === 'returned' ? '修改' : item.log_status === 'draft' ? '继续' : item.existing_log_id ? '查看' : '填写'
        return <ListRow key={item.workpoint_id} title={item.name || item.code || '未命名分项'} meta={item.source_label} action={<Stack direction="row" spacing={1} alignItems="center"><Chip size="small" label={label} /><Button onClick={() => navigate(item.existing_log_id ? `/daily-logs/${item.existing_log_id}` : `/daily-logs/new?workpoint=${item.workpoint_id}&date=${today()}`)}>{action}</Button></Stack>} />
      })}
    </SectionCard>
    </Box>
  </Stack>
}
export default TechnicianHome
