/** 工作台：主要入口。按 领导 / 工程 / 商务 / 安全质量 / 现场 视角组织"先看什么、该做什么" */
import React, { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Alert, Box, Button, Chip, CircularProgress, Grid, LinearProgress, Paper, Stack, Tab, Tabs, Typography,
} from '@mui/material'
import { useAuth } from '../hooks/useAuth'
import { useProject } from '../store/ProjectContext'
import {
  RISK_COLOR, RISK_LABEL, fmtMoney, fmtNum, siteloopApi,
  type Activity, type ViewKey, type Workbench,
} from '../api/siteloop'
import { KpiCard, SectionTitle, SuggestionCard, WeeklyValueChart } from '../components/siteloop/shared'
import ActivityDrawer from '../components/siteloop/ActivityDrawer'
import HazardConfirmButton from '../components/siteloop/HazardConfirmButton'
import { actionFor } from '../components/siteloop/ActionFor'

const VIEW_ORDER: ViewKey[] = ['leader', 'engineering', 'commercial', 'safety', 'field']

const DeviationRow: React.FC<{ a: Partial<Activity>; onOpen: () => void }> = ({ a, onOpen }) => (
  <Paper variant="outlined" sx={{ p: 1.25, cursor: 'pointer', '&:hover': { borderColor: '#1565A0' } }} onClick={onOpen} data-testid="deviation-row">
    <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap">
      <Chip size="small" label={RISK_LABEL[a.risk || 'unknown']} sx={{ bgcolor: RISK_COLOR[a.risk || 'unknown'], color: '#fff', fontWeight: 700, height: 22 }} />
      <Typography sx={{ fontWeight: 700, fontSize: 13.5 }}>{a.task_code}</Typography>
      <Typography sx={{ fontSize: 13.5, minWidth: 0, flex: 1 }} noWrap>{a.task_name}</Typography>
      {a.is_critical && <Chip size="small" label="关键" variant="outlined" color="error" sx={{ height: 20 }} />}
    </Stack>
    <Stack direction="row" gap={2} sx={{ mt: 0.75, fontSize: 12.5, color: '#475569' }} flexWrap="wrap">
      {a.actual_pct !== undefined && a.actual_pct !== null && <span>实物 {a.actual_pct}% / 计划 {a.planned_pct ?? '—'}%</span>}
      {a.slip_workdays !== undefined && a.slip_workdays !== null && <span>预测滞后 <b style={{ color: '#C0392B' }}>{a.slip_workdays}</b> 工作日</span>}
      {a.total_float_days !== undefined && a.total_float_days !== null && <span>总浮时 {a.total_float_days} 天</span>}
      {a.forecast_finish && <span>预测完成 {a.forecast_finish}</span>}
    </Stack>
    {a.causes && a.causes.length > 0 && <Typography sx={{ fontSize: 12, color: '#7B8794', mt: 0.5 }} noWrap>线索：{a.causes.map((c) => c.text).join('；')}</Typography>}
  </Paper>
)

