import { useEffect, useState } from 'react'
import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Stack, TextField } from '@mui/material'
import { issuesApi, type Issue, type IssueCreate, type IssueOwner } from '../../api/issues'
import { workpointsApi } from '../../api/workpoints'
import WorkpointPicker from '../common/WorkpointPicker'
import type { Workpoint } from '../../types'
import EvidencePicker from './EvidencePicker'
import { closureError, useClosureContext } from './closureContext'
import { useClosureNavigation } from './useClosureNavigation'
import ReturnToContext from '../common/ReturnToContext'
import ConstructionTaskPicker from './ConstructionTaskPicker'
import { useConstructionTasks } from './useConstructionTasks'

export type RegistrationDraft = { title: string; category: string; risk_level: Issue['risk_level']; control_measures: string; responsibility: string; deadline: string; workpoint_id: string; work_task_id: string; owner_id: string; discovery_image_id: string }
export const newRegistration = (title = '', workpointId = ''): RegistrationDraft => ({ title, category: '质量', risk_level: 'medium', control_measures: '', responsibility: '', deadline: '', workpoint_id: workpointId, work_task_id: '', owner_id: '', discovery_image_id: '' })
export function registrationPayload(projectId: string, draft: RegistrationDraft): IssueCreate {
  return { project_id: projectId, title: draft.title.trim(), category: draft.category, risk_level: draft.risk_level,
    control_measures: draft.control_measures.trim() || undefined, responsibility: draft.responsibility.trim() || undefined,
    deadline: draft.deadline || undefined, workpoint_id: draft.workpoint_id || undefined, owner_id: draft.owner_id || undefined,
    discovery_image_id: draft.discovery_image_id || undefined, work_task_id: draft.work_task_id || undefined }
}

