/** DashboardPage — 项目看板（KPI + 图表 + 试点量化指标） */
import React, { useEffect, useState } from 'react'
import { Grid, Card, CardContent, Box, Typography, Skeleton, Chip } from '@mui/material'
import DashboardIcon from '@mui/icons-material/Dashboard'
import BusinessIcon from '@mui/icons-material/Business'
import GroupIcon from '@mui/icons-material/Group'
import WarningIcon from '@mui/icons-material/Warning'
import AutoAwesomeIcon from '@mui/icons-material/AutoAwesome'
import PageHeader from '../components/common/PageHeader'
import KpiCard from '../components/common/KpiCard'
import SubmissionHeatmap from '../components/charts/SubmissionHeatmap'
import ProgressTrend from '../components/charts/ProgressTrend'
import InputBarChart from '../components/charts/InputBarChart'
import ProblemPieChart from '../components/charts/ProblemPieChart'
import MultiProjectCompare from '../components/charts/MultiProjectCompare'
import { dashboardApi } from '../api/dashboard'
import { recognitionApi } from '../api/recognition'
import { useProject } from '../store/ProjectContext'
import { useAuth } from '../hooks/useAuth'
import type { KpiData, SubmissionHeatmapData, InputSummaryItem, IssueItem, PilotMetrics, AIStatus, ProjectCompareItem } from '../types'

