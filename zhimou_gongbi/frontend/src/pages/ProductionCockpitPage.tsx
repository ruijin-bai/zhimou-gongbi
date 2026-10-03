/**
 * PlanFulfillmentPanel — 数据资产中的计划兑现页签。
 * 只承载周计划、兑现偏差与现场证据，实际台账与产值分析仍由数据资产的其他页签负责。
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Alert, Box, Button, Card, CardContent, Chip, CircularProgress, Divider, Grid, Tabs, Tab, Accordion, AccordionSummary, AccordionDetails,
  Dialog, DialogActions, DialogContent, DialogTitle, FormControl, InputLabel,
  LinearProgress, MenuItem, Select, Table, TableBody, TableCell, TableContainer,
  TableHead, TableRow, TextField, Typography,
} from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import PageHeader from '../components/common/PageHeader'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'
import EditOutlinedIcon from '@mui/icons-material/EditOutlined'
import RefreshIcon from '@mui/icons-material/Refresh'
import ContentCopyIcon from '@mui/icons-material/ContentCopy'
import PhotoLibraryOutlinedIcon from '@mui/icons-material/PhotoLibraryOutlined'
import ReceiptLongOutlinedIcon from '@mui/icons-material/ReceiptLongOutlined'
import { useNavigate } from 'react-router-dom'
import { weekRangeOf } from '../utils/weekRange'
import { productionCockpitApi } from '../api/productionCockpit'
import { workpointsApi } from '../api/workpoints'
import { useProject } from '../store/ProjectContext'
import { useAuth } from '../hooks/useAuth'
import { useUIContext } from '../store/UIContext'
import { formatYuan } from '../utils/formatMoney'
import ConfirmDialog from '../components/common/ConfirmDialog'
import { QUANTITY_UNITS } from '../types'
import type { ProductionCockpitSummary, ProductionTaskStatus, ProductionTaskVariance, WeeklyPlanTask, Workpoint } from '../types'

const statusMeta: Record<ProductionTaskStatus, { label: string; color: string }> = {
  on_track: { label: '正常', color: '#2E7D5B' },
  behind: { label: '滞后', color: '#C0392B' },
  not_started: { label: '未开工', color: '#5A6675' },
  at_risk: { label: '有风险', color: '#E0A100' },
}

const valueOrDash = (value: number | null | undefined, digits = 0) =>
  value === null || value === undefined ? '—' : value.toLocaleString('zh-CN', { maximumFractionDigits: digits })

const percentOrDash = (value: number | null | undefined) => value === null || value === undefined ? '—' : `${value.toFixed(1)}%`

/** 本地时区日期格式化：toISOString 走 UTC，在 GMT+1（现场时区）会把日期整体挪一天。 */
const fmtLocalDate = (d: Date) => {
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${day}`
}

const mondayOf = (date: Date) => weekRangeOf(date)[0] // 阶段 5 纠偏：委托权威 helper

const addDaysStr = (dateStr: string, days: number) => {
  const d = new Date(`${dateStr}T12:00:00`)
  d.setDate(d.getDate() + days)
  return fmtLocalDate(d)
}

const ProductionCockpitPage: React.FC = () => {
  const navigate = useNavigate()
  const { currentProject, projectKey } = useProject()
  const { isAdmin, isManager, isTechnician } = useAuth()
  const { showSnackbar } = useUIContext()
  const canManagePlans = isAdmin || isManager
  const [view, setView] = useState('fulfillment')
  const [data, setData] = useState<ProductionCockpitSummary | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(false)
  const [plans, setPlans] = useState<WeeklyPlanTask[]>([])
  const [plansLoading, setPlansLoading] = useState(false)
  const [plansError, setPlansError] = useState(false)
  const [workpoints, setWorkpoints] = useState<Workpoint[]>([])
  const [reportScope, setReportScope] = useState<'project' | 'workpoint'>('project')
  const [reportWorkpointId, setReportWorkpointId] = useState('')
  const [inspectionWorkpointId, setInspectionWorkpointId] = useState('')
  const [planDialogOpen, setPlanDialogOpen] = useState(false)
  const [editingPlan, setEditingPlan] = useState<WeeklyPlanTask | null>(null)
  const [deletingPlan, setDeletingPlan] = useState<WeeklyPlanTask | null>(null)
  // 复制周计划：下周计划通常≈上周改 20%，不该每周重敲
  const [copyOpen, setCopyOpen] = useState(false)
  const [copyFrom, setCopyFrom] = useState('')
  const [copyTo, setCopyTo] = useState('')
  const [copyFactor, setCopyFactor] = useState('1')
  const [copying, setCopying] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    setError(false)
    try {
      const response = await productionCockpitApi.getSummary({
        project_id: currentProject?.id,
        workpoint_id: isTechnician && reportScope === 'workpoint' ? reportWorkpointId || undefined : undefined,
      })
      setData(response.data)
    } catch {
      setData(null)
      setError(true)
    } finally {
      setLoading(false)
    }
  }, [currentProject?.id, isTechnician, reportScope, reportWorkpointId])

  const loadPlans = useCallback(async () => {
    if (!canManagePlans || !currentProject?.id) {
      setPlans([])
      return
    }
    setPlansLoading(true)
    setPlansError(false)
    try {
      const response = await productionCockpitApi.listPlans({ project_id: currentProject.id, week_start: data?.period_start || mondayOf(new Date()) })
      setPlans(response.data || [])
    } catch {
      setPlans([])
      setPlansError(true)
    } finally {
      setPlansLoading(false)
    }
  }, [canManagePlans, currentProject?.id, data?.period_start])

  const openCopyDialog = useCallback(() => {
    const base = (data?.period_start as string) || mondayOf(new Date())
    setCopyFrom(base)
    setCopyTo(addDaysStr(base, 7))
    setCopyFactor('1')
    setCopyOpen(true)
  }, [data?.period_start])

  const submitCopy = async () => {
    if (!currentProject?.id || !copyFrom || !copyTo) return
    setCopying(true)
    try {
      const res = await productionCockpitApi.copyFromWeek({
        project_id: currentProject.id,
        from_week_start: copyFrom,
        to_week_start: copyTo,
        quantity_factor: Number(copyFactor) || 1,
      })
      setCopyOpen(false)
      await loadPlans()
      const d = res.data
      showSnackbar(
        `已复制 ${d.created} 条到 ${copyTo}` +
        (d.updated ? `，覆盖 ${d.updated} 条` : '') +
        (d.skipped ? `，跳过 ${d.skipped} 条（目标周已有计划）` : ''),
        d.created ? 'success' : 'warning',
      )
    } catch (err: any) {
      showSnackbar(err?.response?.data?.message || '复制失败', 'error')
    } finally {
      setCopying(false)
    }
  }

  const openPlanDialog = useCallback(async (plan: WeeklyPlanTask | null = null) => {
    if (!currentProject?.id) return
    setEditingPlan(plan)
    setPlanDialogOpen(true)
    if (workpoints.length) return
    try {
      const response = await workpointsApi.list(undefined, currentProject.id)
      setWorkpoints(response.data || [])
    } catch {
      setWorkpoints([])
    }
  }, [currentProject?.id, workpoints.length])

  useEffect(() => { load(); loadPlans() }, [load, loadPlans, projectKey])

  useEffect(() => {
    if (!currentProject?.id) {
      setWorkpoints([])
      return
    }
    workpointsApi.list(undefined, currentProject.id)
      .then((response) => setWorkpoints(response.data || []))
      .catch(() => setWorkpoints([]))
  }, [currentProject?.id, projectKey])

  const periodLabel = useMemo(() => {
    if (!data?.period_start || !data?.period_end) return '当前统计周期'
    return `${data.period_start} 至 ${data.period_end}`
  }, [data?.period_end, data?.period_start])

  const toolbar = <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
        {isTechnician && <>
          <FormControl size="small" sx={{ minWidth: 132 }}>
            <InputLabel>统计口径</InputLabel>
            <Select label="统计口径" value={reportScope} onChange={(e) => setReportScope(e.target.value as 'project' | 'workpoint')}>
              <MenuItem value="project">项目汇总</MenuItem>
              <MenuItem value="workpoint">分项</MenuItem>
            </Select>
          </FormControl>
          {reportScope === 'workpoint' && <FormControl size="small" sx={{ minWidth: 190 }}>
            <InputLabel>分项</InputLabel>
            <Select label="分项" value={reportWorkpointId} onChange={(e) => setReportWorkpointId(e.target.value)}>
              {workpoints.map((wp) => <MenuItem key={wp.id} value={wp.id}>{wp.code ? `${wp.code} · ${wp.name}` : wp.name}</MenuItem>)}
            </Select>
          </FormControl>}
          {reportScope === 'workpoint' && <Button variant="outlined" size="small" disabled={!reportWorkpointId} onClick={() => navigate(`/project-control/ledger?workpoint_id=${reportWorkpointId}`)}>查看台账</Button>}
        </>}
        {canManagePlans && view === 'plans' && <Button variant="outlined" size="small" startIcon={<ContentCopyIcon />} onClick={openCopyDialog}>复制到下周</Button>}

        <Button variant="outlined" size="small" startIcon={<RefreshIcon />} onClick={() => { load(); loadPlans() }} disabled={loading}>刷新数据</Button>
      </Box>

  return <Box>
    <PageHeader title="周计划兑现" subtitle="先核对本周偏差和现场证据，需要时再编制下一周期计划。" action={canManagePlans && <Button variant="contained" size="small" startIcon={<AddIcon />} onClick={() => openPlanDialog()}>新增周任务</Button>} />
    <Box sx={{ display: 'flex', gap: 2, alignItems: 'center', flexWrap: 'wrap', mb: 2 }}>
      {canManagePlans && <Tabs value={view} onChange={(_, next) => setView(next)}><Tab value="fulfillment" label="兑现与偏差" /><Tab value="plans" label="计划编制" /></Tabs>}
      <Box sx={{ flex: 1 }} />
      <Button size="small" onClick={() => navigate('/project-control/plan/p6')}>查看 P6 基线偏差</Button>
      {toolbar}
    </Box>
    {loading ? <Box sx={{ py: 10, display: 'flex', justifyContent: 'center' }}><CircularProgress /></Box> : error ? (
      <Card><CardContent sx={{ py: 6, textAlign: 'center' }}>
        <Typography sx={{ color: '#1F2933', fontWeight: 600 }}>计划兑现数据暂不可用</Typography>
        <Typography variant="body2" sx={{ color: '#5A6675', mt: 1 }}>请检查计划与日报汇总服务后重试；系统不会以零值替代未取得的数据。</Typography>
        <Button variant="outlined" size="small" sx={{ mt: 2 }} onClick={load}>重新加载</Button>
      </CardContent></Card>
    ) : view === 'plans' && canManagePlans ? <PlanMaintenance plans={plans} loading={plansLoading} error={plansError} onEdit={openPlanDialog} onDelete={setDeletingPlan} onRetry={loadPlans} /> : data ? <CockpitContent data={data} periodLabel={periodLabel} navigate={navigate} canManagePlans={canManagePlans} workpoints={workpoints} inspectionWorkpointId={inspectionWorkpointId} onInspectionWorkpointChange={setInspectionWorkpointId} showInspection={!(isTechnician && reportScope === 'workpoint')} /> : null}
    <PlanDialog
      open={planDialogOpen}
      projectId={currentProject?.id || ''}
      plan={editingPlan}
      workpoints={workpoints}
      defaultWeekStart={data?.period_start || mondayOf(new Date())}
      onClose={() => setPlanDialogOpen(false)}
      onSaved={async () => { setPlanDialogOpen(false); await Promise.all([load(), loadPlans()]) }}
    />
    <Dialog open={copyOpen} onClose={() => setCopyOpen(false)} maxWidth="xs" fullWidth>
      <DialogTitle>复制周计划</DialogTitle>
      <DialogContent>
        <Typography variant="body2" sx={{ color: '#5A6675', mb: 2 }}>
          把某一周的计划整体复制到目标周，下周计划通常只是上周调 20%，不必每周重录。
          目标周已有的分项会被跳过（不覆盖已确认的计划）。
        </Typography>
        <TextField
          fullWidth size="small" type="date" label="源周（周一）" sx={{ mb: 2, mt: 1 }}
          value={copyFrom} onChange={(e) => { setCopyFrom(e.target.value); setCopyTo(addDaysStr(e.target.value, 7)) }}
          InputLabelProps={{ shrink: true }}
        />
        <TextField
          fullWidth size="small" type="date" label="目标周（周一）" sx={{ mb: 2 }}
          value={copyTo} onChange={(e) => setCopyTo(e.target.value)}
          InputLabelProps={{ shrink: true }}
        />
        <TextField
          fullWidth size="small" type="number" label="整体调量系数"
          value={copyFactor} onChange={(e) => setCopyFactor(e.target.value)}
          helperText="1 = 与源周同量；1.1 = 目标量整体上浮 10%；目标产值随之重算"
          inputProps={{ min: 0.1, max: 100, step: 0.05 }}
        />
      </DialogContent>
      <DialogActions>
        <Button onClick={() => setCopyOpen(false)}>取消</Button>
        <Button variant="contained" onClick={submitCopy} disabled={copying || !copyFrom || !copyTo}>
          {copying ? '复制中…' : '复制'}
        </Button>
      </DialogActions>
    </Dialog>
    <ConfirmDialog
      open={!!deletingPlan}
      title="删除计划任务"
      content={deletingPlan ? `确认删除「${deletingPlan.name}」吗？删除后本周期的计划兑现口径会立即重新计算。` : ''}
      confirmText="删除"
      confirmColor="error"
      onCancel={() => setDeletingPlan(null)}
      onConfirm={async () => {
        if (!deletingPlan) return
        await productionCockpitApi.deletePlan(deletingPlan.id)
        setDeletingPlan(null)
        await Promise.all([load(), loadPlans()])
      }}
    />
  </Box>
}

const CockpitContent: React.FC<{ data: ProductionCockpitSummary; periodLabel: string; navigate: ReturnType<typeof useNavigate>; canManagePlans: boolean; workpoints: Workpoint[]; inspectionWorkpointId: string; onInspectionWorkpointChange: (id: string) => void; showInspection: boolean }> = ({ data, periodLabel, navigate, canManagePlans, workpoints, inspectionWorkpointId, onInspectionWorkpointChange, showInspection }) => {
  const quantityUnit = data.unit_label || '工程量单位'
  const hasPlan = data.planned_quantity !== null || data.planned_value !== null || data.total_task_count > 0

  return <>
    {!hasPlan && <Alert severity="warning" sx={{ mb: 2 }}>当前周期尚未录入计划任务。{canManagePlans ? '请使用右上角“新增周任务”补录后，再使用日报工程量自动计算兑现与偏差。' : '请联系项目经理补录计划。'}</Alert>}

    <Box sx={{ display: 'flex', gap: 3, flexWrap: 'wrap', p: 1.5, mb: 2, border: '1px solid #E2E8F0', bgcolor: '#fff' }}>
      <Typography variant="body2">周期 {periodLabel}</Typography>
      <Typography variant="body2">任务 <strong>{data.total_task_count}</strong> 项</Typography>
      <Typography variant="body2" color={data.behind_task_count > 0 ? 'error' : 'text.primary'}>滞后 <strong>{data.behind_task_count}</strong> 项</Typography>
      <Typography variant="body2">现场证据覆盖 {percentOrDash(data.evidence_coverage_rate)}</Typography>
    </Box>
    {showInspection && <Card sx={{ mb: 2 }}><CardContent sx={{ display: 'flex', gap: 1.25, alignItems: 'center', flexWrap: 'wrap', py: '14px !important' }}>
      <Box sx={{ mr: 1 }}><Typography variant="subtitle2" sx={{ color: '#1F2933' }}>分项逐项查看</Typography><Typography variant="caption" sx={{ color: '#5A6675' }}>不改变项目汇总口径，可单独回看该项的已审核日报、工程量和产值。</Typography></Box>
      <FormControl size="small" sx={{ minWidth: 230, flex: '1 1 230px' }}>
        <InputLabel>选择分项</InputLabel>
        <Select label="选择分项" value={inspectionWorkpointId} onChange={(e) => onInspectionWorkpointChange(e.target.value)}>
          {workpoints.map((wp) => <MenuItem key={wp.id} value={wp.id}>{wp.code ? `${wp.code} · ${wp.name}` : wp.name}</MenuItem>)}
        </Select>
      </FormControl>
      <Button variant="outlined" size="small" disabled={!inspectionWorkpointId} onClick={() => navigate(`/project-control/ledger?workpoint_id=${inspectionWorkpointId}`)}>查看台账</Button>
    </CardContent></Card>}


    <Card>
      <CardContent sx={{ pb: 0 }}>
        <Box sx={{ display: 'flex', justifyContent: 'space-between', gap: 2, alignItems: 'baseline', mb: 1.25 }}>
          <Box><Typography variant="h6" sx={{ color: '#1F2933' }}>偏差任务清单</Typography><Typography variant="caption" sx={{ color: '#5A6675' }}>优先处理滞后和风险任务；每项均保留日报与影像证据入口。</Typography></Box>
          <Chip size="small" label={`${data.variance_tasks.length} 项`} sx={{ fontWeight: 600, bgcolor: '#EEF2F6' }} />
        </Box>
      </CardContent>
      <TableContainer>
        <Table size="small" sx={{ minWidth: 940 }}>
          <TableHead><TableRow sx={{ bgcolor: '#F4F6F9' }}>
            <HeadCell>WBS / 分项</HeadCell><HeadCell align="right">计划</HeadCell><HeadCell align="right">实际</HeadCell><HeadCell align="right">完成率</HeadCell><HeadCell>偏差状态</HeadCell><HeadCell>责任人</HeadCell><HeadCell align="center">日报</HeadCell><HeadCell align="center">影像</HeadCell><HeadCell align="right">下钻</HeadCell>
          </TableRow></TableHead>
          <TableBody>
            {data.variance_tasks.length ? data.variance_tasks.map((task) => <VarianceRow key={task.id} task={task} navigate={navigate} />) : <TableRow><TableCell colSpan={9} align="center" sx={{ py: 5, color: '#5A6675' }}>暂无待跟进偏差任务</TableCell></TableRow>}
          </TableBody>
        </Table>
      </TableContainer>
    </Card>
    <Accordion disableGutters elevation={0} sx={{ mt: 2, '&:before': { display: 'none' } }}>
      <AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="subtitle2">周期量价概况</Typography></AccordionSummary>
      <AccordionDetails>
    <Grid container spacing={2} sx={{ mb: 2 }}>
      <Grid item xs={12} md={7}>
        <Card sx={{ height: '100%', borderTop: '3px solid #1565A0' }}><CardContent>
          <SectionTitle title="计划兑现" caption={periodLabel} />
          <Grid container spacing={2} sx={{ mt: 0 }}>
            <Metric label={`计划工程量（${quantityUnit}）`} value={valueOrDash(data.planned_quantity, 2)} />
            <Metric label={`实际工程量（${quantityUnit}）`} value={valueOrDash(data.actual_quantity, 2)} color="#1565A0" />
            <Metric label="计划完成率" value={percentOrDash(data.completion_rate)} color={data.variance_rate !== null && data.variance_rate < 0 ? '#C0392B' : '#2E7D5B'} />
          </Grid>
          <Box sx={{ mt: 2.25 }}>
            <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 0.75 }}>
              <Typography variant="caption" sx={{ color: '#5A6675' }}>计划兑现进度</Typography>
              <Typography variant="caption" sx={{ color: data.variance_rate !== null && data.variance_rate < 0 ? '#C0392B' : '#2E7D5B', fontWeight: 700 }}>{data.variance_rate === null ? '待计算偏差' : `偏差 ${data.variance_rate > 0 ? '+' : ''}${data.variance_rate.toFixed(1)}%`}</Typography>
            </Box>
            <LinearProgress variant="determinate" value={Math.min(100, Math.max(0, data.completion_rate ?? 0))} sx={{ height: 8, borderRadius: 0, bgcolor: '#E8EDF3', '& .MuiLinearProgress-bar': { bgcolor: data.variance_rate !== null && data.variance_rate < 0 ? '#C0392B' : '#1565A0' } }} />
          </Box>
        </CardContent></Card>
      </Grid>
      <Grid item xs={12} md={5}>
        <Card sx={{ height: '100%', borderTop: '3px solid #2E7D5B' }}><CardContent>
          <SectionTitle title="工程量与产值" caption="仅汇集已确认日报" />
          <Grid container spacing={2} sx={{ mt: 0 }}>
            <Metric label="本期计划产值" value={formatYuan(data.planned_value)} />
            <Metric label="本期实际产值" value={formatYuan(data.actual_value)} color="#2E7D5B" />
          </Grid>
          <Divider sx={{ my: 1.75 }} />
          <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 1 }}>
            <MiniMetric label="累计完成" value={formatYuan(data.completed_value)} />
            <MiniMetric label="可计量" value={formatYuan(data.measureable_value)} />
            <MiniMetric label="待计量" value={formatYuan(data.pending_measurement_value)} tone="#B85E22" />
          </Box>
        </CardContent></Card>
      </Grid>
    </Grid>



        <Typography variant="caption" color="text.secondary">实绩来自已批准日报；不同单位不合计，日报产值与认证计量分别核对。</Typography>
      </AccordionDetails>
    </Accordion>
  </>
}

const SectionTitle: React.FC<{ title: string; caption: string }> = ({ title, caption }) => <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 1, mb: 1.25 }}><Typography variant="h6" sx={{ color: '#1F2933' }}>{title}</Typography><Typography variant="caption" sx={{ color: '#5A6675' }}>{caption}</Typography></Box>
const Metric: React.FC<{ label: string; value: string; color?: string }> = ({ label, value, color = '#1F2933' }) => <Grid item xs={4}><Typography variant="caption" sx={{ color: '#5A6675', display: 'block' }}>{label}</Typography><Typography variant="h5" sx={{ color, fontWeight: 700, mt: 0.25, whiteSpace: 'nowrap' }}>{value}</Typography></Grid>
const MiniMetric: React.FC<{ label: string; value: string; tone?: string }> = ({ label, value, tone = '#1F2933' }) => <Box><Typography variant="caption" sx={{ color: '#5A6675', display: 'block' }}>{label}</Typography><Typography variant="body2" sx={{ color: tone, fontWeight: 700, mt: 0.25 }}>{value}</Typography></Box>
const HeadCell: React.FC<{ children: React.ReactNode; align?: 'left' | 'right' | 'center' }> = ({ children, align = 'left' }) => <TableCell align={align} sx={{ fontWeight: 700, color: '#44515F', whiteSpace: 'nowrap' }}>{children}</TableCell>

const VarianceRow: React.FC<{ task: ProductionTaskVariance; navigate: ReturnType<typeof useNavigate> }> = ({ task, navigate }) => {
  const meta = statusMeta[task.status]
  const goLog = () => task.evidence.daily_log_id && navigate(`/daily-logs/${task.evidence.daily_log_id}`)
  const goImage = () => task.evidence.latest_image_id && navigate(`/images?image_id=${task.evidence.latest_image_id}&from=${encodeURIComponent('/project-control/plan')}`)
  return <TableRow hover>
    <TableCell><Typography variant="body2" sx={{ fontWeight: 600, color: '#1F2933' }}>{task.workpoint_name}</Typography><Typography variant="caption" sx={{ color: '#5A6675' }}>{task.wbs_code || '未配置 WBS 编码'}</Typography></TableCell>
    <TableCell align="right">{valueOrDash(task.planned_quantity, 2)}<Unit unit={task.quantity_unit} /></TableCell>
    <TableCell align="right" sx={{ fontWeight: 600, color: '#1565A0' }}>{valueOrDash(task.actual_quantity, 2)}<Unit unit={task.quantity_unit} /></TableCell>
    <TableCell align="right"><Typography variant="body2" sx={{ fontWeight: 700, color: task.variance_rate !== null && task.variance_rate < 0 ? '#C0392B' : '#2E7D5B' }}>{percentOrDash(task.completion_rate)}</Typography><Typography variant="caption" sx={{ color: '#5A6675' }}>{task.variance_rate === null ? '' : `偏差 ${task.variance_rate > 0 ? '+' : ''}${task.variance_rate.toFixed(1)}%`}</Typography></TableCell>
    <TableCell><Chip size="small" label={meta.label} sx={{ bgcolor: `${meta.color}18`, color: meta.color, fontWeight: 700 }} /></TableCell>
    <TableCell>{task.owner_name || '未指定'}</TableCell>
    <TableCell align="center"><Button size="small" disabled={!task.evidence.daily_log_id} onClick={goLog} startIcon={<ReceiptLongOutlinedIcon />}>{task.evidence.daily_log_id ? task.evidence.daily_log_date || '查看' : '—'}</Button></TableCell>
    <TableCell align="center"><Button size="small" disabled={!task.evidence.latest_image_id} onClick={goImage} startIcon={<PhotoLibraryOutlinedIcon />}>{task.evidence.image_count || '—'}</Button></TableCell>
    <TableCell align="right"><Button size="small" onClick={() => navigate(`/project-control/progress-value?workpoint_id=${task.workpoint_id}&from=${encodeURIComponent('/project-control/plan')}`)}>产值</Button></TableCell>
  </TableRow>
}
const Unit: React.FC<{ unit: string | null }> = ({ unit }) => unit ? <Typography component="span" variant="caption" sx={{ color: '#5A6675', ml: 0.5 }}>{unit}</Typography> : null

const PlanMaintenance: React.FC<{ plans: WeeklyPlanTask[]; loading: boolean; error: boolean; onEdit: (plan: WeeklyPlanTask) => void; onDelete: (plan: WeeklyPlanTask) => void; onRetry: () => void }> = ({ plans, loading, error, onEdit, onDelete, onRetry }) => <Card sx={{ mb: 2 }}>
  <CardContent sx={{ pb: 0 }}>
    <Box sx={{ display: 'flex', justifyContent: 'space-between', gap: 2, alignItems: 'baseline', mb: 1.25 }}>
      <Box><Typography variant="h6" sx={{ color: '#1F2933' }}>本周期计划维护</Typography><Typography variant="caption" sx={{ color: '#5A6675' }}>按分项维护周目标；日报实际量自动归集，避免另建一套填报台账。</Typography></Box>

    </Box>
  </CardContent>
  {loading ? <Box sx={{ py: 3, textAlign: 'center' }}><CircularProgress size={22} /></Box> : error ? <Box sx={{ px: 2, pb: 2 }}><Alert severity="warning" action={<Button size="small" onClick={onRetry}>重试</Button>}>计划清单暂不可用</Alert></Box> : <TableContainer>
    <Table size="small" sx={{ minWidth: 860 }}><TableHead><TableRow sx={{ bgcolor: '#F4F6F9' }}>
      <HeadCell>任务</HeadCell><HeadCell>分项</HeadCell><HeadCell>计划周</HeadCell><HeadCell align="right">目标工程量</HeadCell><HeadCell align="right">目标产值</HeadCell><HeadCell>责任人</HeadCell><HeadCell align="right">操作</HeadCell>
    </TableRow></TableHead><TableBody>
      {plans.length ? plans.map((plan) => <TableRow key={plan.id} hover>
        <TableCell sx={{ fontWeight: 600 }}>{plan.name}</TableCell>
        <TableCell><Typography variant="body2">{plan.workpoint_name || '分项'}</Typography><Typography variant="caption" sx={{ color: '#5A6675' }}>{plan.workpoint_code || plan.workpoint_id}</Typography></TableCell>
        <TableCell>{plan.week_start}{plan.week_end ? ` 至 ${plan.week_end}` : ''}</TableCell>
        <TableCell align="right">{valueOrDash(plan.target_quantity, 2)}<Unit unit={plan.quantity_unit} /></TableCell>
        <TableCell align="right">{formatYuan(plan.target_output_value ?? (plan.unit_price === null ? null : plan.target_quantity * plan.unit_price))}</TableCell>
        <TableCell>{plan.owner_name || '未指定'}</TableCell>
        <TableCell align="right"><Button size="small" startIcon={<EditOutlinedIcon />} onClick={() => onEdit(plan)}>编辑</Button><Button size="small" color="error" startIcon={<DeleteOutlineIcon />} onClick={() => onDelete(plan)}>删除</Button></TableCell>
      </TableRow>) : <TableRow><TableCell colSpan={7} align="center" sx={{ py: 4, color: '#5A6675' }}>本周期尚无计划任务</TableCell></TableRow>}
    </TableBody></Table>
  </TableContainer>}
</Card>

interface PlanDialogProps {
  open: boolean
  projectId: string
  plan: WeeklyPlanTask | null
  workpoints: Workpoint[]
  defaultWeekStart: string
  onClose: () => void
  onSaved: () => Promise<void>
}

const PlanDialog: React.FC<PlanDialogProps> = ({ open, projectId, plan, workpoints, defaultWeekStart, onClose, onSaved }) => {
  const [workpointId, setWorkpointId] = useState('')
  const [weekStart, setWeekStart] = useState(defaultWeekStart)
  const [name, setName] = useState('')
  const [targetQuantity, setTargetQuantity] = useState('')
  const [quantityUnit, setQuantityUnit] = useState('m³')
  const [targetOutputValue, setTargetOutputValue] = useState('')
  const [unitPrice, setUnitPrice] = useState('')
  const [ownerName, setOwnerName] = useState('')
  const [description, setDescription] = useState('')
  const [saving, setSaving] = useState(false)
  const [formError, setFormError] = useState('')

  useEffect(() => {
    if (!open) return
    setFormError('')
    if (plan) {
      setWorkpointId(plan.workpoint_id)
      setWeekStart(plan.week_start)
      setName(plan.name)
      setTargetQuantity(String(plan.target_quantity))
      setQuantityUnit(plan.quantity_unit)
      setTargetOutputValue(plan.target_output_value == null ? '' : String(plan.target_output_value))
      setUnitPrice(plan.unit_price == null ? '' : String(plan.unit_price))
      setOwnerName(plan.owner_name || '')
      setDescription(plan.description || '')
    } else {
      setWorkpointId('')
      setWeekStart(defaultWeekStart)
      setName('')
      setTargetQuantity('')
      setQuantityUnit('m³')
      setTargetOutputValue('')
      setUnitPrice('')
      setOwnerName('')
      setDescription('')
    }
  }, [defaultWeekStart, open, plan])

  const submit = async () => {
    if (!projectId || !workpointId || !name.trim() || !quantityUnit.trim() || Number(targetQuantity) <= 0) {
      setFormError('请填写分项、任务名称、目标工程量和单位。')
      return
    }
    setSaving(true)
    setFormError('')
    const data = {
      week_start: weekStart,
      name: name.trim(),
      description: description.trim() || null,
      target_quantity: Number(targetQuantity),
      quantity_unit: quantityUnit.trim(),
      unit_price: unitPrice === '' ? null : Number(unitPrice),
      target_output_value: targetOutputValue === '' ? null : Number(targetOutputValue),
      owner_name: ownerName.trim() || null,
    }
    try {
      if (plan) {
        await productionCockpitApi.updatePlan(plan.id, data)
      } else {
        await productionCockpitApi.createPlan({ ...data, project_id: projectId, workpoint_id: workpointId })
      }
      await onSaved()
    } catch (err) {
      setFormError(err instanceof Error ? err.message : '保存失败，请稍后重试。')
    } finally {
      setSaving(false)
    }
  }

  return <Dialog open={open} onClose={saving ? undefined : onClose} maxWidth="sm" fullWidth>
    <DialogTitle sx={{ color: '#1F2933', fontWeight: 700 }}>{plan ? '编辑计划任务' : '新增计划任务'}</DialogTitle>
    <DialogContent dividers>
      {formError && <Alert severity="error" sx={{ mb: 2 }}>{formError}</Alert>}
      {!workpoints.length && <Alert severity="warning" sx={{ mb: 2 }}>未取得可选择的分项，请先确认项目已导入 WBS/BOQ。</Alert>}
      <Grid container spacing={2} sx={{ mt: 0 }}>
        <Grid item xs={12} sm={7}><FormControl fullWidth size="small" disabled={!!plan || !workpoints.length}><InputLabel>分项</InputLabel><Select label="分项" value={workpointId} onChange={(e) => { const id = e.target.value; setWorkpointId(id); if (!name) setName(workpoints.find((item) => item.id === id)?.name || '') }}><MenuItem value="">请选择</MenuItem>{workpoints.map((item) => <MenuItem key={item.id} value={item.id}>{item.code ? `${item.code} · ` : ''}{item.name}</MenuItem>)}</Select></FormControl></Grid>
        <Grid item xs={12} sm={5}><TextField label="计划周起始日" type="date" size="small" fullWidth required value={weekStart} onChange={(e) => setWeekStart(e.target.value)} InputLabelProps={{ shrink: true }} /></Grid>
        <Grid item xs={12}><TextField label="任务/工序名称" size="small" fullWidth required value={name} onChange={(e) => setName(e.target.value)} /></Grid>
        <Grid item xs={12} sm={5}><TextField label="目标工程量" type="number" size="small" fullWidth required value={targetQuantity} onChange={(e) => setTargetQuantity(e.target.value)} inputProps={{ min: 0, step: 'any' }} /></Grid>
        <Grid item xs={12} sm={3}><FormControl fullWidth size="small"><InputLabel>单位</InputLabel><Select label="单位" value={quantityUnit} onChange={(e) => setQuantityUnit(e.target.value)}>{QUANTITY_UNITS.map((unit) => <MenuItem key={unit} value={unit}>{unit}</MenuItem>)}</Select></FormControl></Grid>
        <Grid item xs={12} sm={4}><TextField label="责任人/班组" size="small" fullWidth value={ownerName} onChange={(e) => setOwnerName(e.target.value)} /></Grid>
        <Grid item xs={12} sm={6}><TextField label="计划单价（元）" type="number" size="small" fullWidth value={unitPrice} onChange={(e) => setUnitPrice(e.target.value)} inputProps={{ min: 0, step: 'any' }} /></Grid>
        <Grid item xs={12} sm={6}><TextField label="目标产值（元，可覆盖单价计算）" type="number" size="small" fullWidth value={targetOutputValue} onChange={(e) => setTargetOutputValue(e.target.value)} inputProps={{ min: 0, step: 'any' }} /></Grid>
        <Grid item xs={12}><TextField label="计划说明" size="small" fullWidth multiline minRows={2} value={description} onChange={(e) => setDescription(e.target.value)} /></Grid>
      </Grid>
    </DialogContent>
    <DialogActions><Button onClick={onClose} disabled={saving}>取消</Button><Button variant="contained" onClick={submit} disabled={saving || !workpoints.length}>{saving ? '保存中…' : '保存计划'}</Button></DialogActions>
  </Dialog>
}

export default ProductionCockpitPage
