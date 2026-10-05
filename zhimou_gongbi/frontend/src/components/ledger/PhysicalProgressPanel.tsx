/** Confirmed physical weights and dated plans; value remains available without them. */
import React, { useEffect, useRef, useState } from 'react'
import { Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, MenuItem, Paper, Stack,
  Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField, Typography } from '@mui/material'
import { progressApi, type ProgressBasis, type ProgressBasisInput, type ProgressMetrics, type ProgressTaskInput } from '../../api/progress'
import { factLedgerApi, type ConstructionTask } from '../../api/factLedger'
import { useProject } from '../../store/ProjectContext'
import { useAuth } from '../../hooks/useAuth'
import { useUIContext } from '../../store/UIContext'
import { useSearchParams } from 'react-router-dom'
import { today } from '../../utils/dateUtils'

const text = (error: unknown) => error instanceof Error ? error.message : '物理进度读取失败'
const pct = (value: string | null) => value == null ? '未知' : `${Number(value).toLocaleString('zh-CN', { maximumFractionDigits: 3 })}%`
const quantity = (value: string | null) => value == null ? '未知' : value
const initial = (day: string): ProgressBasisInput => ({ request_id: '', scope_key: 'project', scope_name: '', scope_kind: 'project',
  effective_from: day, data_date: day, baseline_ref: '', weight_method: 'manual_work_points', source_ref: '', tasks: [] })
