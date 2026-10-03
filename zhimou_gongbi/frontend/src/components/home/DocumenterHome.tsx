import React, { useEffect, useState } from 'react'
import { Alert, Box, Button, Paper, Typography, ToggleButton, ToggleButtonGroup, Stack } from '@mui/material'
import { useNavigate } from 'react-router-dom'
import { reportsApi } from '../../api/reports'
import { useProject } from '../../store/ProjectContext'
import { EmptyHint, ListRow, LoadingRows, MoreLink, SectionCard } from './shared'

const DocumenterHome: React.FC = () => {
  const { currentProject } = useProject()
  const navigate = useNavigate()
  const [reports, setReports] = useState<any[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)
  const [status, setStatus] = useState('submitted')
  useEffect(() => {
    if (!currentProject) return
    let alive = true
    setLoading(true); setError('')
    Promise.all([reportsApi.listWeekly(undefined, currentProject.id), reportsApi.listMonthly(undefined, currentProject.id)])
      .then(([w, m]) => { if (alive) setReports([...w.data.filter(r => !r.workpoint_id).map(r => ({ ...r, kind: 'weekly' })), ...m.data.filter(r => !r.workpoint_id).map(r => ({ ...r, kind: 'monthly' }))].sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)))) })
      .catch(() => { if (alive) setError('报告清单加载失败，请重试') })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [currentProject?.id, reload])
  const latest = new Map<string, any>()
  for (const report of reports) {
    const key = `${report.kind}:${report.week_start || report.month}:${report.status}`
    const old = latest.get(key)
    if (!old || (report.revision_number || 1) > (old.revision_number || 1)) latest.set(key, report)
  }
  const visible = [...latest.values()].filter(report => report.status === status).slice(0, 8)
  const draftCount = [...latest.values()].filter(report => report.status !== 'submitted').length
  return <Stack spacing={2}>
    <Paper variant="outlined" sx={{ p: 2 }}><Stack direction="row" gap={2} alignItems="center" flexWrap="wrap"><Box sx={{ flex: 1 }}><Typography fontWeight={700}>准备项目交付资料</Typography><Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>核对周期、报告版本与来源完整性，下载所选版本。</Typography></Box><Button variant="contained" onClick={() => navigate('/project-control/reports')}>核对与下载报告</Button></Stack></Paper>
    {error && <Alert severity="error" action={<Button onClick={() => setReload(v => v + 1)}>重试</Button>}>{error}</Alert>}
    <ToggleButtonGroup value={status} exclusive size="small" onChange={(_, next) => { if (next) setStatus(next) }} aria-label="报告办理状态"><ToggleButton value="submitted">已提交报告</ToggleButton><ToggleButton value="draft">待核对草稿 {draftCount ? `(${draftCount})` : ''}</ToggleButton></ToggleButtonGroup>
    <SectionCard title={status === 'submitted' ? '最近已提交报告' : '待项目管理岗位核对'} hint="每个周期列出对应状态的最新版本；全部历史版本在报告交付中查询" flush action={<MoreLink to="/project-control/reports" text="全部周期与版本" />}>
      {loading ? <LoadingRows /> : error ? <EmptyHint text="报告清单未成功加载，请重试" /> : visible.length === 0 ? <EmptyHint text={status === 'submitted' ? '暂无已提交的项目报告' : '暂无待核对草稿'} hint={status === 'submitted' && draftCount ? `另有 ${draftCount} 份草稿，请管理岗位核对后提交` : '可在报告交付中查询其它周期与分项报告'} /> : visible.map(r => <ListRow key={`${r.kind}:${r.id}`} title={r.kind === 'weekly' ? `周报 · ${r.week_start} ～ ${r.week_end}` : `月报 · ${r.month}`} meta={`${r.status === 'submitted' ? '已提交 · 只读' : '草稿 · 待核对'} · v${r.revision_number || 1}`} action={<Button onClick={() => navigate(`/project-control/reports?period=${r.kind}&date=${r.week_start || r.month + '-01'}&focus=${r.id}`)}>查看与下载</Button>} />)}
    </SectionCard>
    <Paper variant="outlined" sx={{ p: 1.5 }}><Stack direction="row" alignItems="center" gap={1.5} flexWrap="wrap"><Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>已提交版本只读；需要修改时，由管理岗位创建修订。</Typography><MoreLink to="/project-control/ledger" text="查询施工台账" /><MoreLink to="/images" text="查找原始影像" /></Stack></Paper>
  </Stack>
}
export default DocumenterHome
