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
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)
  useEffect(() => {
    if (!currentProject) return
    let alive = true
    setLoading(true); setError('')
    Promise.all([dailyLogsApi.list({ project_id: currentProject.id, status: 'pending_review', sort: 'attention', page_size: 6 }), issuesApi.stats(currentProject.id)])
      .then(([q, i]) => { if (alive) { setQueue(q.data.items); setTotal(q.data.total); setOverdue(i.data.overdue) } })
      .catch(() => { if (alive) setError('复核工作加载失败，请重试') })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [currentProject?.id, reload])
  return <Stack spacing={2}>
    <Paper variant="outlined" sx={{ p: 2 }}><Stack direction="row" gap={2} alignItems="center" flexWrap="wrap"><Box sx={{ flex: 1 }}><Typography fontWeight={700}>证据复核 · {loading || total == null ? '—' : total} 条待办理</Typography><Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>核对数量、影像和实际施工情况；资料齐全仍需人工判断。</Typography></Box><Button variant="contained" onClick={() => navigate('/review')}>开始证据复核</Button></Stack></Paper>
    {error && <Alert severity="error" action={<Button onClick={() => setReload(v => v + 1)}>重试</Button>}>{error}</Alert>}
    <SectionCard title="待你核对的记录" hint="资料齐全只是进入复核的条件；仍需核对数量、影像与实际施工情况" flush action={<MoreLink to="/review" text="完整复核队列" />}>
      {loading ? <LoadingRows /> : error ? <EmptyHint text="复核队列未成功加载，请重试" /> : queue.length === 0 ? <EmptyHint text="没有待复核记录" hint="已批准记录可在施工台账查询" action={<MoreLink to="/project-control/ledger" text="查看施工台账" />} /> : queue.map(log => <ListRow key={log.id} title={log.construction_part || log.workpoint_name || '未填写分项'} emphasis={!log.ready} meta={`${log.date} · 影像 ${log.image_count || 0} 张 · ${log.ready ? '资料齐全，待人工核对' : `缺项：${(log.missing || []).join('、') || '需查看详情'}`}`} action={<Button variant="outlined" onClick={() => navigate(`/review?focus=${log.id}`)}>{log.ready ? '核对证据' : '查看缺项 / 退回'}</Button>} />)}
    </SectionCard>
    <Paper variant="outlined" sx={{ p: 1.5 }}><Stack direction="row" gap={1.5} alignItems="center" flexWrap="wrap"><Typography variant="body2" color={overdue ? 'error.main' : 'text.secondary'} sx={{ flex: 1 }}>现场整改逾期 {loading || overdue == null ? '—' : overdue} 项</Typography><MoreLink to="/issues" text="跟进整改" /><MoreLink to="/project-control/plan" text="查看计划偏差" /><MoreLink to="/project-control/reports" text="核对本期报告" /></Stack></Paper>
    <MoreLink to="/exceptions" text="查看跨模块异常清单" />
  </Stack>
}
export default ManagerHome