const LeaderView: React.FC<{ d: Workbench; projectId: string; reload: () => void }> = ({ d, projectId, reload }) => {
  const navigate = useNavigate()
  const [act, setAct] = useState<Activity | null>(null)
  const v = d.kpis.value?.[0]
  const sch = d.kpis.schedule || {}
  const spiTone = v?.spi === null || v?.spi === undefined ? 'neutral' : v.spi >= 0.95 ? 'good' : v.spi >= 0.85 ? 'warn' : 'bad'
  return (
    <>
      <Alert severity={sch.high ? 'warning' : 'info'} icon={false} sx={{ mb: 2, fontSize: 14 }} data-testid="leader-briefing">
        <b>今日要点：</b>{d.briefing.text}
        <Typography component="span" sx={{ fontSize: 11, color: '#7B8794', ml: 1 }}>（{d.briefing.engine}）</Typography>
      </Alert>
      <Grid container spacing={1.5} sx={{ mb: 2 }}>
        <Grid item xs={6} md={3}><KpiCard testId="kpi-value" label="产值进度（已批准EV / 计划PV）" value={v ? `${v.ev_pct ?? '—'}%` : '—'} sub={v ? `计划应完成 ${v.pv_pct ?? '—'}%｜SPI ${v.spi ?? '—'}｜${fmtMoney(v.ev, v.currency)}` : '缺计划或价格'} tone={spiTone as any} onClick={() => navigate('/progress?tab=value')} /></Grid>
        <Grid item xs={6} md={3}><KpiCard testId="kpi-schedule" label="工期风险" value={`${sch.high ?? 0} 高 / ${sch.medium ?? 0} 中`} sub={sch.max_completion_delay_lower_bound_workdays ? `超浮时最大 ${sch.max_completion_delay_lower_bound_workdays} 工作日` : '未见超浮时作业'} tone={sch.high ? 'bad' : sch.medium ? 'warn' : 'good'} onClick={() => navigate('/progress?tab=schedule')} /></Grid>
        <Grid item xs={6} md={3}><KpiCard testId="kpi-safety" label="安全质量" value={`${d.kpis.safety.high_open} 项高风险`} sub={`逾期整改 ${d.kpis.safety.overdue} 项`} tone={d.kpis.safety.overdue || d.kpis.safety.high_open ? 'bad' : 'good'} onClick={() => navigate('/safety')} /></Grid>
        <Grid item xs={6} md={3}><KpiCard label="待审核报量" value={d.kpis.pending_review} sub="未计入以上统计" tone={d.kpis.pending_review > 10 ? 'warn' : 'neutral'} onClick={() => navigate('/review')} /></Grid>
      </Grid>
      {sch.statement && <Typography sx={{ fontSize: 13, color: '#475569', mb: 2 }} data-testid="schedule-statement">📌 {sch.statement}</Typography>}
      <Grid container spacing={2}>
        <Grid item xs={12} md={6}>
          <SectionTitle hint="点开看计算依据与原因">进度偏差</SectionTitle>
          <Stack gap={1}>
            {d.deviations.length === 0 && <Typography sx={{ color: '#7B8794', fontSize: 13 }}>未发现中高风险作业</Typography>}
            {d.deviations.map((a: Activity) => <DeviationRow key={a.p6_task_id} a={a} onOpen={() => setAct(a)} />)}
          </Stack>
        </Grid>
        <Grid item xs={12} md={6}>
          <SectionTitle hint={`${d.decisions.total} 项`} action={<Button size="small" onClick={() => navigate('/agents')}>全部建议</Button>}>需要您决策</SectionTitle>
          <Stack gap={1}>
            {d.decisions.items.length === 0 && <Typography sx={{ color: '#7B8794', fontSize: 13 }}>暂无待决策事项。可在"进度分析"运行进度分析师生成。</Typography>}
            {d.decisions.items.map((s: any) => <SuggestionCard key={s.id} s={s} compact onChanged={reload} primary={actionFor(s, reload)} />)}
          </Stack>
        </Grid>
        <Grid item xs={12} md={7}>
          <SectionTitle hint="累计；外部台账按真实/仿真分列">产值曲线</SectionTitle>
          <Paper variant="outlined" sx={{ p: 1 }}><WeeklyValueChart weekly={d.weekly} /></Paper>
        </Grid>
        <Grid item xs={12} md={5}>
          <SectionTitle hint="实物量口径，不同单位不相加">主要工程量</SectionTitle>
          <Paper variant="outlined" sx={{ p: 1.5 }}>
            {d.quantity_groups.slice(0, 7).map((g: any) => (
              <Box key={`${g.group}-${g.unit}`} sx={{ mb: 1.25 }}>
                <Stack direction="row" justifyContent="space-between"><Typography sx={{ fontSize: 13 }}>{g.group}</Typography>
                  <Typography sx={{ fontSize: 12, color: '#5A6675' }}>{fmtNum(g.actual)} / {fmtNum(g.target)} {g.unit}</Typography></Stack>
                <Box sx={{ position: 'relative' }}>
                  <LinearProgress variant="determinate" value={Math.min(100, g.actual_pct || 0)} sx={{ height: 8, borderRadius: 4 }} />
                  {g.planned_pct !== null && <Box title={`计划至今 ${g.planned_pct}%`} sx={{ position: 'absolute', top: -2, left: `${Math.min(100, g.planned_pct)}%`, width: 2, height: 12, bgcolor: '#C0392B' }} />}
                </Box>
                <Typography sx={{ fontSize: 11, color: '#7B8794' }}>完成 {g.actual_pct ?? '—'}%｜计划至今 {g.planned_pct ?? '—'}%（红线）</Typography>
              </Box>
            ))}
          </Paper>
        </Grid>
      </Grid>
      <ActivityDrawer activity={act} projectId={projectId} onClose={() => setAct(null)} method={d.method} />
    </>
  )
}

