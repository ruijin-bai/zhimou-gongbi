/**
 * PlanFulfillmentPanel — 数据资产中的计划兑现页签。
 * 只承载周计划、兑现偏差与现场证据，实际台账与产值分析仍由数据资产的其他页签负责。
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Alert, Box, Button, Card, CardContent, Chip, CircularProgress, Divider, Grid,
  Dialog, DialogActions, DialogContent, DialogTitle, FormControl, InputLabel,
  LinearProgress, MenuItem, Select, Table, TableBody, TableCell, TableContainer,
  TableHead, TableRow, TextField, Typography,
} from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'
import EditOutlinedIcon from '@mui/icons-material/EditOutlined'
import RefreshIcon from '@mui/icons-material/Refresh'
import FactCheckOutlinedIcon from '@mui/icons-material/FactCheckOutlined'
import PhotoLibraryOutlinedIcon from '@mui/icons-material/PhotoLibraryOutlined'
import ReceiptLongOutlinedIcon from '@mui/icons-material/ReceiptLongOutlined'
import TrendingDownOutlinedIcon from '@mui/icons-material/TrendingDownOutlined'
import { useNavigate } from 'react-router-dom'
import { productionCockpitApi } from '../api/productionCockpit'
import { workpointsApi } from '../api/workpoints'
import { useProject } from '../store/ProjectContext'
import { useAuth } from '../hooks/useAuth'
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

const mondayOf = (date: Date) => {
  const result = new Date(date)
  const day = result.getDay() || 7
  result.setDate(result.getDate() - day + 1)
  return result.toISOString().slice(0, 10)
}

const ProductionCockpitPage: React.FC = () => {
  const navigate = useNavigate()
  const { currentProject, projectKey } = useProject()
  const { isAdmin, isManager, isTechnician } = useAuth()
  const canManagePlans = isAdmin || isManager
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
              <MenuItem value="workpoint">分部分项</MenuItem>
            </Select>
          </FormControl>
          {reportScope === 'workpoint' && <FormControl size="small" sx={{ minWidth: 190 }}>
            <InputLabel>分部分项</InputLabel>
            <Select label="分部分项" value={reportWorkpointId} onChange={(e) => setReportWorkpointId(e.target.value)}>
              {workpoints.map((wp) => <MenuItem key={wp.id} value={wp.id}>{wp.code ? `${wp.code} · ${wp.name}` : wp.name}</MenuItem>)}
            </Select>
          </FormControl>}
          {reportScope === 'workpoint' && <Button variant="outlined" size="small" disabled={!reportWorkpointId} onClick={() => navigate(`/data-assets?workpoint_id=${reportWorkpointId}`)}>查看台账</Button>}
        </>}
        {canManagePlans && <Button variant="contained" size="small" startIcon={<AddIcon />} onClick={() => openPlanDialog()}>维护计划</Button>}
        <Button variant="outlined" size="small" startIcon={<RefreshIcon />} onClick={() => { load(); loadPlans() }} disabled={loading}>刷新数据</Button>
      </Box>

  return <Box>
    <Box sx={{ mb: 2, display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 2, flexWrap: 'wrap' }}>
      <Box>
        <Typography variant="h6" sx={{ color: '#1F2933', fontWeight: 700 }}>计划兑现</Typography>
        <Typography variant="body2" sx={{ color: '#5A6675', mt: 0.5 }}>{currentProject ? `${currentProject.name} — 周计划、实际工程量、产值与影像证据` : '周计划、实际工程量、产值与影像证据'}</Typography>
      </Box>
      {toolbar}
    </Box>

    <Alert severity="info" icon={<FactCheckOutlinedIcon fontSize="inherit" />} sx={{ mb: 2, py: 0.25 }}>
      统计口径：计划任务与日报结构化工程量按分部分项关联；产值和偏差可下钻至日报、影像及 AI 识别记录。
    </Alert>

    {loading ? <Box sx={{ py: 10, display: 'flex', justifyContent: 'center' }}><CircularProgress /></Box> : error ? (
      <Card><CardContent sx={{ py: 6, textAlign: 'center' }}>
        <Typography sx={{ color: '#1F2933', fontWeight: 600 }}>计划兑现数据暂不可用</Typography>
        <Typography variant="body2" sx={{ color: '#5A6675', mt: 1 }}>请检查计划与日报汇总服务后重试；系统不会以零值替代未取得的数据。</Typography>
        <Button variant="outlined" size="small" sx={{ mt: 2 }} onClick={load}>重新加载</Button>
      </CardContent></Card>
    ) : data ? <CockpitContent data={data} periodLabel={periodLabel} navigate={navigate} plans={plans} plansLoading={plansLoading} plansError={plansError} canManagePlans={canManagePlans} workpoints={workpoints} inspectionWorkpointId={inspectionWorkpointId} onInspectionWorkpointChange={setInspectionWorkpointId} showInspection={!(isTechnician && reportScope === 'workpoint')} onNewPlan={() => openPlanDialog()} onEditPlan={openPlanDialog} onDeletePlan={setDeletingPlan} onRetryPlans={loadPlans} /> : null}
    <PlanDialog
      open={planDialogOpen}
      projectId={currentProject?.id || ''}
      plan={editingPlan}
      workpoints={workpoints}
      defaultWeekStart={data?.period_start || mondayOf(new Date())}
      onClose={() => setPlanDialogOpen(false)}
      onSaved={async () => { setPlanDialogOpen(false); await Promise.all([load(), loadPlans()]) }}
    />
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

const CockpitContent: React.FC<{ data: ProductionCockpitSummary; periodLabel: string; navigate: ReturnType<typeof useNavigate>; plans: WeeklyPlanTask[]; plansLoading: boolean; plansError: boolean; canManagePlans: boolean; workpoints: Workpoint[]; inspectionWorkpointId: string; onInspectionWorkpointChange: (id: string) => void; showInspection: boolean; onNewPlan: () => void; onEditPlan: (plan: WeeklyPlanTask) => void; onDeletePlan: (plan: WeeklyPlanTask) => void; onRetryPlans: () => void }> = ({ data, periodLabel, navigate, plans, plansLoading, plansError, canManagePlans, workpoints, inspectionWorkpointId, onInspectionWorkpointChange, showInspection, onNewPlan, onEditPlan, onDeletePlan, onRetryPlans }) => {
  const quantityUnit = data.unit_label || '工程量单位'
  const hasPlan = data.planned_quantity !== null || data.planned_value !== null || data.total_task_count > 0

  return <>
    {!hasPlan && <Alert severity="warning" sx={{ mb: 2 }}>当前周期尚未录入计划任务。{canManagePlans ? '请使用右上角“维护计划”补录后，再使用日报工程量自动计算兑现与偏差。' : '请联系项目经理补录计划。'}</Alert>}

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

    <Grid container spacing={2} sx={{ mb: 2 }}>
      <Grid item xs={12} md={4}><SummaryStrip label="计划任务" value={`${data.total_task_count} 项`} hint={`${data.on_track_task_count} 项正常`} icon={<FactCheckOutlinedIcon />} color="#1565A0" /></Grid>
      <Grid item xs={12} md={4}><SummaryStrip label="待处理偏差" value={`${data.behind_task_count} 项`} hint="按偏差清单跟进责任人" icon={<TrendingDownOutlinedIcon />} color={data.behind_task_count > 0 ? '#C0392B' : '#2E7D5B'} /></Grid>
      <Grid item xs={12} md={4}><SummaryStrip label="现场证据覆盖" value={percentOrDash(data.evidence_coverage_rate)} hint="日报和影像均可回溯" icon={<PhotoLibraryOutlinedIcon />} color="#B85E22" /></Grid>
    </Grid>

    {showInspection && <Card sx={{ mb: 2 }}><CardContent sx={{ display: 'flex', gap: 1.25, alignItems: 'center', flexWrap: 'wrap', py: '14px !important' }}>
      <Box sx={{ mr: 1 }}><Typography variant="subtitle2" sx={{ color: '#1F2933' }}>分部分项逐项查看</Typography><Typography variant="caption" sx={{ color: '#5A6675' }}>不改变项目汇总口径，可单独回看该项的已审核日报、工程量和产值。</Typography></Box>
      <FormControl size="small" sx={{ minWidth: 230, flex: '1 1 230px' }}>
        <InputLabel>选择分部分项</InputLabel>
        <Select label="选择分部分项" value={inspectionWorkpointId} onChange={(e) => onInspectionWorkpointChange(e.target.value)}>
          {workpoints.map((wp) => <MenuItem key={wp.id} value={wp.id}>{wp.code ? `${wp.code} · ${wp.name}` : wp.name}</MenuItem>)}
        </Select>
      </FormControl>
      <Button variant="outlined" size="small" disabled={!inspectionWorkpointId} onClick={() => navigate(`/data-assets?workpoint_id=${inspectionWorkpointId}`)}>查看台账</Button>
    </CardContent></Card>}

    {canManagePlans && <PlanMaintenance plans={plans} loading={plansLoading} error={plansError} onNew={onNewPlan} onEdit={onEditPlan} onDelete={onDeletePlan} onRetry={onRetryPlans} />}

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
            <HeadCell>WBS / 分部分项</HeadCell><HeadCell align="right">计划</HeadCell><HeadCell align="right">实际</HeadCell><HeadCell align="right">完成率</HeadCell><HeadCell>偏差状态</HeadCell><HeadCell>责任人</HeadCell><HeadCell align="center">日报</HeadCell><HeadCell align="center">影像</HeadCell><HeadCell align="right">下钻</HeadCell>
          </TableRow></TableHead>
          <TableBody>
            {data.variance_tasks.length ? data.variance_tasks.map((task) => <VarianceRow key={task.id} task={task} navigate={navigate} />) : <TableRow><TableCell colSpan={9} align="center" sx={{ py: 5, color: '#5A6675' }}>暂无待跟进偏差任务</TableCell></TableRow>}
          </TableBody>
        </Table>
      </TableContainer>
    </Card>
  </>
}

const SectionTitle: React.FC<{ title: string; caption: string }> = ({ title, caption }) => <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 1, mb: 1.25 }}><Typography variant="h6" sx={{ color: '#1F2933' }}>{title}</Typography><Typography variant="caption" sx={{ color: '#5A6675' }}>{caption}</Typography></Box>
const Metric: React.FC<{ label: string; value: string; color?: string }> = ({ label, value, color = '#1F2933' }) => <Grid item xs={4}><Typography variant="caption" sx={{ color: '#5A6675', display: 'block' }}>{label}</Typography><Typography variant="h5" sx={{ color, fontWeight: 700, mt: 0.25, whiteSpace: 'nowrap' }}>{value}</Typography></Grid>
const MiniMetric: React.FC<{ label: string; value: string; tone?: string }> = ({ label, value, tone = '#1F2933' }) => <Box><Typography variant="caption" sx={{ color: '#5A6675', display: 'block' }}>{label}</Typography><Typography variant="body2" sx={{ color: tone, fontWeight: 700, mt: 0.25 }}>{value}</Typography></Box>
const SummaryStrip: React.FC<{ label: string; value: string; hint: string; icon: React.ReactNode; color: string }> = ({ label, value, hint, icon, color }) => <Card><CardContent sx={{ display: 'flex', gap: 1.25, alignItems: 'center', py: '14px !important' }}><Box sx={{ color, display: 'flex' }}>{icon}</Box><Box><Typography variant="caption" sx={{ color: '#5A6675' }}>{label}</Typography><Typography variant="h6" sx={{ fontWeight: 700, color }}>{value}</Typography><Typography variant="caption" sx={{ color: '#5A6675' }}>{hint}</Typography></Box></CardContent></Card>
const HeadCell: React.FC<{ children: React.ReactNode; align?: 'left' | 'right' | 'center' }> = ({ children, align = 'left' }) => <TableCell align={align} sx={{ fontWeight: 700, color: '#44515F', whiteSpace: 'nowrap' }}>{children}</TableCell>

const VarianceRow: React.FC<{ task: ProductionTaskVariance; navigate: ReturnType<typeof useNavigate> }> = ({ task, navigate }) => {
  const meta = statusMeta[task.status]
  const goLog = () => task.evidence.daily_log_id && navigate(`/daily-logs/${task.evidence.daily_log_id}`)
  const goImage = () => task.evidence.latest_image_id && navigate(`/images?image_id=${task.evidence.latest_image_id}`)
  return <TableRow hover>
    <TableCell><Typography variant="body2" sx={{ fontWeight: 600, color: '#1F2933' }}>{task.workpoint_name}</Typography><Typography variant="caption" sx={{ color: '#5A6675' }}>{task.wbs_code || '未配置 WBS 编码'}</Typography></TableCell>
    <TableCell align="right">{valueOrDash(task.planned_quantity, 2)}<Unit unit={task.quantity_unit} /></TableCell>
    <TableCell align="right" sx={{ fontWeight: 600, color: '#1565A0' }}>{valueOrDash(task.actual_quantity, 2)}<Unit unit={task.quantity_unit} /></TableCell>
    <TableCell align="right"><Typography variant="body2" sx={{ fontWeight: 700, color: task.variance_rate !== null && task.variance_rate < 0 ? '#C0392B' : '#2E7D5B' }}>{percentOrDash(task.completion_rate)}</Typography><Typography variant="caption" sx={{ color: '#5A6675' }}>{task.variance_rate === null ? '' : `偏差 ${task.variance_rate > 0 ? '+' : ''}${task.variance_rate.toFixed(1)}%`}</Typography></TableCell>
    <TableCell><Chip size="small" label={meta.label} sx={{ bgcolor: `${meta.color}18`, color: meta.color, fontWeight: 700 }} /></TableCell>
    <TableCell>{task.owner_name || '未指定'}</TableCell>
    <TableCell align="center"><Button size="small" disabled={!task.evidence.daily_log_id} onClick={goLog} startIcon={<ReceiptLongOutlinedIcon />}>{task.evidence.daily_log_id ? task.evidence.daily_log_date || '查看' : '—'}</Button></TableCell>
    <TableCell align="center"><Button size="small" disabled={!task.evidence.latest_image_id} onClick={goImage} startIcon={<PhotoLibraryOutlinedIcon />}>{task.evidence.image_count || '—'}</Button></TableCell>
    <TableCell align="right"><Button size="small" onClick={() => navigate(`/data-assets?tab=progress-value&workpoint_id=${task.workpoint_id}`)}>产值</Button></TableCell>
  </TableRow>
}
const Unit: React.FC<{ unit: string | null }> = ({ unit }) => unit ? <Typography component="span" variant="caption" sx={{ color: '#5A6675', ml: 0.5 }}>{unit}</Typography> : null

const PlanMaintenance: React.FC<{ plans: WeeklyPlanTask[]; loading: boolean; error: boolean; onNew: () => void; onEdit: (plan: WeeklyPlanTask) => void; onDelete: (plan: WeeklyPlanTask) => void; onRetry: () => void }> = ({ plans, loading, error, onNew, onEdit, onDelete, onRetry }) => <Card sx={{ mb: 2 }}>
  <CardContent sx={{ pb: 0 }}>
    <Box sx={{ display: 'flex', justifyContent: 'space-between', gap: 2, alignItems: 'baseline', mb: 1.25 }}>
      <Box><Typography variant="h6" sx={{ color: '#1F2933' }}>本周期计划维护</Typography><Typography variant="caption" sx={{ color: '#5A6675' }}>按分部分项维护周目标；日报实际量自动归集，避免另建一套填报台账。</Typography></Box>
      <Button size="small" startIcon={<AddIcon />} onClick={onNew}>新增计划</Button>
    </Box>
  </CardContent>
  {loading ? <Box sx={{ py: 3, textAlign: 'center' }}><CircularProgress size={22} /></Box> : error ? <Box sx={{ px: 2, pb: 2 }}><Alert severity="warning" action={<Button size="small" onClick={onRetry}>重试</Button>}>计划清单暂不可用</Alert></Box> : <TableContainer>
    <Table size="small" sx={{ minWidth: 860 }}><TableHead><TableRow sx={{ bgcolor: '#F4F6F9' }}>
      <HeadCell>任务</HeadCell><HeadCell>分部分项</HeadCell><HeadCell>计划周</HeadCell><HeadCell align="right">目标工程量</HeadCell><HeadCell align="right">目标产值</HeadCell><HeadCell>责任人</HeadCell><HeadCell align="right">操作</HeadCell>
    </TableRow></TableHead><TableBody>
      {plans.length ? plans.map((plan) => <TableRow key={plan.id} hover>
        <TableCell sx={{ fontWeight: 600 }}>{plan.name}</TableCell>
        <TableCell><Typography variant="body2">{plan.workpoint_name || '分部分项'}</Typography><Typography variant="caption" sx={{ color: '#5A6675' }}>{plan.workpoint_code || plan.workpoint_id}</Typography></TableCell>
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
      setFormError('请填写分部分项、任务名称、目标工程量和单位。')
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
      {!workpoints.length && <Alert severity="warning" sx={{ mb: 2 }}>未取得可选择的分部分项，请先确认项目已导入 WBS/BOQ。</Alert>}
      <Grid container spacing={2} sx={{ mt: 0 }}>
        <Grid item xs={12} sm={7}><FormControl fullWidth size="small" disabled={!!plan || !workpoints.length}><InputLabel>分部分项</InputLabel><Select label="分部分项" value={workpointId} onChange={(e) => { const id = e.target.value; setWorkpointId(id); if (!name) setName(workpoints.find((item) => item.id === id)?.name || '') }}><MenuItem value="">请选择</MenuItem>{workpoints.map((item) => <MenuItem key={item.id} value={item.id}>{item.code ? `${item.code} · ` : ''}{item.name}</MenuItem>)}</Select></FormControl></Grid>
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
