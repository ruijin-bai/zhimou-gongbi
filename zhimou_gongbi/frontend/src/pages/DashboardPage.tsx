/** DashboardPage — 项目看板（各数据块独立加载、失败可重试） */
import React, { useCallback, useEffect, useState } from 'react'
import { Grid, Card, CardContent, Box, Typography, Skeleton, Button, Alert } from '@mui/material'
import { useNavigate } from 'react-router-dom'
import DashboardIcon from '@mui/icons-material/Dashboard'
import BusinessIcon from '@mui/icons-material/Business'
import GroupIcon from '@mui/icons-material/Group'
import WarningIcon from '@mui/icons-material/Warning'
import PageHeader from '../components/common/PageHeader'
import KpiCard from '../components/common/KpiCard'
import SubmissionHeatmap from '../components/charts/SubmissionHeatmap'
import ProgressTrend from '../components/charts/ProgressTrend'
import InputBarChart from '../components/charts/InputBarChart'
import ProblemPieChart from '../components/charts/ProblemPieChart'
import MultiProjectCompare from '../components/charts/MultiProjectCompare'
import { dashboardApi } from '../api/dashboard'
import { useProject } from '../store/ProjectContext'
import { useAuth } from '../hooks/useAuth'
import type { KpiData, SubmissionHeatmapData, InputSummaryItem, IssueItem, PilotMetrics, ProjectCompareItem } from '../types'

type DashboardBlock = 'kpi' | 'heatmap' | 'trend' | 'input' | 'issues' | 'pilot' | 'compare'
type BlockState = 'loading' | 'ready' | 'error'

const initialBlockStates: Record<DashboardBlock, BlockState> = {
  kpi: 'loading', heatmap: 'loading', trend: 'loading', input: 'loading',
  issues: 'loading', pilot: 'loading', compare: 'loading',
}

const BlockContent: React.FC<{ state: BlockState; onRetry: () => void; height: number; children: React.ReactNode }> = ({ state, onRetry, height, children }) => {
  if (state === 'loading') return <Skeleton variant="rounded" height={height} />
  if (state === 'error') {
    return <Box role="status" sx={{ height, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 1, color: '#5A6675' }}>
      <Typography variant="body2">数据暂不可用</Typography>
      <Button size="small" variant="outlined" onClick={onRetry}>重新加载</Button>
    </Box>
  }
  return <>{children}</>
}

