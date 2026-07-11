/** DashboardPage — 项目看板 */
import React, { useEffect, useState } from 'react'
import { Grid, Card, CardContent, Box, Typography } from '@mui/material'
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
import { dashboardApi } from '../api/dashboard'
import { useProject } from '../store/ProjectContext'
import type { KpiData, SubmissionHeatmapData, InputSummaryItem, IssueItem } from '../types'

const DashboardPage: React.FC = () => {
  const { currentProject, projectKey } = useProject()
  const [kpi, setKpi] = useState<KpiData | null>(null)
  const [heatmap, setHeatmap] = useState<SubmissionHeatmapData | null>(null)
  const [trend, setTrend] = useState<any[]>([])
  const [input, setInput] = useState<InputSummaryItem[]>([])
  const [issues, setIssues] = useState<IssueItem[]>([])

  useEffect(() => {
    const pid = currentProject?.id
    Promise.all([
      dashboardApi.getKpi(pid),
      dashboardApi.getSubmissionHeatmap(7, pid),
      dashboardApi.getProgressTrend(14, pid),
      dashboardApi.getInputSummary(pid),
      dashboardApi.getIssuesDistribution(pid),
    ]).then(([k, h, t, i, iss]) => {
      setKpi(k.data)
      setHeatmap(h.data)
      setTrend(t.data?.items || [])
      setInput(i.data?.items || [])
      setIssues(iss.data?.items || [])
    }).catch(console.error)
  }, [currentProject?.id, projectKey])

  return (
    <Box>
      <PageHeader title="项目看板" subtitle={currentProject ? `${currentProject.name} — 实时聚合各工点施工数据` : '实时聚合各工点施工数据'} />

      {/* KPI 卡片 */}
      <Grid container spacing={2} sx={{ mb: 3 }}>
        <Grid item xs={12} sm={6} md={3}>
          <KpiCard title="今日提交率" value={kpi?.today_submission_rate || 0} unit="%" icon={<DashboardIcon />} color="#1565A0" />
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <KpiCard title="在施工点" value={kpi?.active_workpoints || 0} unit="个" icon={<BusinessIcon />} color="#E07B39" />
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <KpiCard title="当日人员投入" value={kpi?.today_personnel || 0} unit="人" icon={<GroupIcon />} color="#2E7D5B" />
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <KpiCard title="待处理问题" value={kpi?.pending_issues || 0} unit="个" icon={<WarningIcon />} color="#C0392B" />
        </Grid>
      </Grid>

      {/* 图表区 */}
      <Grid container spacing={2}>
        <Grid item xs={12} md={7}>
          <Card><CardContent>
            <Typography variant="h6" sx={{ color: '#1F2933', mb: 2 }}>日报提交热力图</Typography>
            <SubmissionHeatmap data={heatmap} />
          </CardContent></Card>
        </Grid>
        <Grid item xs={12} md={5}>
          <Card><CardContent>
            <Typography variant="h6" sx={{ color: '#1F2933', mb: 2 }}>施工进度趋势</Typography>
            <ProgressTrend data={trend} />
          </CardContent></Card>
        </Grid>
        <Grid item xs={12} md={6}>
          <Card><CardContent>
            <Typography variant="h6" sx={{ color: '#1F2933', mb: 2 }}>人员机械投入</Typography>
            <InputBarChart data={input} />
          </CardContent></Card>
        </Grid>
        <Grid item xs={12} md={6}>
          <Card><CardContent>
            <Typography variant="h6" sx={{ color: '#1F2933', mb: 2 }}>现场问题分布</Typography>
            <ProblemPieChart data={issues} />
          </CardContent></Card>
        </Grid>
      </Grid>
    </Box>
  )
}

export default DashboardPage