const EngineeringView: React.FC<{ d: Workbench; projectId: string; reload: () => void }> = ({ d, projectId, reload }) => {
  const navigate = useNavigate()
  const [act, setAct] = useState<Activity | null>(null)
  return (
    <Grid container spacing={2}>
      <Grid item xs={12} md={6}>
        <SectionTitle hint={`共 ${d.todo.pending_review} 份`} action={<Button size="small" variant="contained" onClick={() => navigate('/review')}>去审核</Button>}>待我审核的报量</SectionTitle>
        <Stack gap={0.75}>
          {d.todo.reviews.slice(0, 8).map((r: any) => (
            <Paper key={r.id} variant="outlined" sx={{ p: 1, cursor: 'pointer' }} onClick={() => navigate(`/daily-logs/${r.id}`)}>
              <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap">
                <Typography sx={{ fontSize: 13, fontWeight: 600 }}>{r.date}</Typography>
                <Typography sx={{ fontSize: 13 }}>{r.construction_part} {r.process}</Typography>
                <Typography sx={{ fontSize: 13, fontWeight: 700 }}>{r.quantity} {r.unit}</Typography>
                {r.flags.map((f: any, i: number) => <Chip key={i} size="small" color={f.severity === 'high' ? 'error' : 'warning'} label={`AI审核：${f.kind}`} sx={{ height: 20 }} />)}
                {r.created_by_self && <Chip size="small" label="本人编制，不能自批" sx={{ height: 20 }} />}
              </Stack>
            </Paper>
          ))}
          {d.todo.reviews.length === 0 && <Typography sx={{ color: '#7B8794', fontSize: 13 }}>无待审核报量</Typography>}
        </Stack>
        <SectionTitle hint="计划窗口内今天还没有报量的任务">今日未报</SectionTitle>
        <Stack direction="row" gap={0.75} flexWrap="wrap">
          {d.unreported_today.map((u: any) => <Chip key={u.work_task_id} label={`${u.task_code}｜${u.label}`} size="small" />)}
          {d.unreported_today.length === 0 && <Typography sx={{ color: '#7B8794', fontSize: 13 }}>无</Typography>}
        </Stack>
        {(d.todo.my_issues.length > 0 || d.todo.returned.length > 0) && <>
          <SectionTitle>我的整改 / 被退回</SectionTitle>
          {d.todo.my_issues.map((i: any) => <Typography key={i.id} sx={{ fontSize: 13 }}>• {i.title}（{i.status}，期限 {i.deadline}）</Typography>)}
          {d.todo.returned.map((l: any) => <Typography key={l.id} sx={{ fontSize: 13 }}>• 退回：{l.date} {l.process}</Typography>)}
        </>}
      </Grid>
      <Grid item xs={12} md={6}>
        <SectionTitle>进度风险</SectionTitle>
        <Stack gap={1}>{d.risks.map((a: Activity) => <DeviationRow key={a.p6_task_id} a={a} onOpen={() => setAct(a)} />)}</Stack>
        <SectionTitle hint={`${d.agent_flags.total} 条`}>数据审核员提示</SectionTitle>
        <Stack gap={1}>{d.agent_flags.items.map((s: any) => <SuggestionCard key={s.id} s={s} compact onChanged={reload} primary={actionFor(s, reload)} />)}</Stack>
      </Grid>
      <ActivityDrawer activity={act} projectId={projectId} onClose={() => setAct(null)} />
    </Grid>
  )
}