export function IssueRegistrationFields({ draft, onChange, disabled, taskCandidates }: { draft: RegistrationDraft; onChange: (draft: RegistrationDraft) => void; disabled?: boolean; taskCandidates?: readonly string[] }) {
  const taskRead = useConstructionTasks()
  const tasks = taskCandidates ? taskRead.items.filter(task => taskCandidates.includes(task.id)) : taskRead.items
  const { key, projectId, isCurrent, user } = useClosureContext()
  const [owners, setOwners] = useState<IssueOwner[]>([])
  const [workpoints, setWorkpoints] = useState<Workpoint[]>([])
  const [error, setError] = useState('')
  const canDispatch = ['project_manager', 'manager', 'admin'].includes(user?.role || '')
  useEffect(() => {
    let active = true
    setOwners([]); setWorkpoints([]); setError('')
    if (!projectId) return
    Promise.all([issuesApi.owners(projectId), workpointsApi.list(undefined, projectId)]).then(([ownerRows, wpRows]) => {
      if (!active || !isCurrent(key)) return
      setOwners(ownerRows.data || []); setWorkpoints(wpRows.data || [])
    }).catch(e => { if (active && isCurrent(key)) setError(closureError(e, '项目责任人或分项加载失败')) })
    return () => { active = false }
  }, [key, projectId, isCurrent])
  const update = (field: keyof RegistrationDraft, value: string) => onChange({ ...draft, [field]: value })
  return <Stack spacing={1.5} sx={{ mt: 1, minWidth: 0 }}>
    {error && <Alert severity="error">{error}</Alert>}
    <TextField fullWidth required label="问题描述" multiline minRows={2} value={draft.title} disabled={disabled} onChange={e => update('title', e.target.value)} />
    <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5}>
      <TextField select fullWidth size="small" label="类别" SelectProps={{ inputProps: { 'aria-label': '类别' } }} value={draft.category} disabled={disabled} onChange={e => update('category', e.target.value)}>{['质量', '安全', '进度', '资源', '其他'].map(value => <MenuItem key={value} value={value}>{value}</MenuItem>)}</TextField>
      <TextField select fullWidth size="small" label="风险等级" SelectProps={{ inputProps: { 'aria-label': '风险等级' } }} value={draft.risk_level} disabled={disabled} onChange={e => update('risk_level', e.target.value)}>{Object.entries({ low: '低风险', medium: '一般风险', high: '较大风险', critical: '重大风险' }).map(([id, name]) => <MenuItem key={id} value={id}>{name}</MenuItem>)}</TextField>
    </Stack>
    <WorkpointPicker workpoints={workpoints} value={draft.workpoint_id} onChange={id => onChange({ ...draft, workpoint_id: id, work_task_id: '', discovery_image_id: '' })} label="分项" allowEmpty emptyLabel="不指定" sx={{ width: '100%', minWidth: 0 }} disabled={disabled} />
    <ConstructionTaskPicker {...taskRead} items={tasks} value={draft.work_task_id} workpointId={draft.workpoint_id} workpointLabels={Object.fromEntries(workpoints.filter(wp => wp.project_id === projectId).map(wp => [wp.id, wp.name]))} disabled={disabled} onChange={task => onChange({ ...draft, work_task_id: task?.id || '', workpoint_id: task?.workpoint_id || draft.workpoint_id, discovery_image_id: task && task.workpoint_id !== draft.workpoint_id ? '' : draft.discovery_image_id })} />
    {taskCandidates && !taskRead.loading && !taskRead.error && tasks.length < new Set(taskCandidates).size && <Alert severity="warning">本次研判关联的部分施工任务当前未取得。请核定任务资料；不会用其他任务替代。</Alert>}
    <TextField select fullWidth size="small" label="整改责任人" SelectProps={{ inputProps: { 'aria-label': '整改责任人' } }} value={draft.owner_id} disabled={disabled} onChange={e => update('owner_id', e.target.value)} helperText={canDispatch ? '选择本项目有效成员，责任单位另填。' : '当前角色可登记并选择本人负责。'}>
      <MenuItem value="">暂不指派</MenuItem>{owners.filter(owner => canDispatch || owner.id === user?.id).map(owner => <MenuItem key={owner.id} value={owner.id}>{owner.name}</MenuItem>)}
    </TextField>
    <TextField fullWidth size="small" label="责任单位" value={draft.responsibility} disabled={disabled} onChange={e => update('responsibility', e.target.value)} />
    <TextField fullWidth size="small" type="date" label="整改期限" InputLabelProps={{ shrink: true }} value={draft.deadline} disabled={disabled} onChange={e => update('deadline', e.target.value)} />
    <TextField fullWidth size="small" label="整改要求与管控措施" multiline minRows={2} value={draft.control_measures} disabled={disabled} onChange={e => update('control_measures', e.target.value)} />
    <EvidencePicker label="发现影像" value={draft.discovery_image_id} onChange={id => update('discovery_image_id', id)} workpointId={draft.workpoint_id} disabled={disabled} />
  </Stack>
}

export default function IssueRegistration({ onClose, onSaved }: { onClose: () => void; onSaved: (issue: Issue) => void }) {
  const { key, projectId, isCurrent } = useClosureContext()
  const [draft, setDraft] = useState(newRegistration)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const requestNavigation = useClosureNavigation(JSON.stringify(draft) !== JSON.stringify(newRegistration()), busy)
  const close = () => requestNavigation(onClose)
  const save = async () => {
    if (busy || !projectId || !draft.title.trim() || !isCurrent(key)) return
    setBusy(true); setError('')
    try {
      const res = await issuesApi.create(registrationPayload(projectId, draft))
      if (isCurrent(key)) onSaved(res.data)
    } catch (e) { if (isCurrent(key)) setError(closureError(e, '登记失败')) }
    finally { if (isCurrent(key)) setBusy(false) }
  }
  return <Dialog open fullWidth maxWidth="sm" onClose={busy ? undefined : close}>
    <DialogTitle>登记现场问题</DialogTitle><DialogContent dividers>{error && <Alert severity="error">{error}</Alert>}<IssueRegistrationFields draft={draft} onChange={setDraft} disabled={busy} /></DialogContent>
    <DialogActions><ReturnToContext label="返回来源工作区" disabled={busy} /><Button onClick={close} disabled={busy}>取消</Button><Button variant="contained" disabled={busy || !draft.title.trim()} onClick={save}>{busy ? '登记中…' : '登记'}</Button></DialogActions>
  </Dialog>
}
