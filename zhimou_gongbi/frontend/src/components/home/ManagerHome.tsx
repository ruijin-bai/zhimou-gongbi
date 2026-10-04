import React, { useEffect, useState } from 'react'
import { Alert, Box, Button, Paper, Typography, Stack } from '@mui/material'
import { useNavigate } from 'react-router-dom'
import { dailyLogsApi } from '../../api/dailyLogs'
import { issuesApi } from '../../api/issues'
import { useProject } from '../../store/ProjectContext'
import type { DailyLog } from '../../types'
import { EmptyHint, ListRow, LoadingRows, MoreLink, SectionCard } from './shared'

const ManagerHome: React.FC = () => {
  const { currentProject } = useProject()
  const navigate = useNavigate()
  const [queue, setQueue] = useState<DailyLog[]>([])
  const [total, setTotal] = useState<number | null>(null)
  const [overdue, setOverdue] = useState<number | null>(null)
  const [loading, setLoading] = useState(true)
  const [statsLoading, setStatsLoading] = useState(true)
  const [statsError, setStatsError] = useState('')
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)
  const [statsReload, setStatsReload] = useState(0)
  useEffect(() => {
    if (!currentProject) return
    let alive = true
    setLoading(true); setError(''); setQueue([]); setTotal(null)
    dailyLogsApi.list({ project_id: currentProject.id, status: 'pending_review', sort: 'attention', page_size: 6 })
      .then(q => { if (alive) { setQueue(q.data.items); setTotal(q.data.total ?? null) } })
      .catch(() => { if (alive) setError('复核工作加载失败，请重试') })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [currentProject?.id, reload])
  useEffect(() => {
    if (!currentProject) return
    let alive = true
    setStatsLoading(true); setStatsError(''); setOverdue(null)
    issuesApi.stats(currentProject.id)
      .then(i => { if (alive) setOverdue(i.data.overdue ?? null) })
      .catch(() => { if (alive) setStatsError('整改统计读取失败，逾期数量尚未核定；可继续办理复核。') })
      .finally(() => { if (alive) setStatsLoading(false) })
    return () => { alive = false }
  }, [currentProject?.id, statsReload])
  return <Stack spacing={2}>
    <Paper variant="outlined" sx={{ p: 2 }}><Stack direction="row" gap={2} alignItems="center" flexWrap="wrap"><Box sx={{ flex: 1 }}><Typography fontWeight={700}>证据复核 · {loading || total == null ? '—' : total} 条待办理</Typography><Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>核对数量、影像和实际施工情况；资料齐全仍需人工判断。</Typography></Box><Button variant="contained" onClick={() => navigate('/review')}>开始证据复核</Button></Stack></Paper>
    {error && <Alert severity="error" action={<Button onClick={() => setReload(v => v + 1)}>重试</Button>}>{error}</Alert>}
    <Box data-testid="home-review-queue"><SectionCard title="待你核对的记录" hint="资料齐全只是进入复核的条件；仍需核对数量、影像与实际施工情况" flush action={<MoreLink to="/review" text="完整复核队列" />}>
      {loading ? <LoadingRows /> : error ? <EmptyHint text="复核队列未成功加载，请重试" /> : queue.length === 0 ? <EmptyHint text="没有待复核记录" hint="已批准记录可在施工台账查询" action={<MoreLink to="/project-control/ledger" text="查看施工台账" />} /> : queue.map(log => <ListRow key={log.id} title={log.construction_part || log.workpoint_name || '未填写分项'} emphasis={!log.ready} meta={`${log.date} · ${log.image_count == null ? '影像数量待核' : `影像 ${log.image_count} 张`} · ${log.ready ? '资料齐全，待人工核对' : `缺项：${(log.missing || []).join('、') || '需查看详情'}`}`} action={<Button variant="outlined" onClick={() => navigate(`/review?focus=${log.id}`)}>{log.ready ? '核对证据' : '查看缺项 / 退回'}</Button>} />)}
    </SectionCard></Box>
    {statsError && <Alert severity="warning" action={<Button onClick={() => setStatsReload(v => v + 1)}>重试</Button>}>{statsError}</Alert>}
    <Paper variant="outlined" sx={{ p: 1.5 }}><Stack direction="row" gap={1.5} alignItems="center" flexWrap="wrap"><Typography data-testid="home-overdue" variant="body2" color={overdue ? 'error.main' : 'text.secondary'} sx={{ flex: 1 }}>现场整改逾期 {statsLoading || overdue == null ? '—' : overdue} 项</Typography><MoreLink to="/issues" text="跟进整改" /><MoreLink to="/project-control/plan/p6" text="核对P6计划与节点风险" /><MoreLink to="/project-control/reports" text="核对本期报告" /></Stack></Paper>
    <Stack direction="row" gap={2} flexWrap="wrap"><MoreLink to="/project-control/ledger?view=tasks" text="按施工任务核对履约证据" /><MoreLink to="/exceptions" text="查看跨模块异常清单" /></Stack>
  </Stack>
}
export default ManagerHome