const CommercialView: React.FC<{ d: Workbench; reload: () => void }> = ({ d, reload }) => {
  const navigate = useNavigate()
  const v = d.value?.[0]
  const cov = d.coverage
  return (
    <>
      <Grid container spacing={1.5} sx={{ mb: 2 }}>
        <Grid item xs={6} md={3}><KpiCard label="已批准产值（EV）" value={fmtMoney(v?.ev, v?.currency)} sub={`合同口径BAC ${fmtMoney(v?.bac, v?.currency)}`} /></Grid>
        <Grid item xs={6} md={3}><KpiCard label="产值完成率" value={`${v?.ev_pct ?? '—'}%`} sub={`计划 ${v?.pv_pct ?? '—'}%｜SPI ${v?.spi ?? '—'}`} tone={v?.spi && v.spi < 0.9 ? 'bad' : 'neutral'} /></Grid>
        <Grid item xs={6} md={3}><KpiCard label="任务量价依据覆盖" value={`${cov.priced}/${cov.tasks}`} sub={`有目标量 ${cov.with_target}｜作业映射 ${cov.mapped_activities ?? '—'}/${cov.activities ?? '—'}`} tone={cov.priced < cov.tasks ? 'warn' : 'good'} /></Grid>
        <Grid item xs={6} md={3}><KpiCard label="待审核（未入账）" value={d.pending_review} sub="批准后才计产值" onClick={() => navigate('/review')} /></Grid>
      </Grid>
      <Grid container spacing={2}>
        <Grid item xs={12} md={7}>
          <SectionTitle>周度产值对照</SectionTitle>
          <Paper variant="outlined" sx={{ p: 1 }}><WeeklyValueChart weekly={d.weekly} cumulative={false} /></Paper>
          {d.notes?.map((n: string, i: number) => <Typography key={i} sx={{ fontSize: 12, color: '#7B8794', mt: 0.5 }}>• {n}</Typography>)}
        </Grid>
        <Grid item xs={12} md={5}>
          <SectionTitle hint={`${d.suggestions.total} 条`}>商务核算员建议</SectionTitle>
          <Stack gap={1}>{d.suggestions.items.map((s: any) => <SuggestionCard key={s.id} s={s} compact onChanged={reload} primary={actionFor(s, reload)} />)}
            {d.suggestions.items.length === 0 && <Typography sx={{ fontSize: 13, color: '#7B8794' }}>暂无。可在 AI 助手页运行"商务核算员"。</Typography>}</Stack>
        </Grid>
      </Grid>
    </>
  )
}

const SafetyView: React.FC<{ d: Workbench; reload: () => void }> = ({ d, reload }) => {
  const navigate = useNavigate()
  const p = d.pipeline
  return (
    <>
      <Grid container spacing={1.5} sx={{ mb: 2 }}>
        {[['待确认AI隐患', d.hazards.total, 'warn'], ['待派发', p.counts.open, 'neutral'], ['整改中', p.counts.dispatched + p.counts.rectifying, 'neutral'],
          ['待复查', p.counts.awaiting_review, 'warn'], ['逾期', p.overdue.length, p.overdue.length ? 'bad' : 'good']].map(([l, val, tone]) => (
          <Grid item xs={6} md={2.4} key={l as string}><KpiCard label={l as string} value={val as number} tone={tone as any} onClick={() => navigate('/safety')} /></Grid>
        ))}
      </Grid>
      <Grid container spacing={2}>
        <Grid item xs={12} md={7}>
          <SectionTitle action={<Button size="small" onClick={() => navigate('/safety')}>安全质量页</Button>}>待确认的疑似隐患</SectionTitle>
          <Stack gap={1}>{d.hazards.items.map((s: any) => <SuggestionCard key={s.id} s={s} onChanged={reload} primary={<HazardConfirmButton s={s} onDone={reload} />} />)}
            {d.hazards.items.length === 0 && <Typography sx={{ fontSize: 13, color: '#7B8794' }}>暂无</Typography>}</Stack>
        </Grid>
        <Grid item xs={12} md={5}>
          <SectionTitle>待复查</SectionTitle>
          {d.awaiting_review.map((i: any) => <Typography key={i.id} sx={{ fontSize: 13 }}>• {i.title}：{i.rectification_note}</Typography>)}
          <SectionTitle>逾期整改</SectionTitle>
          {p.overdue.map((i: any) => <Typography key={i.id} sx={{ fontSize: 13, color: '#C0392B' }}>• {i.title}（期限 {i.deadline}）</Typography>)}
        </Grid>
      </Grid>
    </>
  )
}