const projectDay = (timezone?: string | null) => timezone ? new Intl.DateTimeFormat('sv-SE', { timeZone: timezone, year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date()) : today()

const PhysicalProgressPanel: React.FC = () => {
  const [params] = useSearchParams()
  const { currentProject } = useProject(); const { user } = useAuth(); const { setUnsavedChanges, requestNavigation } = useUIContext()
  const projectId = currentProject?.id || ''; const canManage = user?.role === 'manager' || user?.role === 'admin'
  const [asOf, setAsOf] = useState(() => params.get('as_of') || projectDay(currentProject?.timezone)); const [cutoff, setCutoff] = useState(params.get('fact_cutoff') || '')
  const [scopeKey, setScopeKey] = useState('project'); const [tasks, setTasks] = useState<ConstructionTask[]>([])
  const [bases, setBases] = useState<ProgressBasis[]>([]); const [metrics, setMetrics] = useState<ProgressMetrics | null>(null)
  const [draft, setDraft] = useState<ProgressBasisInput>(() => initial(projectDay(currentProject?.timezone)))
  const [baseline, setBaseline] = useState(() => JSON.stringify(initial(projectDay(currentProject?.timezone))))
  const [editor, setEditor] = useState(false); const [busy, setBusy] = useState(false); const [error, setError] = useState(''); const [notice, setNotice] = useState('')
  const [addTaskId, setAddTaskId] = useState(''); const mounted = useRef(true); const reading = useRef(0); const saving = useRef(false)
  const scope = `${user?.id}:${projectId}`; const context = useRef(scope); context.current = scope
  const pending = useRef<{ body: string; request: string } | null>(null)
  const body = JSON.stringify({ ...draft, request_id: '' }); const dirty = editor && body !== baseline
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; reading.current++ } }, [])
  useEffect(() => {
    setUnsavedChanges(dirty || busy, undefined, { blocked: busy, message: busy ? '进度基准正在读取或保存，请等待。' : '进度基准输入尚未保存。' })
    const warn = (e: BeforeUnloadEvent) => { if (dirty || saving.current) { e.preventDefault(); e.returnValue = '' } }
    window.addEventListener('beforeunload', warn)
    return () => { setUnsavedChanges(false); window.removeEventListener('beforeunload', warn) }
  }, [dirty, busy, setUnsavedChanges])
  const valid = (captured: string, request: number) => mounted.current && context.current === captured && reading.current === request
  const load = async () => {
    if (!projectId || saving.current) return
    const captured = scope, request = ++reading.current; setBusy(true); setError('')
    try {
      const [list, config, result] = await Promise.all([progressApi.bases(projectId), factLedgerApi.listTasks({ project_id: projectId, include_closed: true }), progressApi.metrics(projectId, asOf, scopeKey, cutoff)])
      if (!valid(captured, request)) return
      setBases(list.data.items); setTasks(config.data.items); setMetrics(result.data)
    } catch (e) { if (valid(captured, request)) { setError(text(e)); setMetrics(null) } }
    finally { if (valid(captured, request)) setBusy(false) }
  }
  useEffect(() => { void load() }, [scope]) // Initial StrictMode reads supersede their cancelled predecessors.
  const patch = (changes: Partial<ProgressBasisInput>) => setDraft(old => ({ ...old, ...changes }))
  const patchTask = (index: number, changes: Partial<ProgressTaskInput>) => setDraft(old => ({ ...old, tasks: old.tasks.map((t, i) => i === index ? { ...t, ...changes } : t) }))
  const openNew = () => { const value = initial(asOf); value.scope_name = currentProject?.name || ''; value.scope_key = scopeKey
    setDraft(value); setBaseline(JSON.stringify(value)); setEditor(true); setError(''); setNotice(''); pending.current = null }
  const revise = async (basis: ProgressBasis) => {
    if (dirty || saving.current) return
    const captured = scope, request = ++reading.current; setBusy(true); setError('')
    try {
      const result = await progressApi.basis(basis.id)
      if (!valid(captured, request)) return
      const value: ProgressBasisInput = { request_id: '', scope_key: result.data.scope_key, scope_name: result.data.scope_name, scope_kind: result.data.scope_kind,
        effective_from: result.data.effective_from, data_date: result.data.data_date, baseline_ref: result.data.baseline_ref,
        weight_method: result.data.weight_method, source_ref: result.data.source_ref, plan_import_id: result.data.plan_import_id,
        supersedes_id: result.data.id, tasks: result.data.tasks }
      setDraft(value); setBaseline(JSON.stringify(value)); setEditor(true); pending.current = null
    } catch (e) { if (valid(captured, request)) setError(text(e)) }
    finally { if (valid(captured, request)) setBusy(false) }
  }
  const save = async () => {
    if (!projectId || saving.current) return
    if (!draft.scope_name.trim() || !draft.source_ref.trim() || !draft.baseline_ref.trim() || !draft.tasks.length ||
      draft.tasks.some(t => !t.weight.trim() || !t.source_ref.trim() || t.plan_points.some(p => !p.point_date || !p.cumulative_planned_quantity.trim() || !p.source_ref.trim()))) {
      setError('请填写范围、基线与来源，并给所选任务填写物理权重和来源。计划点可不配置；已添加的计划点须完整。'); return
    }
    if (!pending.current || pending.current.body !== body) pending.current = { body, request: crypto.randomUUID() }
    const captured = scope, request = ++reading.current; saving.current = true; setBusy(true); setError('')
    try {
      const result = await progressApi.saveBasis(projectId, { ...draft, request_id: pending.current.request })
      if (!valid(captured, request)) return
      setBases(old => [result.data, ...old.filter(b => b.id !== result.data.id)]); setBaseline(body); setEditor(false)
      setScopeKey(result.data.scope_key); setNotice(`物理进度基准版本 ${result.data.version_number} 已保存，旧版本和账本保持原数。`)
      try {
        const read = await progressApi.metrics(projectId, asOf, result.data.scope_key, cutoff)
        if (valid(captured, request)) setMetrics(read.data)
      } catch (e) { if (valid(captured, request)) { setMetrics(null); setError('基准版本已保存，进度回读失败，请查询进度：' + text(e)) } }
    } catch (e) { if (valid(captured, request)) setError(text(e) + '。重试沿用同一请求编号。') }
    finally { saving.current = false; if (valid(captured, request)) setBusy(false) }
  }
  if (!projectId) return <Alert severity="info">请先选择项目。</Alert>
  return <Stack spacing={2}>
    <Paper variant="outlined" sx={{ p: 2 }}><Typography variant="h6">物理进度</Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>以已确认目标、物理工作权重和批准净工程量计算。权重独立于价格，未配置时不阻断产值主报。</Typography>
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={1}>
        <TextField label="进度发生截点" type="date" value={asOf} onChange={e => setAsOf(e.target.value)} disabled={busy} InputLabelProps={{ shrink: true }} />
        <TextField label="进度知悉截点（UTC，可留空）" value={cutoff} onChange={e => setCutoff(e.target.value)} disabled={busy} placeholder="2026-10-05T09:00:00Z" />
        <TextField label="进度范围标识" value={scopeKey} onChange={e => setScopeKey(e.target.value)} disabled={busy} />
        <Button variant="contained" onClick={() => void load()} disabled={busy || !asOf || !scopeKey}>查询进度</Button>
      </Stack>
    </Paper>
    {error && <Alert severity="error">{error}</Alert>}{notice && <Alert severity="success">{notice}</Alert>}
    {metrics && <Paper variant="outlined" sx={{ p: 2 }}>
      <Typography variant="subtitle1">{metrics.basis?.scope_name || '当前任务'} · {metrics.level}</Typography>
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={3} sx={{ my: 1 }}>
        <Box><Typography variant="caption">截至{metrics.as_of}实际</Typography><Typography data-testid="physical-actual" variant="h6">{pct(metrics.actual_percent)}</Typography></Box>
        <Box><Typography variant="caption">计划（{metrics.comparison_as_of || '无权威日期点'}）</Typography><Typography data-testid="physical-plan" variant="h6">{pct(metrics.planned_percent)}</Typography></Box>
        <Box><Typography variant="caption">同日期实际－计划</Typography><Typography data-testid="physical-gap" variant="h6">{metrics.gap_pp == null ? '未知' : `${Number(metrics.gap_pp).toLocaleString('zh-CN', { maximumFractionDigits: 3 })}个百分点`}</Typography></Box>
        <Box><Typography variant="caption">已知子范围 / 覆盖权重</Typography><Typography variant="body1">{pct(metrics.known_subscope_percent)} / {pct(metrics.coverage_percent)}</Typography></Box>
      </Stack>
      {metrics.comparison_as_of && metrics.comparison_as_of !== metrics.as_of && <Alert severity="info">最新完整计划点为{metrics.comparison_as_of}，偏差采用当天批准实绩{pct(metrics.comparison_actual_percent)}；没有向{metrics.as_of}线性补计划。</Alert>}
      {metrics.data_gaps.length > 0 && <Alert severity="info">当前有{metrics.data_gaps.length}项进度依据缺口，未知指标保持未知。产值仍可查看和报告。</Alert>}
      {metrics.basis && <Typography variant="caption">基线{metrics.basis.baseline_ref} · 数据日期{metrics.basis.data_date} · 版本{metrics.basis.version_number} · 确认时间{metrics.basis.confirmed_at} · {metrics.basis.source_ref}</Typography>}
      <TableContainer><Table size="small" aria-label="物理进度任务"><TableHead><TableRow>{['任务', '目标', '批准累计量', '物理权重', '原始完成', '异常'].map(h => <TableCell key={h}>{h}</TableCell>)}</TableRow></TableHead>
        <TableBody>{metrics.tasks.map(t => <TableRow key={t.work_task_id}><TableCell>{tasks.find(v => v.id === t.work_task_id)?.process_name || tasks.find(v => v.id === t.work_task_id)?.process_code || t.work_task_id}</TableCell>
          <TableCell>{quantity(t.target_quantity)} {t.unit}</TableCell><TableCell>{quantity(t.quantity)} {t.unit}</TableCell><TableCell>{quantity(t.weight)}</TableCell><TableCell>{pct(t.raw_percent)}</TableCell>
          <TableCell>{t.anomalies.map(a => a.code === 'above_target' ? `超目标${a.excess_quantity} ${t.unit}（聚合封顶）` : `负净量${a.quantity} ${t.unit}`).join('；') || '—'}</TableCell></TableRow>)}</TableBody></Table></TableContainer>
    </Paper>}
    {canManage && <Paper variant="outlined" sx={{ p: 2 }}>
      <Stack direction="row" justifyContent="space-between"><Typography variant="subtitle1">物理权重与分期计划基准</Typography><Button onClick={openNew} disabled={busy || dirty}>新建进度基准</Button></Stack>
      <Typography variant="body2" color="text.secondary">计划负责人提供预算工时或明确的工作量点，不按清单金额自动配权。计划曲线仅接收有来源的累计数量点。</Typography>
      {!editor && bases.map(b => <Stack key={b.id} direction="row" alignItems="center" sx={{ mt: 1 }}><Typography variant="body2" sx={{ flex: 1 }}>{b.scope_name} · 版本{b.version_number} · {b.baseline_ref} · {b.superseded_at ? '历史版本' : '当前确认版本'}</Typography>
        <Button onClick={() => void revise(b)} disabled={busy || !!b.superseded_at}>修订版本{b.version_number}</Button></Stack>)}
      {editor && <Stack spacing={2} sx={{ mt: 2 }}>
        <Stack direction={{ xs: 'column', md: 'row' }} spacing={1}><TextField label="基准范围标识" value={draft.scope_key} onChange={e => patch({ scope_key: e.target.value })} disabled={busy || !!draft.supersedes_id} />
          <TextField required label="基准范围名称" value={draft.scope_name} onChange={e => patch({ scope_name: e.target.value })} disabled={busy} />
          <TextField select label="范围类型" value={draft.scope_kind} onChange={e => patch({ scope_kind: e.target.value as ProgressBasisInput['scope_kind'] })} disabled={busy}>
            {([['project', '整个项目'], ['lot', 'LOT范围'], ['wbs', 'WBS范围'], ['task_range', '指定任务范围']] as const).map(([v, label]) => <MenuItem key={v} value={v}>{label}</MenuItem>)}
          </TextField></Stack>
        <Stack direction={{ xs: 'column', md: 'row' }} spacing={1}><TextField type="date" label="基准有效日" value={draft.effective_from} onChange={e => patch({ effective_from: e.target.value })} InputLabelProps={{ shrink: true }} disabled={busy} />
          <TextField type="date" label="计划数据日期" value={draft.data_date} onChange={e => patch({ data_date: e.target.value })} InputLabelProps={{ shrink: true }} disabled={busy} />
          <TextField required label="批准基线编号" value={draft.baseline_ref} onChange={e => patch({ baseline_ref: e.target.value })} disabled={busy} />
          <TextField select label="物理权重依据" value={draft.weight_method} onChange={e => patch({ weight_method: e.target.value as ProgressBasisInput['weight_method'] })} disabled={busy}>
            <MenuItem value="manual_work_points">计划负责人确认的工作量点</MenuItem><MenuItem value="budget_hours">预算工时</MenuItem></TextField></Stack>
        <TextField required label="基准来源及确认说明" value={draft.source_ref} onChange={e => patch({ source_ref: e.target.value })} disabled={busy} />
        <Stack direction="row" spacing={1}><TextField select label="添加进度任务" value={addTaskId} onChange={e => setAddTaskId(e.target.value)} disabled={busy} sx={{ minWidth: 180, flex: 1 }}>
          <MenuItem value="">请选择任务</MenuItem>{tasks.filter(t => !draft.tasks.some(v => v.work_task_id === t.id)).map(t => <MenuItem key={t.id} value={t.id}>{t.process_code} · {t.process_name || t.unit}</MenuItem>)}</TextField>
          <Button disabled={busy || !addTaskId} onClick={() => { const task = tasks.find(t => t.id === addTaskId); if (!task) return
            patch({ tasks: [...draft.tasks, { work_task_id: task.id, unit: task.unit || '', target_quantity: task.target_quantity == null ? null : String(task.target_quantity), weight: '', source_ref: '', plan_points: [] }] }); setAddTaskId('') }}>加入任务</Button></Stack>
        {draft.tasks.map((task, i) => {
          const label = tasks.find(t => t.id === task.work_task_id)?.process_code || task.work_task_id
          return <Paper key={task.work_task_id} variant="outlined" sx={{ p: 1.5 }}><Stack spacing={1}>
            <Stack direction="row" justifyContent="space-between"><Typography variant="subtitle2">{label} · {task.unit}</Typography><Button disabled={busy} onClick={() => patch({ tasks: draft.tasks.filter((_, j) => i !== j) })}>移除{label}</Button></Stack>
            <Stack direction={{ xs: 'column', md: 'row' }} spacing={1}><TextField label={`目标量 ${label}`} value={task.target_quantity || ''} onChange={e => patchTask(i, { target_quantity: e.target.value || null })} disabled={busy} />
              <TextField required label={`物理权重 ${label}`} value={task.weight} onChange={e => patchTask(i, { weight: e.target.value })} disabled={busy} />
              <TextField required label={`目标与权重来源 ${label}`} value={task.source_ref} onChange={e => patchTask(i, { source_ref: e.target.value })} disabled={busy} sx={{ flex: 1 }} /></Stack>
            {task.plan_points.map((point, j) => <Stack key={j} direction={{ xs: 'column', md: 'row' }} spacing={1}>
              <TextField type="date" label={`计划截止日 ${label} ${j + 1}`} value={point.point_date} onChange={e => patchTask(i, { plan_points: task.plan_points.map((p, k) => k === j ? { ...p, point_date: e.target.value } : p) })} InputLabelProps={{ shrink: true }} disabled={busy} />
              <TextField label={`累计计划量 ${label} ${j + 1}`} value={point.cumulative_planned_quantity} onChange={e => patchTask(i, { plan_points: task.plan_points.map((p, k) => k === j ? { ...p, cumulative_planned_quantity: e.target.value } : p) })} disabled={busy} />
              <TextField label={`计划点来源 ${label} ${j + 1}`} value={point.source_ref} onChange={e => patchTask(i, { plan_points: task.plan_points.map((p, k) => k === j ? { ...p, source_ref: e.target.value } : p) })} disabled={busy} sx={{ flex: 1 }} />
              <Button disabled={busy} onClick={() => patchTask(i, { plan_points: task.plan_points.filter((_, k) => k !== j) })}>移除计划点</Button></Stack>)}
            <Button disabled={busy} onClick={() => patchTask(i, { plan_points: [...task.plan_points, { point_date: '', cumulative_planned_quantity: '', source_ref: '' }] })}>添加计划点 {label}</Button>
          </Stack></Paper>
        })}
        <Button variant="contained" disabled={busy} onClick={() => void save()}>确认保存物理进度基准</Button>
        <Button disabled={busy} onClick={() => requestNavigation(() => { setEditor(false); pending.current = null })}>取消本次配置</Button>
      </Stack>}
    </Paper>}
    {metrics && <Accordion><AccordionSummary>进度依据与缺口</AccordionSummary><AccordionDetails>
      <Typography variant="body2">发生截点{metrics.as_of} · 知悉截点{metrics.fact_cutoff || '当前已知'} · 范围{metrics.scope_key} · {metrics.level}</Typography>
      {metrics.data_gaps.map(g => <Typography key={g} variant="body2">{g.startsWith('task_quantity_or_target_unknown') ? '任务累计量或目标未知' : g.startsWith('negative_net_quantity') ? '负净量需要核对' : g === 'physical_weight_basis_missing' ? '尚未配置物理权重基准' : g === 'authoritative_common_plan_point_missing' ? '缺少同日期权威分期计划点' : g === 'project_scope_has_unweighted_tasks' ? '项目范围还有未纳入权重的任务' : '部分任务依据待核对'}</Typography>)}
    </AccordionDetails></Accordion>}
  </Stack>
}
export default PhysicalProgressPanel