const DashboardPage: React.FC = () => {
  const navigate = useNavigate()
  const { currentProject, projectKey, loading: projectLoading, projects } = useProject()
  const { isAdmin, isManager, isTechnician } = useAuth()
  const showCompare = isAdmin || (isManager && projects.length > 1)
  const [kpi, setKpi] = useState<KpiData | null>(null)
  const [heatmap, setHeatmap] = useState<SubmissionHeatmapData | null>(null)
  const [trend, setTrend] = useState<any[]>([])
  const [input, setInput] = useState<InputSummaryItem[]>([])
  const [issues, setIssues] = useState<IssueItem[]>([])
  const [pilot, setPilot] = useState<PilotMetrics | null>(null)
  const [compare, setCompare] = useState<ProjectCompareItem[]>([])
  const [blockStates, setBlockStates] = useState<Record<DashboardBlock, BlockState>>(initialBlockStates)

  const loadBlock = useCallback(async <T,>(key: DashboardBlock, request: () => Promise<{ data: T }>, commit: (data: T) => void) => {
    setBlockStates((states) => ({ ...states, [key]: 'loading' }))
    try {
      const response = await request()
      commit(response.data)
      setBlockStates((states) => ({ ...states, [key]: 'ready' }))
    } catch {
      setBlockStates((states) => ({ ...states, [key]: 'error' }))
    }
  }, [])

  const refresh = useCallback((only?: DashboardBlock[]) => {
    if (projectLoading || !currentProject?.id) return
    const shouldLoad = (key: DashboardBlock) => !only || only.includes(key)
    const projectId = currentProject?.id
    if (shouldLoad('kpi')) loadBlock('kpi', () => dashboardApi.getKpi(projectId), setKpi)
    if (shouldLoad('heatmap')) loadBlock('heatmap', () => dashboardApi.getSubmissionHeatmap(7, projectId), setHeatmap)
    if (shouldLoad('trend')) loadBlock('trend', () => dashboardApi.getProgressTrend(14, projectId), (data: any) => setTrend(data?.items || []))
    if (shouldLoad('input')) loadBlock('input', () => dashboardApi.getInputSummary(projectId), (data: any) => setInput(data?.items || []))
    if (shouldLoad('issues')) loadBlock('issues', () => dashboardApi.getIssuesDistribution(projectId), (data: any) => setIssues(data?.items || []))
    if (shouldLoad('pilot')) loadBlock('pilot', () => dashboardApi.getPilotMetrics(90, projectId), setPilot)
    if (showCompare && shouldLoad('compare')) loadBlock('compare', dashboardApi.getMultiProjectSummary, setCompare)
  }, [currentProject?.id, projectLoading, loadBlock, showCompare])

  useEffect(() => { refresh() }, [refresh, projectKey])

  const retry = (key: DashboardBlock) => () => refresh([key])
  return <Box>
    <PageHeader title="项目看板" subtitle={currentProject ? `${currentProject.name} — 实时聚合各分部分项施工数据` : '实时聚合各分部分项施工数据'} />

    {isTechnician ? <Alert severity="info" sx={{ mb: 2 }} action={<Button color="inherit" onClick={() => navigate('/images')}>进入今日填报</Button>}>
      技术员主线：现场影像归档 → 核对识别结果 → 生成并补齐日报 → 提交复核。
    </Alert> : isAdmin ? <Alert severity="info" sx={{ mb: 2 }}>
      公司管理视角：上方为当前项目口径；下方“公司项目组合”用于跨项目比较，两个口径不混算。
    </Alert> : <Alert severity="info" sx={{ mb: 2 }} action={<Button color="inherit" onClick={() => navigate('/records?tab=daily&status=pending_review')}>处理待复核</Button>}>
      项目管理视角：优先处理待复核日报和证据缺口，再查看项目进度、产值与计划偏差。
    </Alert>}

    {blockStates.kpi === 'error' ? (
      <Card sx={{ mb: 3 }}><CardContent><BlockContent state="error" onRetry={retry('kpi')} height={120}><></></BlockContent></CardContent></Card>
    ) : (
      <Grid container spacing={2} sx={{ mb: 3 }}>
        {[
          [isAdmin ? '今日审核率' : '待复核日报', isAdmin ? (kpi?.today_submission_rate || 0) : (kpi?.pending_review_count || 0), isAdmin ? '%' : '条', <DashboardIcon />, '#1565A0', isAdmin ? '当前项目当日日报' : '需要项目管理人员处理'],
          ['在建分部分项', kpi?.active_workpoints || 0, '个', <BusinessIcon />, '#E07B39', '当前在建分部分项'],
          ['当日人员投入', kpi?.today_personnel || 0, '人', <GroupIcon />, '#2E7D5B', '当日日报结构化汇总'],
          ['待处理问题', kpi?.pending_issues || 0, '个', <WarningIcon />, '#C0392B', '现场问题待跟进'],
        ].map(([title, value, unit, icon, color, subtitle]) => <Grid item xs={12} sm={6} md={3} key={title as string}>
          {blockStates.kpi === 'loading' ? <Skeleton variant="rounded" height={120} /> : <KpiCard title={title as string} value={value as number} unit={unit as string} icon={icon as React.ReactNode} color={color as string} subtitle={subtitle as string} />}
        </Grid>)}
      </Grid>
    )}

    <Grid container spacing={2}>
      <Grid item xs={12} md={7}><ChartCard title="日报提交热力图" state={blockStates.heatmap} onRetry={retry('heatmap')}><SubmissionHeatmap data={heatmap} /></ChartCard></Grid>
      <Grid item xs={12} md={5}><ChartCard title="累计产值趋势" state={blockStates.trend} onRetry={retry('trend')}><ProgressTrend data={trend} /></ChartCard></Grid>
      <Grid item xs={12} md={6}><ChartCard title="人员机械投入" state={blockStates.input} onRetry={retry('input')}><InputBarChart data={input} /></ChartCard></Grid>
      <Grid item xs={12} md={6}><ChartCard title="现场问题分布" state={blockStates.issues} onRetry={retry('issues')}><ProblemPieChart data={issues} /></ChartCard></Grid>
    </Grid>

    {showCompare && <Box sx={{ mt: 2 }}><ChartCard title="公司项目组合" state={blockStates.compare} onRetry={retry('compare')} height={200}><MultiProjectCompare projects={compare} /></ChartCard></Box>}

    {(pilot || blockStates.pilot !== 'ready') && <Card sx={{ mt: 2 }}><CardContent>
      <Typography variant="h6" sx={{ color: '#1F2933', mb: 1.5 }}>试点量化指标{pilot && <Typography component="span" variant="caption" sx={{ color: '#5A6675', ml: 1 }}>近 {pilot.days} 天 · 样本 {pilot.sample_size} 份</Typography>}</Typography>
      <BlockContent state={blockStates.pilot} onRetry={retry('pilot')} height={120}>{pilot && <Grid container spacing={2}>
        <Grid item xs={12} sm={6} md={3}><Metric label="平均编制耗时" value={pilot.avg_edit_minutes !== null ? `${pilot.avg_edit_minutes} 分钟` : '—'} hint="目标：≤15 分钟" color="#1565A0" /></Grid>
        <Grid item xs={12} sm={6} md={3}><Metric label="AI 草稿可用率" value={pilot.ai_usable_rate !== null ? `${pilot.ai_usable_rate}%` : '—'} hint="目标：≥85%" color="#2E7D5B" /></Grid>
        <Grid item xs={12} sm={6} md={3}><Metric label="AI 字段修改率" value={pilot.ai_modified_field_ratio !== null ? `${pilot.ai_modified_field_ratio}%` : '—'} hint={`AI 草稿 ${pilot.ai_draft_count} 份`} color="#B85E22" /></Grid>
        <Grid item xs={12} sm={6} md={3}><Metric label="样本说明" value={pilot.note || `已提交 ${pilot.sample_size} 份日报参与统计`} hint="" color="#1F2933" /></Grid>
      </Grid>}</BlockContent>
    </CardContent></Card>}
  </Box>
}

const ChartCard: React.FC<{ title: string; state: BlockState; onRetry: () => void; height?: number; children: React.ReactNode }> = ({ title, state, onRetry, height = 300, children }) => <Card><CardContent><Typography variant="h6" sx={{ color: '#1F2933', mb: 2 }}>{title}</Typography><BlockContent state={state} onRetry={onRetry} height={height}>{children}</BlockContent></CardContent></Card>

const Metric: React.FC<{ label: string; value: string; hint: string; color: string }> = ({ label, value, hint, color }) => <Box sx={{ p: 1.5, bgcolor: '#F4F6F9', borderRadius: 1 }}><Typography variant="caption" sx={{ color: '#5A6675' }}>{label}</Typography><Typography variant="h5" sx={{ color }}>{value}</Typography>{hint && <Typography variant="caption" sx={{ color: '#5A6675' }}>{hint}</Typography>}</Box>

export default DashboardPage
