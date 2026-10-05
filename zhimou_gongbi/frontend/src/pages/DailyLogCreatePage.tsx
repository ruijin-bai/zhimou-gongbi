/** 确认施工日期与分项后，明确创建或打开同日已有日报。 */
import React, { useCallback, useEffect, useState, useRef } from 'react'
import {
  Alert, Box, Button, Chip, CircularProgress, Paper, Stack,
  MenuItem, TextField, Typography,
} from '@mui/material'
import ArrowForwardIcon from '@mui/icons-material/ArrowForward'
import { useNavigate, useSearchParams } from 'react-router-dom'
import PageHeader from '../components/common/PageHeader'
import WorkpointPicker from '../components/common/WorkpointPicker'
import { today } from '../utils/dateUtils'
import { useProject } from '../store/ProjectContext'
import { useUIContext } from '../store/UIContext'
import { workpointsApi } from '../api/workpoints'
import { dailyLogsApi, type ReportCandidate } from '../api/dailyLogs'
import { factLedgerApi, type ConstructionTask } from '../api/factLedger'
import { useAuth } from '../hooks/useAuth'
import type { Workpoint } from '../types'
import { useToastError } from '../hooks/useToastError'
import ReturnToContext from '../components/common/ReturnToContext'
import { withReturnContext } from '../utils/returnContext'
import CaptureComposer from '../mobile/CaptureComposer'

/** 我的常用分项（本机记忆，最多 8 个）：技术员天天干那 2~3 个分项，不该每次在几百项里翻 */
const RECENT_KEY = 'zhimou:recent-workpoints'
const RECENT_LIMIT = 8

interface RecentWorkpoint { id: string; name: string; at: number }

const readRecent = (): RecentWorkpoint[] => {
  try {
    const raw = JSON.parse(localStorage.getItem(RECENT_KEY) || '[]')
    return Array.isArray(raw) ? raw.filter((item) => item && item.id) : []
  } catch {
    return []
  }
}

const pushRecent = (workpoint: { id: string; name: string }) => {
  const list = readRecent().filter((item) => item.id !== workpoint.id)
  list.unshift({ id: workpoint.id, name: workpoint.name, at: Date.now() })
  try {
    localStorage.setItem(RECENT_KEY, JSON.stringify(list.slice(0, RECENT_LIMIT)))
  } catch { /* 隐私模式下写不了，不影响使用 */ }
}

/** 数字展示：1024.5 → "1,024.5"，去掉无意义的小数尾巴 */
const num = (value?: number | null) => {
  if (value === null || value === undefined) return '—'
  const rounded = Math.round(value * 100) / 100
  return rounded.toLocaleString('zh-CN')
}