const DashboardPage: React.FC = () => {
  const { currentProject, projectKey } = useProject()
  const { isAdmin, isManager } = useAuth()
  const showCompare = isAdmin || isManager
  const [kpi, setKpi] = useState<KpiData | null>(null)
  const [heatmap, setHeatmap] = useState<SubmissionHeatmapData | null>(null)
  const [trend, setTrend] = useState<any[]>([])
  const [input, setInput] = useState<InputSummaryItem[]>([])
  const [issues, setIssues] = useState<IssueItem[]>([])
  const [pilot, setPilot] = useState<PilotMetrics | null>(null)
  const [aiStatus, setAiStatus] = useState<AIStatus | null>(null)
  const [compare, setCompare] = useState<ProjectCompareItem[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    const pid = currentProject?.id
    setLoading(true)
    const tasks: Promise<any>[] = [
      dashboardApi.getKpi(pid),
      dashboardApi.getSubmissionHeatmap(7, pid),
      dashboardApi.getProgressTrend(14, pid),
      dashboardApi.getInputSummary(pid),
      dashboardApi.getIssuesDistribution(pid),
      dashboardApi.getPilotMetrics(90, pid),
      recognitionApi.getStatus().catch(() => null),
    ]
    if (showCompare) tasks.push(dashboardApi.getMultiProjectSummary().catch(() => []))
    Promise.all(tasks).then(([k, h, t, i, iss, p, ai, comp]) => {
      setKpi(k.data)
      setHeatmap(h.data)
      setTrend(t.data?.items || [])
      setInput(i.data?.items || [])
      setIssues(iss.data?.items || [])
      setPilot(p.data)
      setAiStatus(ai?.data || null)
      setCompare(comp?.data || [])
    }).catch(console.error).finally(() => setLoading(false))
  }, [currentProject?.id, projectKey, showCompare])

  return (
    <Box>
      <PageHeader title="项目看板" subtitle={currentProject ? `${currentProject.name} — 实时聚合各工点施工数据` : '实时聚合各工点施工数据'} />

      {/* AI 能力状态条 */}
      <Card sx={{ mb: 2, borderLeft: '4px solid #1565A0' }}>
        <CardContent sx={{ py: 1.5, display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 1.5 }}>
          <AutoAwesomeIcon sx={{ color: '#1565A0' }} />
          <Typography variant="body2" sx={{ color: '#1F2933', fontWeight: 600 }}>
            AI 识别能力
          </Typography>
          <Chip
            size="small"
            label={aiStatus?.mode === 'real' ? `已接入：${aiStatus.provider}` : aiStatus?.mode === 'demo' ? '演示模式（规则引擎）' : '未配置'}
            sx={{ bgcolor: aiStatus?.mode === 'real' ? 'rgba(46,125,91,0.12)' : 'rgba(224,161,0,0.12)', color: aiStatus?.mode === 'real' ? '#2E7D5B' : '#E0A100', fontWeight: 600 }}
          />
          <Typography variant="caption" sx={{ color: '#5A6675' }}>
            {aiStatus?.api_key_configured ? '大模型 API 已配置 · 照片上传后即可识别' : '演示环境使用规则引擎生成示例要素，配置 API Key 后启用真实多模态识别'}
          </Typography>
        </CardContent>
      </Card>

      {/* KPI 卡片 */}
      <Grid container spacing={2} sx={{ mb: 3 }}>
        <Grid item xs={12} sm={6} md={3}>
          {loading ? <Skeleton variant="rounded" height={120} /> : <KpiCard title="今日提交率" value={kpi?.today_submission_rate || 0} unit="%" icon={<DashboardIcon />} color="#1565A0" subtitle="目标 ≥90%" />}
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          {loading ? <Skeleton variant="rounded" height={120} /> : <KpiCard title="在施工点" value={kpi?.active_workpoints || 0} unit="个" icon={<BusinessIcon />} color="#E07B39" subtitle="当前在建工点" />}
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          {loading ? <Skeleton variant="rounded" height={120} /> : <KpiCard title="当日人员投入" value={kpi?.today_personnel || 0} unit="人" icon={<GroupIcon />} color="#2E7D5B" subtitle="当日日报结构化汇总" />}
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          {loading ? <Skeleton variant="rounded" height={120} /> : <KpiCard title="待处理问题" value={kpi?.pending_issues || 0} unit="个" icon={<WarningIcon />} color="#C0392B" subtitle="现场问题待跟进" />}
        </Grid>
      </Grid>

      {/* 图表区 */}
      <Grid container spacing={2}>
        <Grid item xs={12} md={7}>
          <Card><CardContent>
            <Typography variant="h6" sx={{ color: '#1F2933', mb: 2 }}>日报提交热力图</Typography>
            {loading ? <Skeleton variant="rounded" height={300} /> : <SubmissionHeatmap data={heatmap} />}
          </CardContent></Card>
        </Grid>
        <Grid item xs={12} md={5}>
          <Card><CardContent>
            <Typography variant="h6" sx={{ color: '#1F2933', mb: 2 }}>累计产值趋势</Typography>
            {loading ? <Skeleton variant="rounded" height={300} /> : <ProgressTrend data={trend} />}
          </CardContent></Card>
        </Grid>
        <Grid item xs={12} md={6}>
          <Card><CardContent>
            <Typography variant="h6" sx={{ color: '#1F2933', mb: 2 }}>人员机械投入</Typography>
            {loading ? <Skeleton variant="rounded" height={300} /> : <InputBarChart data={input} />}
          </CardContent></Card>
        </Grid>
        <Grid item xs={12} md={6}>
          <Card><CardContent>
            <Typography variant="h6" sx={{ color: '#1F2933', mb: 2 }}>现场问题分布</Typography>
            {loading ? <Skeleton variant="rounded" height={300} /> : <ProblemPieChart data={issues} />}
          </CardContent></Card>
        </Grid>
      </Grid>

      {/* 跨项目对比（管理视角） */}
      {showCompare && (
        <Box sx={{ mt: 2 }}>
          {loading ? <Skeleton variant="rounded" height={200} /> : <MultiProjectCompare projects={compare} />}
        </Box>
      )}

      {/* 试点量化指标（兑现初选表预期效果：编制耗时 + AI 草稿可用率） */}
      {pilot && (
        <Card sx={{ mt: 2 }}><CardContent>
          <Typography variant="h6" sx={{ color: '#1F2933', mb: 1.5 }}>
            试点量化指标
            <Typography component="span" variant="caption" sx={{ color: '#5A6675', ml: 1 }}>
              近 {pilot.days} 天 · 样本 {pilot.sample_size} 份
            </Typography>
          </Typography>
          <Grid container spacing={2}>
            <Grid item xs={12} sm={6} md={3}>
              <Box sx={{ p: 1.5, bgcolor: '#F4F6F9', borderRadius: 1 }}>
                <Typography variant="caption" sx={{ color: '#5A6675' }}>平均编制耗时</Typography>
                <Typography variant="h5" sx={{ color: '#1565A0' }}>
                  {pilot.avg_edit_minutes !== null ? `${pilot.avg_edit_minutes} 分钟` : '—'}
                </Typography>
                <Typography variant="caption" sx={{ color: '#5A6675' }}>目标：≤15 分钟</Typography>
              </Box>
            </Grid>
            <Grid item xs={12} sm={6} md={3}>
              <Box sx={{ p: 1.5, bgcolor: '#F4F6F9', borderRadius: 1 }}>
                <Typography variant="caption" sx={{ color: '#5A6675' }}>AI 草稿可用率</Typography>
                <Typography variant="h5" sx={{ color: '#2E7D5B' }}>
                  {pilot.ai_usable_rate !== null ? `${pilot.ai_usable_rate}%` : '—'}
                </Typography>
                <Typography variant="caption" sx={{ color: '#5A6675' }}>目标：≥85%</Typography>
              </Box>
            </Grid>
            <Grid item xs={12} sm={6} md={3}>
              <Box sx={{ p: 1.5, bgcolor: '#F4F6F9', borderRadius: 1 }}>
                <Typography variant="caption" sx={{ color: '#5A6675' }}>AI 字段修改率</Typography>
                <Typography variant="h5" sx={{ color: '#E07B39' }}>
                  {pilot.ai_modified_field_ratio !== null ? `${pilot.ai_modified_field_ratio}%` : '—'}
                </Typography>
                <Typography variant="caption" sx={{ color: '#5A6675' }}>AI 草稿 {pilot.ai_draft_count} 份</Typography>
              </Box>
            </Grid>
            <Grid item xs={12} sm={6} md={3}>
              <Box sx={{ p: 1.5, bgcolor: '#F4F6F9', borderRadius: 1 }}>
                <Typography variant="caption" sx={{ color: '#5A6675' }}>样本说明</Typography>
                <Typography variant="body2" sx={{ color: '#1F2933', mt: 0.5 }}>
                  {pilot.note || `已提交 ${pilot.sample_size} 份日报参与统计`}
                </Typography>
              </Box>
            </Grid>
          </Grid>
        </CardContent></Card>
      )}
    </Box>
  )
}

export default DashboardPage
