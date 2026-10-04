import React, { useCallback, useEffect, useState, useRef } from 'react'
import {
  Box, Button, Grid, Stack, Table, TableBody, TableCell, TableHead, TableRow,
  Typography, Paper, Chip, useMediaQuery, useTheme,
} from '@mui/material'
import { useNavigate } from 'react-router-dom'
import { warningsApi, type WarningItem } from '../../api/warnings'
import { dashboardApi } from '../../api/dashboard'
import { useProject } from '../../store/ProjectContext'
import type { KpiData, PilotMetrics, ProjectCompareItem } from '../../types'
import ProgressTrend from '../charts/ProgressTrend'
import {
  EmptyHint, LoadingRows, MoreLink, SectionCard, StatBlock,
} from './shared'
import { ledgerAmountText, ledgerSourceLabel } from '../../utils/ledgerLabels'

/** 产值趋势数据点（与 ProgressTrend 组件约定一致） */
interface TrendPoint {
  currency?: string
  source_kind?: string
  date: string
  progress: number
  workpoint_name: string
}

const ExecutiveHome: React.FC = () => {
  const { currentProject, projects, projectKey } = useProject()
  const projectId = currentProject?.id
  const navigate = useNavigate()
  const mobile = useMediaQuery(useTheme().breakpoints.down('sm'))
  const [detailsOpen, setDetailsOpen] = useState(false)
  const currentScope = useRef(projectId)
  currentScope.current = projectId
  const dataRequest = useRef(0)

  const [risks, setRisks] = useState<WarningItem[]>([])
  const [riskError, setRiskError] = useState(false)
  const [riskLoading, setRiskLoading] = useState(true)
  useEffect(() => {
    if (!projectId) return
    let alive = true
    setRiskLoading(true); setRiskError(false); setRisks([])
    warningsApi.list({ project_id: projectId, page_size: 100 }).then(res => { if (alive) { const rank = { critical: 3, warning: 2, info: 1 }; setRisks(res.data.items.filter(w => !['closed', 'dismissed'].includes(w.status)).sort((a, b) => rank[b.severity] - rank[a.severity] || (a.due_date || '9999').localeCompare(b.due_date || '9999')).slice(0, 6)) } }).catch(() => { if (alive) setRiskError(true) }).finally(() => { if (alive) setRiskLoading(false) })
    return () => { alive = false }
  }, [projectId])
  const [kpi, setKpi] = useState<KpiData | null>(null)
  const pilotScopeKey = `${projectKey}:${projectId || ''}`
  const currentPilotScope = useRef(pilotScopeKey)
  currentPilotScope.current = pilotScopeKey
  const [pilotRecord, setPilotRecord] = useState<{ data: PilotMetrics; scope: string } | null>(null)
  const pilot = pilotRecord?.scope === pilotScopeKey ? pilotRecord.data : null
  const [compare, setCompare] = useState<ProjectCompareItem[]>([])
  const [trend, setTrend] = useState<unknown[]>([])
  const [states, setStates] = useState<Record<string, 'loading' | 'ready' | 'error'>>({
    kpi: 'loading', pilot: 'loading', compare: 'loading', trend: 'loading',
  })

  const load = useCallback(async () => {
    const ticket = ++dataRequest.current
    const scope = projectId
    const fresh = () => ticket === dataRequest.current && scope === currentScope.current
    setStates({ kpi: 'loading', pilot: 'loading', compare: 'loading', trend: 'loading' })
    setPilotRecord(null)
    dashboardApi.getKpi(projectId).then(res => { if (fresh()) { setKpi(res.data); setStates(s => ({ ...s, kpi: 'ready' })) } }).catch(() => { if (fresh()) setStates(s => ({ ...s, kpi: 'error' })) })
    dashboardApi.getPilotMetrics(90, projectId).then(res => { if (fresh() && pilotScopeKey === currentPilotScope.current) { setPilotRecord({ data: res.data, scope: pilotScopeKey }); setStates(s => ({ ...s, pilot: 'ready' })) } }).catch(() => { if (fresh() && pilotScopeKey === currentPilotScope.current) setStates(s => ({ ...s, pilot: 'error' })) })
    dashboardApi.getMultiProjectSummary().then(res => { if (fresh()) { setCompare(res.data || []); setStates(s => ({ ...s, compare: 'ready' })) } }).catch(() => { if (fresh()) setStates(s => ({ ...s, compare: 'error' })) })
    dashboardApi.getProgressTrend(14, projectId).then(res => { if (fresh()) { setTrend((res.data as { items?: TrendPoint[] })?.items || []); setStates(s => ({ ...s, trend: 'ready' })) } }).catch(() => { if (fresh()) setStates(s => ({ ...s, trend: 'error' })) })
  }, [projectId, pilotScopeKey])
  useEffect(() => { if (detailsOpen) load(); return () => { dataRequest.current += 1 } }, [load, projectKey, detailsOpen])

  const mine = compare.find((c) => c.project_id === projectId && c.project_id !== undefined)
  const multiProject = compare.length > 1
  const severityLabel = (w: WarningItem) => ({ critical: '严重', warning: '警告', info: '提示' })[w.severity]
  const statusLabel = (w: WarningItem) => ({ open: '待确认', acknowledged: '已确认', in_progress: '处置中', pending_review: '待复查', closed: '已关闭', dismissed: '已排除' })[w.status]

  return (
    <Box>
      <Paper variant="outlined" sx={{ p: 2, mb: 2 }}><Stack direction={{ xs: 'column', sm: 'row' }} gap={1.5} alignItems={{ sm: 'center' }}><Box sx={{ flex: 1 }}><Typography fontWeight={700}>施工任务 · 把履约判断落实到依据</Typography><Typography variant="body2" color="text.secondary" sx={{ mt: .5 }}>核对P6计划、现场影像与批准量，跟进关联风险，再回查周期报告。</Typography></Box><Button variant="outlined" onClick={() => navigate('/project-control/ledger?view=tasks')}>查看任务履约链</Button></Stack></Paper>
      <Paper variant="outlined" sx={{ p: 2, mb: 2 }}><Stack direction="row" gap={2} alignItems="center" flexWrap="wrap"><Box sx={{ flex: 1 }}><Typography fontWeight={700}>先把风险交到责任人手里</Typography><Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>核对责任人、处置期限与证据，持续跟进到复查关闭。</Typography></Box><Button variant="contained" onClick={() => navigate('/project-control/warnings')}>进入处置台</Button></Stack></Paper>
      <SectionCard title="优先跟进的预警" hint="按严重程度与期限排序，显示最近取数中的优先事项" flush sx={{ mb: 2 }}>
        {riskLoading ? <LoadingRows /> : riskError ? <EmptyHint text="预警取数失败" action={<MoreLink to="/project-control/warnings" text="打开预警台重试" />} /> : risks.length ? <Box data-testid="home-warning-list" sx={{ overflowX: mobile ? 'visible' : 'auto' }}>{mobile ? <Stack>{risks.map(w => <Box key={w.id} data-testid={`home-warning-${w.id}`} sx={{ px: 2, py: 1.5, borderTop: '1px solid', borderColor: 'divider', minWidth: 0 }}>
          <Stack direction="row" spacing={1} justifyContent="space-between" alignItems="flex-start"><Typography variant="body2" fontWeight={600} sx={{ minWidth: 0, overflowWrap: 'anywhere' }}>{w.title}</Typography><Chip size="small" variant="outlined" color={w.severity === 'critical' ? 'error' : w.severity === 'warning' ? 'warning' : 'default'} label={severityLabel(w)} /></Stack>
          <Typography variant="caption" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>{w.subject_label || '项目事项'}</Typography>
          <Typography variant="body2" sx={{ mt: .75, overflowWrap: 'anywhere' }}>责任人：{w.owner_name || '未指派'} · 期限：{w.due_date?.slice(0, 10) || '未设置'}</Typography>
          <Stack direction="row" spacing={1} alignItems="center" justifyContent="space-between" sx={{ mt: .75 }}><Chip size="small" variant="outlined" label={statusLabel(w)} /><Button size="small" onClick={() => navigate(`/project-control/warnings?focus=${w.id}`)}>跟进</Button></Stack>
        </Box>)}</Stack> : <Table size="small"><TableHead><TableRow><TableCell>事项与工程部位</TableCell><TableCell>责任人</TableCell><TableCell>期限</TableCell><TableCell>处置阶段</TableCell><TableCell align="right">操作</TableCell></TableRow></TableHead><TableBody>{risks.map(w => <TableRow key={w.id} data-testid={`home-warning-${w.id}`} hover><TableCell><Typography variant="body2" fontWeight={600}>{w.title}</Typography><Typography variant="caption" color="text.secondary">{severityLabel(w)} · {w.subject_label || '项目事项'}</Typography></TableCell><TableCell><Typography variant="body2" color={w.owner_name ? 'text.primary' : 'warning.main'}>{w.owner_name || '未指派'}</Typography></TableCell><TableCell>{w.due_date?.slice(0, 10) || '未设置'}</TableCell><TableCell><Chip size="small" variant="outlined" label={statusLabel(w)} /></TableCell><TableCell align="right"><Button size="small" onClick={() => navigate(`/project-control/warnings?focus=${w.id}`)}>跟进</Button></TableCell></TableRow>)}</TableBody></Table>}</Box> : <EmptyHint text="暂无未闭环预警" hint="未配置计划或未取得实绩时，需要继续核对数据覆盖情况" />}
      </SectionCard>
      <Stack direction="row" gap={1.5} sx={{ mb: 2 }} flexWrap="wrap"><MoreLink to="/project-control/plan/p6" text="核对P6计划与节点风险" /><MoreLink to="/project-control/progress-value" text="核对产值与来源" /><MoreLink to="/project-control/reports" text="查看报告交付" /></Stack>
      <Box component="details" open={detailsOpen} onToggle={event => setDetailsOpen(event.currentTarget.open)}><Typography component="summary" variant="body2" fontWeight={600} sx={{ cursor: 'pointer', mb: 2 }}>项目数据与 AI 使用记录</Typography>
      {/* ① 当前项目四个口径 —— 都是"点进去能看明细"的入口 */}
      <Grid container spacing={2} sx={{ mb: 2 }}>
        <Grid item xs={6} md={3}>
          <StatBlock
            label="在建分项"
            value={states.kpi === 'loading' ? null : (kpi?.active_workpoints ?? null)}
            unit="个"
            hint={kpi?.total_workpoints ? `全部 ${kpi.total_workpoints} 个 · 近 30 天有施工记录` : '近 30 天有施工记录'}
            color="#1565A0"
            to="/settings/project?tab=workpoints"
          />
        </Grid>
        <Grid item xs={6} md={3}>
          <StatBlock
            label="当日人员投入"
            value={states.kpi === 'loading' ? null : (kpi?.today_personnel ?? null)}
            unit="人"
            hint="由当日日报结构化字段汇总"
            color="#2E7D5B"
            to="/daily-logs"
          />
        </Grid>
        <Grid item xs={6} md={3}>
          <StatBlock
            label="累计影像"
            value={states.kpi === 'loading' ? null : (kpi?.total_images ?? null)}
            unit="张"
            hint="现场证据留底总量"
            color="#E07B39"
            to="/images"
          />
        </Grid>
        <Grid item xs={6} md={3}>
          <StatBlock
            label="累计产值"
            value={states.compare === 'loading' ? null : (mine?.total_output_value != null ? Math.round(mine.total_output_value) : null)}
            unit={mine?.currency || ''}
            hint={mine?.amounts?.length ? mine.amounts.map(a => `${ledgerAmountText(a.amount, a.currency)} · ${ledgerSourceLabel(a.source_kind)}`).join('；') : '尚无有价格依据的已入账实绩'}
            color="#1565A0"
            to="/project-control/progress-value"
          />
        </Grid>
      </Grid>

      {/* ② 项目组合健康度 —— 多项目时才出现，用台账不用图表 */}
      {multiProject && (
        <SectionCard
          flush
          title="其它授权项目汇总"
          hint="口径：提交率 = 已提交日报 ÷ 累计日报；仅统计启用中的项目"
          action={<MoreLink to="/settings/projects" text="项目管理" />}
          sx={{ mb: 2 }}
        >
          {states.compare === 'loading' ? (
            <LoadingRows rows={3} height={40} />
          ) : states.compare === 'error' ? (
            <EmptyHint text="组合数据取数失败" action={<Button size="small" onClick={load}>重新加载</Button>} />
          ) : (
            <Box sx={{ overflowX: 'auto' }}>
              <Table size="small" sx={{ minWidth: 640 }}>
                <TableHead>
                  <TableRow>
                    {['项目', '日报累计', '提交率', '在建分项', '影像', '累计产值'].map((h, i) => (
                      <TableCell
                        key={h}
                        align={i === 0 ? 'left' : 'right'}
                        sx={{ color: '#5A6675', fontSize: 11.5, fontWeight: 600, bgcolor: '#FAFBFC', borderColor: '#EDF1F5', py: 1 }}
                      >
                        {h}
                      </TableCell>
                    ))}
                  </TableRow>
                </TableHead>
                <TableBody>
                  {compare.map((p) => {
                    const rate = Number(p.submission_rate) || 0
                    return (
                      <TableRow key={p.project_id} hover sx={{ '& td': { borderColor: '#EDF1F5', py: 1.25 } }}>
                        <TableCell>
                          <Typography sx={{ fontSize: 13, fontWeight: 600, color: '#1F2933' }}>
                            {p.name}
                          </Typography>
                          {p.code && (
                            <Typography sx={{ fontSize: 11, color: '#9AA5B1' }}>{p.code}</Typography>
                          )}
                        </TableCell>
                        <TableCell align="right" sx={{ fontSize: 13, fontVariantNumeric: 'tabular-nums' }}>
                          {p.total_daily_logs}
                        </TableCell>
                        <TableCell align="right" sx={{ fontSize: 13, fontVariantNumeric: 'tabular-nums' }}>
                          <Typography
                            component="span"
                            sx={{
                              fontSize: 13, fontWeight: 700,
                              color: rate >= 80 ? '#2E7D5B' : rate >= 50 ? '#B85E22' : '#C0392B',
                            }}
                          >
                            {rate}%
                          </Typography>
                        </TableCell>
                        <TableCell align="right" sx={{ fontSize: 13, fontVariantNumeric: 'tabular-nums' }}>
                          {p.active_workpoints}
                        </TableCell>
                        <TableCell align="right" sx={{ fontSize: 13, fontVariantNumeric: 'tabular-nums' }}>
                          {p.total_images}
                        </TableCell>
                        <TableCell align="right" sx={{ fontSize: 13, fontVariantNumeric: 'tabular-nums' }}>
                          {p.amounts?.length ? p.amounts.map(a => `${ledgerAmountText(a.amount, a.currency)} · ${ledgerSourceLabel(a.source_kind)}`).join('；') : '尚未入账/待核价'}
                        </TableCell>
                      </TableRow>
                    )
                  })}
                </TableBody>
              </Table>
            </Box>
          )}
        </SectionCard>
      )}

      <Grid container spacing={2}>
        {/* ③ 产值趋势 —— 只留这一张图，因为它是"趋势判断"唯一不可替代的形式 */}
        <Grid item xs={12} md={7}>
          <SectionCard
            title="累计产值趋势"
            hint={`近 14 天 · ${currentProject?.name || '当前项目'}`}
            // 图表自带高度，这里给足空间
          >
            {states.trend === 'loading' ? (
              <LoadingRows rows={1} height={260} />
            ) : states.trend === 'error' ? (
              <EmptyHint text="趋势取数失败" action={<Button size="small" onClick={load}>重新加载</Button>} />
            ) : trend.length === 0 ? (
              <EmptyHint text="尚无已入账产值形成趋势" hint="累计产值来自实绩账本净额；未入账或缺少计价依据时仍待核" />
            ) : (
              <ProgressTrend data={trend as never[]} />
            )}
          </SectionCard>
        </Grid>

        {/* ④ 按来源查看使用记录；墙钟间隔和文本编辑不作效果评价。 */}
        <Grid item xs={12} md={5}>
          <SectionCard
            title="日报与 AI 使用参考"
            hint={pilot ? `近 ${pilot.days} 天 · ${pilot.sample_size} 份已走提交链的日报` : '近 90 天统计'}
          >
            {states.pilot === 'loading' ? (
              <LoadingRows rows={2} height={72} />
            ) : states.pilot === 'error' ? (
              <EmptyHint text="指标取数失败" action={<Button size="small" onClick={load}>重新加载</Button>} />
            ) : !pilot || pilot.sample_size === 0 ? (
              <EmptyHint
                text="暂无已走提交链的日报"
                hint="主动工时和独立可用性尚未采集，不能据此声明节省比例"
              />
            ) : (
              <Stack spacing={1.5}>
                {pilot.source_groups?.length ? <Box>
                  <Stack spacing={1} sx={{ display: { xs: 'flex', sm: 'none' } }} data-testid="pilot-source-cards">
                    {pilot.source_groups.filter(group => group.sample_size > 0).map(group => <Box key={group.source_kind} sx={{ borderBottom: '1px solid', borderColor: 'divider', pb: 1 }}>
                      <Typography variant="body2" fontWeight={600}>{ledgerSourceLabel(group.source_kind)}</Typography>
                      <Typography variant="caption" color="text.secondary">{group.sample_size} 份记录 · {group.ai_draft_count} 份AI草稿</Typography>
                      <Grid container spacing={1} sx={{ mt: 0 }}>
                        <Grid item xs={6}><Typography variant="caption" color="text.secondary">提交墙钟间隔</Typography><Typography variant="body2">{group.wall_clock_avg_minutes == null ? '未知' : `${group.wall_clock_avg_minutes} 分钟`}</Typography><Typography variant="caption" color="text.secondary">{group.wall_clock_sample_count} 份有时间戳</Typography></Grid>
                        <Grid item xs={6}><Typography variant="caption" color="text.secondary">AI文本改动</Typography><Typography variant="body2">{group.text_edit_ratio == null ? '无可比输入' : `${group.text_edit_ratio}%`}</Typography><Typography variant="caption" color="text.secondary">{group.text_compared_field_count} 个可比字段</Typography></Grid>
                      </Grid>
                    </Box>)}
                  </Stack>
                  <Box sx={{ display: { xs: 'none', sm: 'block' }, overflowX: 'auto' }}>
                  <Table size="small" aria-label="按来源分列的日报使用参考" sx={{ minWidth: 420 }}>
                    <TableHead><TableRow><TableCell>来源</TableCell><TableCell align="right">记录 / AI草稿</TableCell><TableCell align="right">提交间隔</TableCell><TableCell align="right">文本改动</TableCell></TableRow></TableHead>
                    <TableBody>{pilot.source_groups.filter(group => group.sample_size > 0).map(group => <TableRow key={group.source_kind}>
                      <TableCell>{ledgerSourceLabel(group.source_kind)}</TableCell>
                      <TableCell align="right">{group.sample_size} / {group.ai_draft_count}</TableCell>
                      <TableCell align="right">{group.wall_clock_avg_minutes == null ? '未知' : `${group.wall_clock_avg_minutes} 分钟`}<Typography variant="caption" component="div" color="text.secondary">{group.wall_clock_sample_count} 份有时间戳</Typography></TableCell>
                      <TableCell align="right">{group.text_edit_ratio == null ? '无可比输入' : `${group.text_edit_ratio}%`}<Typography variant="caption" component="div" color="text.secondary">{group.text_compared_field_count} 个可比字段</Typography></TableCell>
                    </TableRow>)}</TableBody>
                  </Table></Box>
                </Box> : <Typography variant="body2" color="text.secondary">当前接口未提供来源分组，使用统计暂不能核对。</Typography>}
                <Typography variant="caption" color="text.secondary">提交间隔包含等待与返工，不代表主动工时。文本改动率只比较已有AI文本与当前稿，不能判定准确率或可用性。</Typography>
                <Typography variant="caption" color="text.secondary">尚无人工/系统配对计时与独立复核结果。演示、合成和未知来源不计入真实成效。</Typography>
                {pilot.source_groups?.some(group => group.missing_timestamp_count || group.invalid_timestamp_count || group.ai_without_comparable_snapshot_count) && <Typography variant="caption" color="warning.main">
                  缺时间戳 {pilot.source_groups.reduce((total, group) => total + group.missing_timestamp_count, 0)} 份 · 时间顺序异常 {pilot.source_groups.reduce((total, group) => total + group.invalid_timestamp_count, 0)} 份 · AI草稿缺可比原稿 {pilot.source_groups.reduce((total, group) => total + group.ai_without_comparable_snapshot_count, 0)} 份；缺项未补零。
                </Typography>}
                <MoreLink to="/project-control/ledger" text="核对原始施工记录" />
              </Stack>
            )}
          </SectionCard>
        </Grid>
      </Grid>

      <Typography sx={{ color: '#B0B9C4', fontSize: 11, mt: 2, textAlign: 'right' }}>
        口径：提交率 {projects.length} 个项目中的启用项目 · 产值来自已入账实绩账本净额，按币种和来源分别核对
      </Typography>
      </Box>
    </Box>
  )
}

export default ExecutiveHome
