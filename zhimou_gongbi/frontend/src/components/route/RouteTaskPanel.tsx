import { useEffect, useRef, useState } from 'react'
import { Accordion, AccordionDetails, AccordionSummary, Alert, Autocomplete, Box, Button, Checkbox, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, Paper, Stack, TextField, Typography } from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { useNavigate } from 'react-router-dom'
import { spatialApi, type RouteCatalog, type RouteTaskItem, type RouteTaskOption, type RouteTaskOverview } from '../../api/spatial'
import { useClosureContext, closureError } from '../issue-warning/closureContext'
import { useUIContext } from '../../store/UIContext'
import { routePinColors, routePinLabels } from '../../utils/routeTaskPins'
import { ledgerSourceLabel } from '../../utils/ledgerLabels'
import { warningRiskLink } from '../../utils/warningRiskLink'

type Draft = { scope: string; mode: 'create'; markerId: string; taskId: string; routeLabel: string; note: string; checked: boolean; error: string } |
  { scope: string; mode: 'revoke'; bindingId: string; note: string; error: string }
type Props = {
  catalog: RouteCatalog; selectedMarkerId: string | null; onSelect: (id: string) => void
  overview: RouteTaskOverview | null; loading: boolean; error: string; onRefresh: () => void
  asOf: string; factCutoff: string; onDatesChange: (field: 'as_of' | 'fact_cutoff', value: string) => void
}