const LegacyDailyLogCreatePage: React.FC = () => {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const { currentProject, projects, setCurrentProject } = useProject()
  const { user } = useAuth()
  const { showSnackbar } = useUIContext()
  const toastError = useToastError()
  const incomingProjectId = searchParams.get('project_id')
  const projectMismatch = !!incomingProjectId && incomingProjectId !== currentProject?.id
  const incomingProject = projects.find(project => project.id === incomingProjectId)
  const scope = `${user?.id || ''}:${currentProject?.id || ''}`
  const scopeRef = useRef(scope)
  scopeRef.current = scope
  const creationBusy = useRef(false)
  const creationRequest = useRef(0)
  useEffect(() => {
    creationRequest.current += 1; creationBusy.current = false; setSavingId('')
    return () => { creationRequest.current += 1; creationBusy.current = false }
  }, [scope])

  const [workpoints, setWorkpoints] = useState<Workpoint[]>([])
  // 深链可带 ?date=YYYY-MM-DD（首页「开工」会带上当天）；缺省用本地今天。
  // 注意必须用 dateUtils.today()（本地时区），不能用 toISOString()——现场 GMT+1 会差一天。
  const [date, setDate] = useState(() => searchParams.get('date') || today())
  const [savingId, setSavingId] = useState('')          // 正在创建的分项 id（防重复点击）
  const [recent, setRecent] = useState<RecentWorkpoint[]>([])

  const [candidates, setCandidates] = useState<ReportCandidate[]>([])
  const [planWeekNote, setPlanWeekNote] = useState('')
  const candidateRequest = useRef(0)
  const [candidateDate, setCandidateDate] = useState('')
  const [candLoading, setCandLoading] = useState(true)
  const [candError, setCandError] = useState('')
  const [workpointId, setWorkpointId] = useState('')    // 计划外分项（检索入口）
  const [tasks, setTasks] = useState<ConstructionTask[]>([])
  const [workTaskId, setWorkTaskId] = useState(() => searchParams.get('work_task_id') || '')
  const [tasksLoading, setTasksLoading] = useState(true)
  const [tasksError, setTasksError] = useState('')
  const taskRequest = useRef(0)

  const parentIds = new Set(workpoints.map((item) => item.parent_id).filter(Boolean))
  const reportableWorkpoints = workpoints.filter((item) => !parentIds.has(item.id))

  useEffect(() => { setRecent(readRecent()) }, [])

  useEffect(() => {
    let active = true
    setWorkpoints([])
    if (!currentProject?.id) return
    workpointsApi.list(undefined, currentProject.id)
      .then((res) => { if (active && scopeRef.current === scope) setWorkpoints(res.data || []) })
      .catch(() => { if (active && scopeRef.current === scope) setWorkpoints([]) })
    return () => { active = false }
  }, [currentProject?.id, scope])

  useEffect(() => {
    const token = ++taskRequest.current
    setTasks([]); setTasksError('')
    if (!currentProject?.id || projectMismatch) { setTasksLoading(false); return }
    setTasksLoading(true)
    factLedgerApi.listTasks({ project_id: currentProject.id, include_closed: false })
      .then(res => { if (token === taskRequest.current && scopeRef.current === scope) setTasks((res.data.items || []).filter(task => task.project_id === currentProject.id)) })
      .catch(() => { if (token === taskRequest.current && scopeRef.current === scope) setTasksError('施工任务未能加载，请稍后重新打开；当前不会自动替换绑定。') })
      .finally(() => { if (token === taskRequest.current && scopeRef.current === scope) setTasksLoading(false) })
    return () => { taskRequest.current += 1 }
  }, [currentProject?.id, scope, projectMismatch])

  const loadCandidates = useCallback(async () => {
    if (!currentProject?.id) return
    const token = ++candidateRequest.current
    setCandidates([])
    setCandLoading(true)
    setCandError('')
    try {
      const res = await dailyLogsApi.reportCandidates({ date, project_id: currentProject.id })
      if (token !== candidateRequest.current || scopeRef.current !== scope) return
      setCandidateDate(date)
      setCandidates(res.data?.candidates || [])
      setPlanWeekNote(res.data?.plan_week_note || '')
    } catch (err) {
      if (token !== candidateRequest.current || scopeRef.current !== scope) return
      // 候选只是"省事入口"，失败不应阻断填报 —— 降级为纯检索模式
      setCandidates([])
      setCandError('未能加载「今天要填的分项」，可直接在下方检索填报。')
      void err
    } finally {
      if (token === candidateRequest.current && scopeRef.current === scope) setCandLoading(false)
    }
  }, [currentProject?.id, date, scope])

  useEffect(() => { loadCandidates() }, [loadCandidates])

  const create = async (targetWorkpointId: string, targetName?: string, suggested?: ReportCandidate) => {
    if (!targetWorkpointId || !date || candLoading || projectMismatch || creationBusy.current || !currentProject?.id) return
    if (workTaskId && (tasksLoading || tasksError || !tasks.some(task => task.id === workTaskId && task.workpoint_id === targetWorkpointId && task.status === 'open'))) {
      showSnackbar('所选施工任务已失效或不属于本分项，请明确重新选择', 'warning'); return
    }
    const operationScope = scope
    const operationToken = ++creationRequest.current
    const operationUrl = window.location.href
    const isCurrentCreation = () => scopeRef.current === operationScope && creationRequest.current === operationToken && window.location.href === operationUrl
    creationBusy.current = true
    setSavingId(targetWorkpointId)
    try {
      if (targetName) pushRecent({ id: targetWorkpointId, name: targetName })
      const candidate = candidateDate === date ? candidates.find(c => c.workpoint_id === targetWorkpointId && c.existing_log_id) : undefined
      // 候选按位置汇总，不能将同位置另一工序的日报当作本任务记录。
      const detail = candidate?.existing_log_id ? (await dailyLogsApi.getDetail(candidate.existing_log_id)).data : null
      if (!isCurrentCreation()) return
      const existing = detail && detail.project_id === currentProject.id && detail.workpoint_id === targetWorkpointId && detail.date === date && (detail.work_task_id || '') === workTaskId ? detail : null
      const res = existing ? { data: { id: existing.id } } : await dailyLogsApi.create({ date, workpoint_id: targetWorkpointId, work_task_id: workTaskId || null })
      if (!isCurrentCreation()) return
      const imageIds = (searchParams.get('images') || '').split(',').filter(Boolean)
      if (imageIds.length && (!existing || ['draft', 'returned'].includes(existing.status || ''))) {
        try { await dailyLogsApi.bindImages(res.data.id, imageIds) }
        catch { if (isCurrentCreation()) showSnackbar('日报已创建，但本批影像绑定失败；请在日报影像栏重新选择，已上传照片仍保留', 'warning') }
      }
      if (!isCurrentCreation()) return
      // 建议日量通过路由 state 带入编辑页做输入框预填（不落库）：
      // 有建议值就从"对着空格想"变成"在建议上改"；没保存就等于没填。
      navigate(withReturnContext(`/daily-logs/${res.data.id}`, searchParams.get('from') || ''), {
        replace: true,
        state: !workTaskId && suggested?.suggested_daily_quantity != null ? {
          suggestedQuantity: suggested.suggested_daily_quantity,
          suggestedUnit: suggested.quantity_unit || undefined,
        } : undefined,
      })
    } catch (err) {
      if (isCurrentCreation()) toastError(err, '创建日报失败')
    } finally {
      if (creationRequest.current === operationToken) { creationBusy.current = false; setSavingId('') }
    }
  }

  // 深链仅预填；创建与影像绑定由用户确认后执行。
  const deepLinkWorkpoint = searchParams.get('workpoint') || searchParams.get('workpoint_id')
  useEffect(() => { if (deepLinkWorkpoint) setWorkpointId(deepLinkWorkpoint) }, [deepLinkWorkpoint])
  useEffect(() => { setWorkTaskId(searchParams.get('work_task_id') || '') }, [searchParams])

  // 计划外检索统一交给 WorkpointPicker（自带搜索、层级路径与常用置顶）
  const pending = candidates.filter((item) => !item.filled_today)
  const doneToday = candidates.filter((item) => item.filled_today)

  const selectedCandidate = candidateDate === date ? candidates.find(item => item.workpoint_id === workpointId) : undefined
  const selectedWorkpoint = workpoints.find(item => item.id === workpointId)
  const hasExisting = !!selectedCandidate?.existing_log_id
  const selectableTasks = tasks.filter(task => task.workpoint_id === workpointId)
  const selectedTask = selectableTasks.find(task => task.id === workTaskId)
  const invalidTask = !!workTaskId && !tasksLoading && (!!tasksError || !selectedTask || selectedTask.status !== 'open')
  const chooseWorkpoint = (id: string) => { setWorkpointId(id); if (id !== workpointId) setWorkTaskId('') }

  const renderCandidate = (item: ReportCandidate) => (
    <Box key={item.workpoint_id} component="button" type="button" onClick={() => chooseWorkpoint(item.workpoint_id)}
      disabled={!!savingId || projectMismatch}
      sx={{ width: '100%', textAlign: 'left', display: 'block', px: 1.5, py: 1.25, cursor: 'pointer',
        bgcolor: workpointId === item.workpoint_id ? '#EEF5FB' : '#FFFFFF', border: 0,
        borderLeft: '3px solid', borderLeftColor: workpointId === item.workpoint_id ? '#1565A0' : 'transparent',
        borderBottom: '1px solid #EDF1F5', fontFamily: 'inherit', '&:hover': { bgcolor: '#F4F8FC' },
        '&:disabled': { opacity: 0.6, cursor: 'default' } }}>
      <Stack direction="row" justifyContent="space-between" spacing={1} sx={{ mb: 0.5 }}>
        <Typography variant="caption" color="text.secondary">{item.source_label}</Typography>
        <Typography variant="caption" sx={{ color: item.filled_today ? '#2E7D5B' : '#1565A0' }}>
          {workpointId === item.workpoint_id ? '已选择' : item.filled_today ? '已有日报' : '选择'}
        </Typography>
      </Stack>
      <Typography variant="body2" sx={{ fontWeight: 600, lineHeight: 1.5 }}>{item.name}</Typography>
      {item.planned_quantity != null && <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.5 }}>
        周计划 {num(item.planned_quantity)} {item.quantity_unit || ''}
        {item.week_done_quantity != null ? ` · 已报 ${num(item.week_done_quantity)}` : ''}
      </Typography>}
    </Box>
  )

  return <Box>
    <PageHeader title="新建施工日报" subtitle="选择施工日期和分项，确认后进入填写" breadcrumbs={[{ label: '施工日报', href: '/daily-logs' }, { label: '新建' }]} />
    <ReturnToContext disabled={!!savingId} />
    {projectMismatch && <Alert severity="warning" sx={{ mb: 2 }}>采集记录来自另一项目，当前不可创建或绑定日报。{incomingProject ? <Button onClick={() => setCurrentProject(incomingProject)}>切换到采集项目：{incomingProject.name}</Button> : '当前账号无权访问采集项目，请使用原采集账号。'}</Alert>}
    <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', lg: deepLinkWorkpoint ? '1fr' : 'minmax(0, 1.6fr) minmax(280px, 1fr)' }, gap: 2, alignItems: 'start' }}>
      <Paper variant="outlined" sx={{ p: { xs: 2, sm: 2.5 }, minWidth: 0 }}>
        <Typography variant="subtitle1" sx={{ fontWeight: 700, mb: 2 }}>确定本次记录</Typography>
        <Stack spacing={2.5}>
          <TextField label="日报日期" type="date" value={date} disabled={!!savingId} onChange={(e) => setDate(e.target.value)} InputLabelProps={{ shrink: true }} sx={{ width: { xs: '100%', sm: 220 } }} />
          <WorkpointPicker workpoints={workpoints} value={workpointId} onChange={chooseWorkpoint} label="填报分项" leafOnly disabled={!!savingId || projectMismatch} recentIds={recent.map(item => item.id)}
            placeholder="搜索清单编码或分项名称" helperText={`仅填报末级分项，共 ${reportableWorkpoints.length} 项`} />
          <TextField select label="本次施工任务" SelectProps={{ inputProps: { 'aria-label': '本次施工任务' } }} value={workTaskId} disabled={!workpointId || !!savingId || projectMismatch || tasksLoading || !!tasksError} onChange={e => setWorkTaskId(e.target.value)}>
            <MenuItem value="">未关联施工任务</MenuItem>
            {workTaskId && !selectedTask && <MenuItem value={workTaskId} disabled>入口任务未找到，请核对项目与分项</MenuItem>}
            {selectableTasks.map(task => <MenuItem key={task.id} value={task.id}>{task.process_name || task.process_code} · {task.process_code}</MenuItem>)}
          </TextField>
          {tasksLoading && <Typography variant="caption" color="text.secondary">正在加载施工任务…</Typography>}
          {tasksError && <Alert severity="warning">{tasksError}</Alert>}
          {invalidTask && <Alert severity="warning">入口施工任务已失效或不属于当前分项，不能自动改挂到其它任务。</Alert>}
          {!workTaskId && <Typography variant="body2" color="text.secondary">尚未关联施工任务。仅状态记录可保留；填写工程量时须明确选择任务，未关联记录不进入任务统计。</Typography>}
          {selectedTask && <Box>
            <Typography variant="body2">P6：{selectedTask.plans?.map(plan => `${plan.task_code} · ${plan.task_name}`).join('；') || '未关联计划作业'}</Typography>
            <Typography variant="body2" color="text.secondary">单位 {selectedTask.unit || '未配置'} · 目标 {selectedTask.target_quantity == null ? '未知' : `${selectedTask.target_quantity} ${selectedTask.unit || ''}`}</Typography>
          </Box>}
          {deepLinkWorkpoint && <Alert severity="info">已带入分项与施工日期；请核对后进入填写。{searchParams.get('images') && '本批影像将在创建或打开可编辑日报时绑定。'}</Alert>}
          {!workTaskId && selectedCandidate?.suggested_daily_quantity != null && !hasExisting && <Box sx={{ px: 1.5, py: 1, bgcolor: '#F5F8FB', borderLeft: '2px solid #1565A0' }}>
            <Typography variant="body2">建议今日 {num(selectedCandidate.suggested_daily_quantity)} {selectedCandidate.quantity_unit || ''}</Typography>
            <Typography variant="caption" color="text.secondary">根据本周剩余计划估算，进入日报后核对，保存前不会计入记录。</Typography>
          </Box>}
          {hasExisting && <Alert severity="info">这个分项在所选日期已有日报，将先核对任务归属；同一任务打开原记录，不同工序另建记录。</Alert>}
          <Box sx={{ borderTop: '1px solid #E2E8F0', pt: 2 }}>
            <Button variant="contained" endIcon={<ArrowForwardIcon />} disabled={!date || !workpointId || !!savingId || candLoading || projectMismatch || invalidTask || (!!workTaskId && tasksLoading)} onClick={() => create(workpointId, selectedWorkpoint?.name || selectedCandidate?.name || undefined, selectedCandidate)}>
              {savingId ? '正在打开…' : hasExisting ? '核对并填写' : '创建并填写'}
            </Button>
            <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>下一步填写施工情况、完成数量和现场影像，再提交复核。</Typography>
          </Box>
        </Stack>
        {deepLinkWorkpoint && <Button size="small" disabled={!!savingId} sx={{ mt: 1.5 }} onClick={() => { showSnackbar('已上传影像保留在证据库；改选分项后请重新核对并绑定影像', 'info'); navigate(withReturnContext(`/daily-logs/new?date=${date}`, searchParams.get('from') || '')) }}>选择其他分项</Button>}
      </Paper>
      {!deepLinkWorkpoint && <Paper variant="outlined" sx={{ minWidth: 0, overflow: 'hidden' }}>
        <Box sx={{ px: 2, py: 1.5, borderBottom: '1px solid #E2E8F0' }}>
          <Stack direction="row" alignItems="center" justifyContent="space-between" spacing={1}>
            <Typography variant="subtitle2" sx={{ fontWeight: 700 }}>常用与计划分项</Typography>
            {candLoading ? <CircularProgress size={16} /> : <Chip size="small" variant="outlined" label={`待填 ${pending.length} · 已有 ${doneToday.length}`} />}
          </Stack>
          <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.5 }}>选中一项，再在左侧确认。未列出的分项可直接搜索。</Typography>
        </Box>
        {planWeekNote && <Typography variant="caption" color="text.secondary" sx={{ display: 'block', p: 1.5 }}>{planWeekNote}</Typography>}
        {candError && <Alert severity="warning" sx={{ m: 1.5 }}>{candError}</Alert>}
        {!candLoading && candidates.length === 0 && !candError && <Typography variant="body2" color="text.secondary" sx={{ p: 2 }}>暂无常用分项，请在左侧搜索并选择。</Typography>}
        <Box sx={{ maxHeight: 560, overflow: 'auto' }}>{[...pending, ...doneToday].map(renderCandidate)}</Box>
      </Paper>}
    </Box>
  </Box>
}

const DailyLogCreatePage: React.FC = () => {
  const [params] = useSearchParams()
  const { currentProject } = useProject()
  const { user, token } = useAuth()
  const [online, setOnline] = useState(navigator.onLine)
  useEffect(() => {
    const update = () => setOnline(navigator.onLine)
    window.addEventListener('online', update); window.addEventListener('offline', update)
    return () => { window.removeEventListener('online', update); window.removeEventListener('offline', update) }
  }, [])
  if (params.get('legacy') === '1' || params.has('workpoint_id')) return <LegacyDailyLogCreatePage />
  if (!currentProject || !user || !token) return <Alert severity="info">请先选择已授权项目。</Alert>
  if (params.get('project_id') && params.get('project_id') !== currentProject.id) return <Alert severity="info">入口项目与当前项目不同，请先切换到对应项目。</Alert>
  return <Box><CaptureComposer key={`${user.id}:${currentProject.id}:${token}`} token={token} user={user} project={currentProject} online={online} />
    <Button href="/daily-logs/new?legacy=1">打开已有分项日报</Button></Box>
}
export default DailyLogCreatePage
