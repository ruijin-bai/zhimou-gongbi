/** 施工任务配置：位置与工序明确选择，计划关联与计价依据由管理人员确认。 */
import React, { useEffect, useRef, useState } from 'react'
import { Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Stack, TextField, Typography } from '@mui/material'
import { factLedgerApi, type ConstructionTask, type ConstructionTaskCreate } from '../../api/factLedger'
import { p6Api, type P6ImportItem, type P6Task } from '../../api/p6'
import { workpointsApi } from '../../api/workpoints'
import { useAuth } from '../../hooks/useAuth'
import { useProject } from '../../store/ProjectContext'
import WorkpointPicker from '../common/WorkpointPicker'
import type { Workpoint } from '../../types'
import ConfigurationChanges from './ConfigurationChanges'
import { configChangesApi, type ConfigChange, type ConfigPayload } from '../../api/taskConfigChanges'

interface Props {
  projectId: string
  task?: ConstructionTask
  edit?: boolean
  onClose: () => void
  onChanged: () => void
}

const message = (error: unknown) => {
  const e = error as { response?: { data?: { message?: string } }; message?: string }
  return e.response?.data?.message || e.message || '配置保存失败'
}

const TaskConfigDialog: React.FC<Props> = ({ projectId, task, edit = false, onClose, onChanged }) => {
  const { user } = useAuth()
  const { currentProject } = useProject()
  const canManage = user?.role === 'admin' || user?.role === 'manager'
  const scope = `${user?.id || ''}:${currentProject?.id || ''}`
  const initialScope = useRef(scope)
  const scopeRef = useRef(scope)
  scopeRef.current = scope
  const alive = useRef(true)
  const request = useRef(0)
  const [workpoints, setWorkpoints] = useState<Workpoint[]>([])
  const [imports, setImports] = useState<P6ImportItem[]>([])
  const [p6Tasks, setP6Tasks] = useState<P6Task[]>([])
  const [savedTask, setSavedTask] = useState(task || null)
  const [workpointId, setWorkpointId] = useState('')
  const [processCode, setProcessCode] = useState('')
  const [processName, setProcessName] = useState(task?.process_name || '')
  const [unit, setUnit] = useState(task?.unit || '')
  const [target, setTarget] = useState(task?.target_quantity == null ? '' : String(task.target_quantity))
  const [price, setPrice] = useState(task?.unit_price == null ? '' : String(task.unit_price))
  const [currency, setCurrency] = useState(task?.currency || '')
  const [basis, setBasis] = useState(task?.price_basis || '')
  const [status, setStatus] = useState<'open' | 'closed'>(task?.status === 'closed' ? 'closed' : 'open')
  const [reason, setReason] = useState('')
  const [importId, setImportId] = useState('')
  const [p6TaskId, setP6TaskId] = useState('')
  const [ratio, setRatio] = useState('')
  const [loading, setLoading] = useState(true)
  const [plansLoading, setPlansLoading] = useState(false)
  const [busy, setBusy] = useState(false)
  const busyRef = useRef(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [removeId, setRemoveId] = useState('')
  const [removeReason, setRemoveReason] = useState('')
  const [change, setChange] = useState<ConfigChange | null>(null)
  const [revision, setRevision] = useState(0)
  const [workflowReady, setWorkflowReady] = useState(false)
  const validScope = canManage && currentProject?.id === projectId && scope === initialScope.current
  const isCurrent = () => alive.current && scopeRef.current === initialScope.current
  const saveProposal = async (payload: ConfigPayload) => {
    if (!savedTask || !workflowReady) throw new Error('配置审批服务尚未就绪')
    if (change) await configChangesApi.action(change, 'edit', '', { ...change.payload, ...payload })
    else await configChangesApi.create(savedTask.id, payload)
    if (!isCurrent()) return
    setChange(null); setRevision(v => v + 1)
    setNotice('服务端草稿已保存，尚未生效；请在下方提交独立审批。')
  }
  const loadProposal = (row: ConfigChange) => {
    setChange(row); setReason(row.payload.reason)
    const values = row.payload.task
    if (values) {
      setProcessName(values.process_name ?? savedTask?.process_name ?? '')
      const merged = { ...savedTask, ...values }
      setUnit(merged.unit ?? '')
      setTarget(merged.target_quantity == null ? '' : String(merged.target_quantity))
      setPrice(merged.unit_price == null ? '' : String(merged.unit_price))
      setCurrency(merged.currency ?? ''); setBasis(merged.price_basis ?? '')
      setStatus(merged.status === 'closed' ? 'closed' : 'open')
    }
    if (row.payload.mapping) {
      setP6TaskId(row.payload.mapping.p6_task_id)
      setRatio(String(Number(row.payload.mapping.allocation_ratio) * 100))
    }
    if (row.payload.remove_mapping_id) { setRemoveId(row.payload.remove_mapping_id); setRemoveReason(row.payload.reason) }
    setNotice('已载入修订；核对表单并保存后重新提交审批。')
  }

  useEffect(() => {
    alive.current = true
    setLoading(true)
    Promise.all([workpointsApi.list(undefined, projectId), p6Api.listImports(projectId)])
      .then(([points, versions]) => {
        if (!isCurrent()) return
        setWorkpoints(points.data || [])
        setImports(versions.data || [])
      })
      .catch(e => { if (isCurrent()) setError(message(e)) })
      .finally(() => { if (isCurrent()) setLoading(false) })
    return () => { alive.current = false; request.current += 1 }
  }, [projectId])

  useEffect(() => {
    const token = ++request.current
    setP6Tasks([])
    setP6TaskId('')
    if (!importId) { setPlansLoading(false); return }
    setPlansLoading(true)
    p6Api.listTasks({ project_id: projectId, import_id: importId })
      .then(res => { if (isCurrent() && request.current === token) setP6Tasks((res.data.items || []).filter(item => !item.excluded)) })
      .catch(e => { if (isCurrent() && request.current === token) setError(message(e)) })
      .finally(() => { if (isCurrent() && request.current === token) setPlansLoading(false) })
  }, [importId, projectId])

  const configuration = () => {
    const numeric = (value: string) => value.trim() ? Number(value) : undefined
    const targetValue = numeric(target), priceValue = numeric(price)
    if ([targetValue, priceValue].some(value => value !== undefined && (!Number.isFinite(value) || value < 0 || value > 1000000000))) {
      setError('目标量与单价须为非负有效数字；未知时请留空'); return
    }
    if (targetValue !== undefined && !unit.trim()) { setError('有目标量时须明确配置计量单位'); return }
    const pricing = [priceValue !== undefined, !!currency.trim(), !!basis.trim()]
    if (pricing.some(Boolean) && !pricing.every(Boolean)) {
      setError('填写单价时须同时注明币种和价格依据；无依据请全部留空'); return
    }
    if (priceValue !== undefined && (!unit.trim() || !/^[A-Z]{3}$/.test(currency.trim().toUpperCase()))) {
      setError('计价须配置单位，币种请填写三字母代码（如 CNY、USD）'); return
    }
    return { targetValue, priceValue }
  }

  const create = async () => {
    if (!validScope || busyRef.current || loading) return
    setError(''); setNotice('')
    if (!workpointId || !processCode.trim()) { setError('请选择施工位置并填写工序编码'); return }
    const values = configuration()
    if (!values) return
    const { targetValue, priceValue } = values
    const payload: ConstructionTaskCreate = {
      project_id: projectId, workpoint_id: workpointId, process_code: processCode.trim(),
      ...(processName.trim() ? { process_name: processName.trim() } : {}),
      ...(unit.trim() ? { unit: unit.trim() } : {}),
      ...(targetValue !== undefined ? { target_quantity: targetValue } : {}),
      ...(priceValue !== undefined ? { unit_price: priceValue, currency: currency.trim().toUpperCase(), price_basis: basis.trim() } : {}),
    }
    busyRef.current = true; setBusy(true)
    try {
      const res = await factLedgerApi.createTask(payload)
      if (!isCurrent()) return
      setSavedTask(res.data); setNotice('施工任务已创建。可继续明确选择 P6 作业及分配比例。'); onChanged()
    } catch (e) { if (isCurrent()) setError(message(e)) }
    finally { busyRef.current = false; if (isCurrent()) setBusy(false) }
  }

  const update = async () => {
    if (!validScope || !savedTask || busyRef.current || loading) return
    setError(''); setNotice('')
    if (!reason.trim()) { setError('请填写本次配置修改原因'); return }
    const values = configuration()
    if (!values) return
    busyRef.current = true; setBusy(true)
    try {
      await saveProposal({ reason: reason.trim(), task: {
        process_name: processName.trim() || null, unit: unit.trim() || null,
        target_quantity: values.targetValue ?? null, unit_price: values.priceValue ?? null,
        currency: currency.trim().toUpperCase() || null, price_basis: basis.trim() || null,
        status, reason: reason.trim(),
      } })
      if (!isCurrent()) return
      setReason('')
    } catch (e) { if (isCurrent()) setError(message(e)) }
    finally { busyRef.current = false; if (isCurrent()) setBusy(false) }
  }

  const associate = async () => {
    if (!validScope || !savedTask || busyRef.current || plansLoading) return
    setError(''); setNotice('')
    const value = Number(ratio)
    if (!importId || !p6TaskId || !ratio.trim() || !Number.isFinite(value) || value <= 0 || value > 100) {
      setError('请选择计划批次和作业，并明确填写大于0且不超过100%的分配比例'); return
    }
    busyRef.current = true; setBusy(true)
    try {
      await saveProposal({ mapping: { p6_task_id: p6TaskId, allocation_ratio: value / 100 }, reason: reason.trim() || '明确任务与计划作业分配' })
      if (!isCurrent()) return
      setP6TaskId(''); setRatio('')
      try {
        const res = await factLedgerApi.listTasks({ project_id: projectId, workpoint_id: savedTask.workpoint_id, include_closed: true })
        if (isCurrent()) setSavedTask(res.data.items.find(item => item.id === savedTask.id) || savedTask)
      } catch { if (isCurrent()) setError('关联已保存，但列表刷新失败，请重新打开核对。') }
    } catch (e) { if (isCurrent()) setError(message(e)) }
    finally { busyRef.current = false; if (isCurrent()) setBusy(false) }
  }

  const remove = async () => {
    if (!validScope || !savedTask || !removeId || busyRef.current) return
    setError(''); setNotice('')
    if (!removeReason.trim()) { setError('请填写取消关联的原因'); return }
    busyRef.current = true; setBusy(true)
    try {
      await saveProposal({ remove_mapping_id: removeId, reason: removeReason.trim() })
      if (!isCurrent()) return
      setRemoveId(''); setRemoveReason('')
    } catch (e) { if (isCurrent()) setError(message(e)) }
    finally { busyRef.current = false; if (isCurrent()) setBusy(false) }
  }

  return <Dialog open onClose={() => { if (!busy) onClose() }} maxWidth="md" fullWidth>
    <DialogTitle>{edit ? '配置施工任务' : savedTask ? '关联施工任务与 P6 作业' : '创建施工任务'}</DialogTitle>
    <DialogContent dividers>
      {!validScope && <Alert severity="warning">项目或账号已变化，请关闭后在当前项目重新配置。</Alert>}
      {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
      {notice && <Alert severity="success" sx={{ mb: 2 }}>{notice}</Alert>}
      {change && <Alert severity="info" action={<Button onClick={() => setChange(null)}>取消修订</Button>}>正在修订草稿版本 {change.version}</Alert>}
      {(!savedTask || edit) ? <Stack spacing={2} sx={{ mb: savedTask ? 2 : 0 }}>
        {edit ? <Typography variant="body2">施工位置：{workpoints.find(point => point.id === savedTask?.workpoint_id)?.name || '位置资料未取得'} · 工序 {savedTask?.process_code}</Typography> : <WorkpointPicker workpoints={workpoints} value={workpointId} onChange={setWorkpointId} label="施工位置" leafOnly disabled={busy || loading || !validScope} />}
        <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' }, gap: 2 }}>
          {!edit && <TextField label="工序编码" value={processCode} onChange={e => setProcessCode(e.target.value)} disabled={busy || !validScope} />}
          <TextField label="工序名称" value={processName} onChange={e => setProcessName(e.target.value)} disabled={busy || !validScope} />
          <TextField label="计量单位（可留空）" value={unit} onChange={e => setUnit(e.target.value)} disabled={busy || !validScope} />
          <TextField label="目标量（可留空）" type="number" value={target} onChange={e => setTarget(e.target.value)} disabled={busy || !validScope} inputProps={{ min: 0 }} />
          <TextField label="单价（无依据留空）" type="number" value={price} onChange={e => setPrice(e.target.value)} disabled={busy || !validScope} inputProps={{ min: 0 }} />
          <TextField label="币种（不默认）" value={currency} onChange={e => setCurrency(e.target.value)} disabled={busy || !validScope} />
        </Box>
        <TextField label="价格依据及版本" value={basis} onChange={e => setBasis(e.target.value)} disabled={busy || !validScope} />
        {edit && <TextField select label="任务状态" value={status} onChange={e => setStatus(e.target.value as 'open' | 'closed')} disabled={busy || !validScope}><MenuItem value="open">开放</MenuItem><MenuItem value="closed">关闭</MenuItem></TextField>}
        {edit && <TextField label="本次修改原因" value={reason} onChange={e => setReason(e.target.value)} disabled={busy || !validScope} required inputProps={{ maxLength: 500 }} />}
        <Typography variant="body2" color="text.secondary">未知目标量或单位可留空，数量完成率会显示未知。P6 工时或金额不用于推算实物工程量。</Typography>
        {edit && <Alert severity="info">已有入账的任务不能改换单位。计价变更仅影响后续批准，已批准记录保留当时价格与产值。</Alert>}
        <Button variant="contained" disabled={busy || loading || !validScope || (edit && !workflowReady)} onClick={edit ? update : create}>{busy ? '保存中…' : edit ? '保存量价配置草稿' : '创建施工任务'}</Button>
      </Stack> : <Typography variant="body2" sx={{ mb: 2 }}>{savedTask.process_name || savedTask.process_code} · 工序 {savedTask.process_code} · 单位 {savedTask.unit || '未配置'}</Typography>}
      {savedTask && <Stack spacing={2}>
        {savedTask.plans.length > 0 && <Box>
          <Typography variant="subtitle2" sx={{ mb: 1 }}>当前 P6 关联</Typography>
          {savedTask.plans.map(plan => <Stack key={plan.mapping_id} direction="row" spacing={1} alignItems="center" sx={{ mb: 0.5 }}><Typography variant="body2" sx={{ flex: 1 }}>{plan.task_code} · {plan.task_name} · {Math.round(plan.allocation_ratio * 10000) / 100}%</Typography><Button size="small" disabled={busy || !validScope} onClick={() => { setRemoveId(plan.mapping_id); setRemoveReason(''); setError('') }}>取消关联</Button></Stack>)}
        </Box>}
        {removeId && <Box sx={{ border: '1px solid #E2E8F0', p: 1.5 }}>
          <Typography variant="body2" sx={{ mb: 1 }}>取消 {savedTask.plans.find(plan => plan.mapping_id === removeId)?.task_code} 的当前关联；原记录保留。</Typography>
          <TextField fullWidth label="取消关联原因" value={removeReason} onChange={e => setRemoveReason(e.target.value)} required disabled={busy || !validScope} inputProps={{ maxLength: 500 }} />
          <Stack direction="row" spacing={1} sx={{ mt: 1 }}><Button disabled={busy || !validScope} onClick={remove}>保存取消关联草稿</Button><Button disabled={busy} onClick={() => { setRemoveId(''); setRemoveReason('') }}>保留关联</Button></Stack>
        </Box>}
        <TextField select label="P6 计划批次" value={importId} onChange={e => setImportId(e.target.value)} disabled={busy || loading || !validScope}>
          <MenuItem value="">请选择批次</MenuItem>{imports.map(item => <MenuItem key={item.id} value={item.id}>{item.file_name} · {item.imported_at?.slice(0, 10)}</MenuItem>)}
        </TextField>
        <TextField select label="P6 计划作业" value={p6TaskId} onChange={e => setP6TaskId(e.target.value)} disabled={busy || plansLoading || !importId || !validScope}>
          <MenuItem value="">{plansLoading ? '正在加载…' : '请选择作业'}</MenuItem>{p6Tasks.map(item => <MenuItem key={item.id} value={item.id}>{item.task_code || item.task_id} · {item.task_name}</MenuItem>)}
        </TextField>
        {!loading && !imports.length && <Alert severity="info">当前项目暂无 P6 计划快照。施工任务仍可记录事实，计划偏差保持未配置。</Alert>}
        <TextField label="本任务实绩分配给该作业的比例（%）" type="number" value={ratio} onChange={e => setRatio(e.target.value)} disabled={busy || !validScope} inputProps={{ min: 0.01, max: 100, step: 0.01 }} helperText="明确填写大于0的比例；同批次总分配不能超过100%，由服务端核查。" />
        <Button variant="contained" disabled={busy || plansLoading || !validScope || !workflowReady || !p6TaskId || !ratio.trim()} onClick={associate}>{busy ? '保存中…' : '保存计划关联草稿'}</Button>
      </Stack>}
      {savedTask && <ConfigurationChanges key={`${scope}:${savedTask.id}`} taskId={savedTask.id} userId={user?.id || ''} revision={revision} disabled={!validScope || busy} onReady={setWorkflowReady} onEdit={loadProposal} onApplied={() => { onChanged(); onClose() }} />}
    </DialogContent>
    <DialogActions><Button disabled={busy} onClick={onClose}>关闭</Button></DialogActions>
  </Dialog>
}

export default TaskConfigDialog