/** A confirmed reference point for an existing task, separate from task/P6 allocation. */
export default function RouteTaskPanel({ catalog, selectedMarkerId, onSelect, overview, loading, error, onRefresh, asOf, factCutoff, onDatesChange }: Props) {
  const { key, projectId, user, isCurrent } = useClosureContext()
  const { showSnackbar, requestNavigation } = useUIContext()
  const navigate = useNavigate()
  const canManage = ['project_manager', 'manager', 'admin'].includes(user?.role || '')
  const scope = `${key}:${user?.role || ''}:${catalog.catalog_id}:${catalog.asset_sha256}:${catalog.source.sha256}:${asOf}:${factCutoff}`
  const live = useRef(scope); live.current = scope
  const [selection, setSelection] = useState<{ scope: string; id: string } | null>(null)
  const [draft, setDraft] = useState<Draft | null>(null)
  const [busyScope, setBusyScope] = useState('')
  const [tasksRead, setTasksRead] = useState<{ scope: string; items?: RouteTaskOption[]; error?: string } | null>(null)
  const [tasksRetry, setTasksRetry] = useState(0)
  const currentDraft = draft?.scope === scope && canManage ? draft : null
  const busy = busyScope === scope
  const creating = currentDraft?.mode === 'create'
  const tasks = tasksRead?.scope === scope ? tasksRead.items || [] : []
  const tasksError = tasksRead?.scope === scope ? tasksRead.error : ''
  const tasksLoading = creating && tasksRead?.scope !== scope
  const items = overview?.items || []
  const currentItems = items.filter(item => item.source_current && item.binding.status === 'confirmed')
  const staleItems = items.filter(item => !item.source_current && item.binding.status === 'confirmed')
  const pointItems = currentItems.filter(item => item.binding.marker_id === selectedMarkerId)
  const selected = selection?.scope === scope ? items.find(item => item.binding.id === selection.id) : null
  const revokeItem = currentDraft?.mode === 'revoke' ? items.find(item => item.binding.id === currentDraft.bindingId && item.binding.status === 'confirmed') : null
  const fresh = () => live.current === scope && isCurrent(key)

  useEffect(() => { setDraft(null); setSelection(null); setBusyScope(''); setTasksRead(null) }, [scope])
  useEffect(() => {
    const controller = new AbortController()
    let active = true
    setTasksRead(null)
    if (!creating || !canManage || !projectId || !fresh()) return () => controller.abort()
    spatialApi.getTasks(projectId, controller.signal).then(response => {
      if (!active || controller.signal.aborted || !fresh()) return
      const data = response.data
      if (!data || data.project_id !== projectId || !Array.isArray(data.items) || data.items.some(task => !task || task.status !== 'open' || typeof task.id !== 'string' || typeof task.workpoint_id !== 'string')) throw new Error('施工任务选项与当前项目不一致')
      setTasksRead({ scope, items: data.items })
    }).catch(cause => { if (active && !controller.signal.aborted && fresh()) setTasksRead({ scope, error: cause?.message || '施工任务选项暂不可用' }) })
    return () => { active = false; controller.abort() }
  }, [creating, canManage, projectId, scope, key, isCurrent, tasksRetry])

  const updateDraft = (values: Partial<Draft>) => setDraft(previous => previous?.scope === scope ? { ...previous, ...values } as Draft : previous)
  const choose = (item: RouteTaskItem) => {
    if (!fresh() || loading) return
    setSelection({ scope, id: item.binding.id })
    if (item.source_current && catalog.markers.some(marker => marker.id === item.binding.marker_id)) onSelect(item.binding.marker_id)
  }
  const startCreate = () => {
    if (!canManage || !fresh() || !overview || loading) return
    setDraft({ scope, mode: 'create', markerId: catalog.markers.some(marker => marker.id === selectedMarkerId) ? selectedMarkerId! : '', taskId: '', routeLabel: '', note: '', checked: false, error: '' })
  }
  const submit = async () => {
    if (!currentDraft || !projectId || !fresh() || busy || loading || !overview) return
    const submitted = currentDraft
    const note = submitted.note.trim()
    if (!note || note.length > 500) { updateDraft({ error: '请填写 1–500 字的依据或原因。' }); return }
    if (submitted.mode === 'create' && (!submitted.checked || !submitted.routeLabel.trim() || !catalog.markers.some(marker => marker.id === submitted.markerId) || !tasks.some(task => task.id === submitted.taskId))) {
      updateDraft({ error: '请明确选择点位和施工任务，填写线路名称，并勾选“位置已核对”。' }); return
    }
    if (submitted.mode === 'revoke' && !revokeItem) { updateDraft({ error: '当前定位已更新或撤销，请核对刷新后的明细。' }); return }
    setBusyScope(scope); updateDraft({ error: '' })
    try {
      const response = submitted.mode === 'create' ? await spatialApi.createBinding({ project_id: projectId, work_task_id: submitted.taskId,
        catalog_id: catalog.catalog_id, asset_sha256: catalog.asset_sha256, source_sha256: catalog.source.sha256,
        marker_id: submitted.markerId, route_label: submitted.routeLabel.trim(), confirmation_note: note, location_confirmed: true }) :
        await spatialApi.revokeBinding(submitted.bindingId, { project_id: projectId, expected_version: revokeItem!.binding.version, reason: note })
      if (!fresh()) return
      const binding = response.data
      if (!binding || binding.project_id !== projectId || binding.catalog_id !== catalog.catalog_id ||
        (submitted.mode === 'create' && (binding.work_task_id !== submitted.taskId || binding.marker_id !== submitted.markerId || binding.asset_sha256 !== catalog.asset_sha256 || binding.source_sha256 !== catalog.source.sha256 || binding.status !== 'confirmed')) ||
        (submitted.mode === 'revoke' && (binding.id !== submitted.bindingId || binding.status !== 'revoked'))) throw new Error('定位回执与当前操作不一致，请刷新核对')
      setDraft(null); setSelection(null)
      showSnackbar(submitted.mode === 'create' ? '已确认任务位置参考；此操作不认证施工范围或工程设计。' : '已撤销当前位置参考，原定位与核对记录保留。', 'success')
      onRefresh()
    } catch (cause) {
      if (!fresh()) return
      updateDraft({ error: closureError(cause, '定位办理失败') })
      if ((cause as { code?: number })?.code === 409) { onRefresh(); setTasksRetry(value => value + 1) }
    } finally { if (fresh()) setBusyScope('') }
  }
  const go = (path: string) => { if (fresh() && !loading && overview) requestNavigation(() => navigate(path)) }
  const task = selected?.task_context
  const row = (item: RouteTaskItem, stale = false) => <Button key={item.binding.id} data-testid={`route-task-${item.binding.id}`} variant={selected?.binding.id === item.binding.id ? 'outlined' : 'text'} onClick={() => choose(item)} sx={{ textAlign: 'left', justifyContent: 'flex-start', width: '100%', px: 1, py: .75, overflowWrap: 'anywhere' }}>
    <Box sx={{ minWidth: 0 }}><Typography variant="body2">{item.task_context?.process_name || item.task_context?.process_code || '任务事实暂不可用'}</Typography>
      <Typography variant="caption" color="text.secondary" display="block">{stale ? `${item.binding.marker_snapshot?.name || item.binding.marker_id} · 旧资料定位` : routePinLabels[item.pin_state]}</Typography></Box>
  </Button>

  return <Paper variant="outlined" data-testid="route-task-panel" sx={{ p: 1.5, minWidth: 0, overflowWrap: 'anywhere' }}>
    <Stack direction="row" alignItems="center" gap={1}><Typography variant="subtitle2" sx={{ flex: 1 }}>点位施工任务</Typography><Button size="small" onClick={onRefresh} disabled={loading}>刷新</Button></Stack>
    <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 1 }}>位置参考不认证任务施工范围；点位状态来自已有任务事实。</Typography>
    <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} alignItems="flex-start" sx={{ mb: 1.5 }}>
      <TextField size="small" type="date" label="施工实绩截至" value={asOf} onChange={event => onDatesChange('as_of', event.target.value)} InputLabelProps={{ shrink: true }} sx={{ width: { xs: '100%', sm: 210 } }} />
      <TextField size="small" label="已知事实截至（UTC）" placeholder="YYYY-MM-DD 或 ISO 时间" value={factCutoff} onChange={event => onDatesChange('fact_cutoff', event.target.value)} helperText="留空由本次响应固定事实截点；处置状态为当前。" sx={{ width: { xs: '100%', sm: 380 }, maxWidth: '100%' }} />
    </Stack>
    {loading ? <Stack direction="row" gap={1} alignItems="center" sx={{ py: 2 }}><CircularProgress size={18} /><Typography variant="body2">正在核对点位任务…</Typography></Stack> : error ? <Alert severity="warning">任务事实暂不可用：{error}。请刷新重试；不能当作没有待办。</Alert> : overview && <>
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: 'minmax(0, 1fr)', md: '300px minmax(0, 1fr)' }, gap: 2, alignItems: 'start' }}>
      <Box sx={{ minWidth: 0 }}>
      <Typography variant="caption" color="text.secondary" display="block">当前定位 {currentItems.length} 项 · 旧资料定位 {staleItems.length} 项</Typography>
      <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 1 }}>实绩截至 {overview.as_of} · 事实截至 {overview.fact_cutoff.replace('T', ' ')} UTC</Typography>
      <Stack direction="row" gap={.5} flexWrap="wrap" sx={{ mb: 1 }}>{Object.entries(routePinLabels).map(([state, label]) => <Chip key={state} size="small" variant="outlined" label={label} sx={{ color: routePinColors[state as keyof typeof routePinColors], borderColor: routePinColors[state as keyof typeof routePinColors] }} />)}</Stack>
      <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 1 }}>未查到关联未结预警不表示正常或安全。</Typography>
      {selectedMarkerId ? <>{pointItems.map(item => row(item))}{!pointItems.length && <Typography variant="body2" color="text.secondary" sx={{ py: 1 }}>此点位尚无当前资料的已确认施工任务。</Typography>}</> : <Typography variant="body2" color="text.secondary" sx={{ py: 1 }}>先选择资料点位，再查看或登记施工任务。</Typography>}
      {canManage && <Button size="small" variant="outlined" onClick={startCreate} fullWidth sx={{ mt: 1 }}>登记任务位置</Button>}
      {!!staleItems.length && <Accordion disableGutters elevation={0} sx={{ mt: 1, '&:before': { display: 'none' } }}><AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="body2">旧资料定位（{staleItems.length}）</Typography></AccordionSummary><AccordionDetails sx={{ p: 0 }}>{staleItems.map(item => row(item, true))}</AccordionDetails></Accordion>}
      </Box>
      {selected ? <Box data-testid="route-task-detail" sx={{ minWidth: 0, borderTop: { xs: '1px solid #E2E8F0', md: 0 }, borderLeft: { xs: 0, md: '1px solid #E2E8F0' }, pt: { xs: 1.5, md: 0 }, pl: { xs: 0, md: 2 } }}>
        <Typography variant="subtitle2">{task?.process_name || task?.process_code || '定位核对'}</Typography>
        <Typography variant="body2">参考点位：{selected.binding.marker_snapshot?.name || selected.binding.marker_id}</Typography>
        <Typography variant="body2">线路：{selected.binding.route_label}</Typography>
        <Typography variant="caption" color="text.secondary" display="block">依据：{selected.binding.confirmation_note}</Typography>
        <Typography variant="caption" color="text.secondary" display="block">定位修订 {selected.binding.version} · {selected.binding.confirmed_at} · 确认人 {selected.binding.confirmed_by}</Typography>
        {!selected.source_current && <Alert severity="warning" sx={{ my: 1 }}>{selected.stale_reason || '资料版本已变化'}。原定位可核对，不叠加到当前线路。</Alert>}
        {task ? <>
          <Typography variant="body2" sx={{ mt: 1 }}>目标：{task.target_quantity == null ? '未取得' : `${task.target_quantity} ${task.unit || '单位未确认'}`}</Typography>
          <Typography variant="caption" color="text.secondary">已发布实绩按来源、计量项与单位分行，不合并不同口径。</Typography>
          {task.actuals.length ? task.actuals.map((group, index) => <Typography key={`${group.source_kind}:${group.metric_code}:${group.unit}:${index}`} variant="body2" sx={{ py: .5 }}>{ledgerSourceLabel(group.source_kind)} · {group.metric_code}：{group.net_quantity} {group.unit}（{group.entry_count} 笔）</Typography>) : <Typography variant="body2" color="text.secondary">尚无已发布实绩，未知值不补零。</Typography>}
          <Typography variant="body2">证据：影像 {task.evidence.image_count} 张 · 日报 {task.evidence.daily_log_count} 份</Typography>
          {!task.evidence.has_evidence && <Typography variant="body2" color="warning.main">任务证据链尚不完整。</Typography>}
          {task.data_gaps.length > 0 && <Alert severity="warning" sx={{ my: 1 }}>{task.data_gaps.join('；')}</Alert>}
          {task.workpoint_id && <Stack direction="row" gap={.5} flexWrap="wrap" sx={{ my: 1 }}><Button size="small" onClick={() => go(`/images?workpoint_id=${encodeURIComponent(task.workpoint_id!)}`)}>工点现场证据</Button><Button size="small" onClick={() => go(`/project-control/ledger?workpoint_id=${encodeURIComponent(task.workpoint_id!)}`)}>工点施工台账</Button></Stack>}
          <Typography variant="caption" color="text.secondary">工点入口展示该工点范围；本面板核对当前定位任务。</Typography>
          {!!task.plans?.length ? <Box sx={{ mt: 1 }}><Typography variant="subtitle2">已确认 P6 关联</Typography>{task.plans.map(plan => {
            const link = warningRiskLink({ risk_context: { import_id: plan.import_id, p6_task_id: plan.p6_task_id, as_of: overview.as_of, fact_cutoff: overview.fact_cutoff } })
            return <Box key={plan.mapping_id} sx={{ mt: .75 }}><Typography variant="caption" display="block">{plan.task_code} · {plan.task_name} · {plan.file_name || '固定计划版本'} · 关联修订 {plan.version_number ?? '未取得'}</Typography><Button size="small" disabled={!link} onClick={() => link && go(link)}>研判 {plan.task_code}</Button>{!link && <Typography variant="caption" color="warning.main">固定作业引用不完整，暂不能进入研判。</Typography>}</Box>
          })}</Box> : <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>尚未取得明确 P6 映射，不选择默认批次或作业。</Typography>}
          {!!task.todos.length && <Box sx={{ mt: 1 }}><Typography variant="subtitle2">关联待办 · 当前处置状态</Typography>{task.todos.map((todo, index) => <Box key={todo.id || index} sx={{ mt: .5 }}><Typography variant="body2">{todo.title} · {todo.evidence_sufficient ? '证据充分' : '证据不足/未报'}</Typography>{(todo.issue_id || todo.id) && <Button size="small" onClick={() => go(todo.issue_id ? `/issues?issue_id=${encodeURIComponent(todo.issue_id)}` : `/project-control/warnings?warning_id=${encodeURIComponent(todo.id!)}`)}>继续处置</Button>}</Box>)}</Box>}
          <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>{task.report_hint}</Typography>
        </> : <Alert severity="warning" sx={{ my: 1 }}>当前任务事实不能取得，不补零或推断状态。</Alert>}
        {canManage && <Button size="small" color="warning" sx={{ mt: 1 }} onClick={() => setDraft({ scope, mode: 'revoke', bindingId: selected.binding.id, note: '', error: '' })}>撤销位置参考</Button>}
      </Box> : <Box sx={{ minWidth: 0, p: 2, border: '1px solid #E2E8F0', bgcolor: '#F8FAFC' }}><Typography variant="subtitle2">选择施工任务，核对位置与事实</Typography><Typography variant="body2" color="text.secondary" sx={{ mt: .5 }}>先从上方线路或资料列表选点，再选择左侧已确认任务；这里将显示实绩、证据、P6 关联和责任待办。</Typography></Box>}
      </Box>
      {!!overview.notes.length && <Accordion disableGutters elevation={0} sx={{ mt: 1, '&:before': { display: 'none' } }}><AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="caption">事实口径说明</Typography></AccordionSummary><AccordionDetails>{overview.notes.map((note, index) => <Typography key={index} variant="caption" display="block" color="text.secondary">{note}</Typography>)}</AccordionDetails></Accordion>}
    </>}
    <Dialog open={!!currentDraft} onClose={() => !busy && setDraft(null)} fullWidth maxWidth="sm">
      <DialogTitle>{currentDraft?.mode === 'revoke' ? '撤销位置参考' : '登记任务位置'}</DialogTitle>
      {currentDraft && <DialogContent dividers sx={{ overflowWrap: 'anywhere' }}><Stack spacing={1.5}>
        {currentDraft.mode === 'create' ? <>
          <Alert severity="info">选择当前项目已有施工任务和明确资料点位。此操作确认位置参考，不认证施工范围或工程设计。</Alert>
          <Autocomplete options={catalog.markers} value={catalog.markers.find(marker => marker.id === currentDraft.markerId) || null} isOptionEqualToValue={(a, b) => a.id === b.id} getOptionLabel={marker => `${marker.name} · 点位 ${marker.id}`} onChange={(_, marker) => updateDraft({ markerId: marker?.id || '', checked: false })} disabled={busy} renderInput={params => <TextField {...params} size="small" label="资料点位" required />} />
          {tasksLoading ? <Typography variant="body2">正在读取当前项目施工任务…</Typography> : tasksError ? <Alert severity="warning" action={<Button size="small" color="inherit" onClick={() => setTasksRetry(value => value + 1)}>重试</Button>}>{tasksError}</Alert> : <Autocomplete options={tasks} value={tasks.find(task => task.id === currentDraft.taskId) || null} isOptionEqualToValue={(a, b) => a.id === b.id} getOptionLabel={task => `${task.workpoint_name} · ${task.process_name || task.process_code} · ${task.id}`} onChange={(_, task) => updateDraft({ taskId: task?.id || '', checked: false })} disabled={busy} renderInput={params => <TextField {...params} size="small" label="施工任务" required />} />}
          {!tasksLoading && !tasksError && !tasks.length && <Typography variant="body2" color="text.secondary">当前项目尚无可定位的 open 施工任务，请先在任务中心配置。</Typography>}
          <TextField size="small" label="线路编号或名称" required value={currentDraft.routeLabel} onChange={event => updateDraft({ routeLabel: event.target.value, checked: false })} inputProps={{ maxLength: 200 }} disabled={busy} />
          <TextField size="small" label="位置业务依据" required multiline minRows={2} value={currentDraft.note} onChange={event => updateDraft({ note: event.target.value, checked: false })} inputProps={{ maxLength: 500 }} disabled={busy} helperText="记录人工核对依据；不按名称、桩号或距离自动关联。" />
          <FormControlLabel control={<Checkbox checked={currentDraft.checked} onChange={event => updateDraft({ checked: event.target.checked })} disabled={busy} />} label="位置已核对" />
        </> : <><Alert severity="warning">撤销保留原点位快照和核对记录。换位置须先撤销，再明确确认新位置。</Alert><Typography variant="body2">当前定位修订：{revokeItem?.binding.version ?? '待读取最新定位'}</Typography><TextField size="small" label="撤销原因" required multiline minRows={2} value={currentDraft.note} onChange={event => updateDraft({ note: event.target.value })} inputProps={{ maxLength: 500 }} disabled={busy} /></>}
        {currentDraft.error && <Alert severity="warning">{currentDraft.error}</Alert>}
        {loading && <Typography variant="body2" color="text.secondary">正在刷新当前事实，请核对后提交。</Typography>}
      </Stack></DialogContent>}
      <DialogActions><Button onClick={() => setDraft(null)} disabled={busy}>取消</Button><Button variant="contained" onClick={() => void submit()} disabled={busy || loading || !overview || (creating && (tasksLoading || !!tasksError))}>{busy ? '办理中…' : currentDraft?.mode === 'revoke' ? '确认撤销' : '确认位置参考'}</Button></DialogActions>
    </Dialog>
  </Paper>
}