const FieldView: React.FC<{ d: Workbench }> = ({ d }) => (
  <Grid container spacing={2}>
    <Grid item xs={12}>
      <Alert severity="info">现场报量请用手机打开 <b>/mobile/</b>（语音/拍照/短文本快报），系统自动整理并推荐施工任务，只需确认数量。</Alert>
    </Grid>
    <Grid item xs={12} md={6}>
      <SectionTitle>我的快报</SectionTitle>
      {d.drafts.map((x: any) => <Typography key={x.id} sx={{ fontSize: 13 }}>• [{x.status === 'submitted' ? '已提交复核' : x.status}] {x.text}</Typography>)}
      {d.drafts.length === 0 && <Typography sx={{ fontSize: 13, color: '#7B8794' }}>暂无</Typography>}
    </Grid>
    <Grid item xs={12} md={6}>
      <SectionTitle>待我处理</SectionTitle>
      {d.returned.map((l: any) => <Typography key={l.id} sx={{ fontSize: 13 }}>• 被退回：{l.date} {l.process}</Typography>)}
      {d.my_issues.map((i: any) => <Typography key={i.id} sx={{ fontSize: 13 }}>• 整改：{i.title}（期限 {i.deadline}）</Typography>)}
      {d.returned.length + d.my_issues.length === 0 && <Typography sx={{ fontSize: 13, color: '#7B8794' }}>暂无</Typography>}
    </Grid>
  </Grid>
)

const WorkbenchPage: React.FC = () => {
  const { user } = useAuth()
  const { currentProject } = useProject()
  const [view, setView] = useState<ViewKey | null>(null)
  const [data, setData] = useState<Workbench | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const load = useCallback(() => {
    if (!currentProject) return
    setLoading(true); setError('')
    siteloopApi.workbench(currentProject.id, view || undefined)
      .then((r) => { setData(r.data); if (!view) setView(r.data.view) })
      .catch((e) => setError(e.message)).finally(() => setLoading(false))
  }, [currentProject?.id, view])
  useEffect(load, [load])
  if (!currentProject) return <Alert severity="info">请先在顶部选择项目</Alert>
  const isSim = currentProject.code?.endsWith('-SIM')
  return (
    <Box>
      <Stack direction="row" alignItems="center" gap={1.5} sx={{ mb: 1.5 }} flexWrap="wrap">
        <Typography sx={{ fontSize: 20, fontWeight: 800 }}>工作台</Typography>
        <Typography sx={{ color: '#5A6675', fontSize: 13 }}>{currentProject.name}｜{data?.as_of}</Typography>
        {isSim && <Chip size="small" color="warning" label="仿真演示数据" />}
        <Box sx={{ ml: 'auto' }} />
      </Stack>
      <Tabs value={view || false} onChange={(_, v) => setView(v)} sx={{ mb: 2, minHeight: 36, '& .MuiTab-root': { minHeight: 36, fontWeight: 700 } }}>
        {VIEW_ORDER.map((k) => <Tab key={k} value={k} label={`${data?.views?.[k] || k}${data?.default_view === k ? '（我的）' : ''}`} data-testid={`view-${k}`} />)}
      </Tabs>
      {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
      {loading && !data && <Stack alignItems="center" sx={{ py: 6 }}><CircularProgress /></Stack>}
      {loading && data && <LinearProgress sx={{ mb: 1 }} />}
      {data && data.view === 'leader' && <LeaderView d={data} projectId={currentProject.id} reload={load} />}
      {data && data.view === 'engineering' && <EngineeringView d={data} projectId={currentProject.id} reload={load} />}
      {data && data.view === 'commercial' && <CommercialView d={data} reload={load} />}
      {data && data.view === 'safety' && <SafetyView d={data} reload={load} />}
      {data && data.view === 'field' && <FieldView d={data} />}
      {user && data && <Typography sx={{ fontSize: 11, color: '#9AA5B1', mt: 3 }}>视角只决定展示顺序；能看和能做的范围仍由账号权限与项目授权决定。AI建议、人工确认、审批实绩与业主计量认证分别标注，不互相替代。</Typography>}
    </Box>
  )
}

export default WorkbenchPage
