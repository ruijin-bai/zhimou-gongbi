import { useEffect, useLayoutEffect, useState } from 'react'
import { Alert, Button, MenuItem, Stack, Tab, Tabs, TextField, Typography } from '@mui/material'
import { useLocation, useNavigate } from 'react-router-dom'
import { issuesApi, type Issue } from '../../api/issues'
import { warningsApi, type WarningItem } from '../../api/warnings'
import { IssueRegistrationFields, newRegistration, registrationPayload } from './IssueRegistration'
import { closureError, useClosureContext } from './closureContext'
import { useUIContext } from '../../store/UIContext'
import { withReturnContext } from '../../utils/returnContext'

export default function WarningIssueLink({ warning, onChanged, disabled = false, onDraftState, returnTo }: { warning: WarningItem; onChanged: () => void; disabled?: boolean; onDraftState: (state: { dirty: boolean; busy: boolean }) => void; returnTo?: string }) {
  const { key, projectId, user, isCurrent } = useClosureContext()
  const navigate = useNavigate()
  const location = useLocation()
  const { requestNavigation } = useUIContext()
  const [mode, setMode] = useState('existing')
  const [issues, setIssues] = useState<Issue[]>([])
  const [issueId, setIssueId] = useState('')
  const [draft, setDraft] = useState(() => newRegistration(warning.title, typeof warning.evidence_refs?.workpoint_id === 'string' ? warning.evidence_refs.workpoint_id : ''))
  const [savedDraft] = useState(draft)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const canRegister = ['technician', 'project_manager', 'manager', 'admin'].includes(user?.role || '')
  const dirty = !warning.linked_issue_id && canRegister && (!!issueId || JSON.stringify(draft) !== JSON.stringify(savedDraft))
  // Parent navigation must see the committed child state before the next interaction.
  useLayoutEffect(() => { onDraftState({ dirty, busy }); return () => onDraftState({ dirty: false, busy: false }) }, [dirty, busy, onDraftState])
  useEffect(() => {
    let active = true
    if (projectId && !warning.linked_issue_id && canRegister) issuesApi.list({ project_id: projectId }).then(res => {
      if (active && isCurrent(key)) setIssues((res.data || []).filter(issue => !['closed', 'voided'].includes(issue.status)))
    }).catch(e => { if (active && isCurrent(key)) setError(closureError(e, '整改事项加载失败')) })
    return () => { active = false }
  }, [key, projectId, warning.linked_issue_id, canRegister, isCurrent])
  const save = async () => {
    if (busy || disabled || !projectId || !isCurrent(key) || !Number.isInteger(warning.version)) return
    setBusy(true); setError('')
    try {
      const target = mode === 'existing' ? { issue_id: issueId } : { create_issue: registrationPayload(projectId, draft) }
      await warningsApi.linkIssue(warning.id, projectId, { expected_version: warning.version, ...target })
      if (isCurrent(key)) onChanged()
    } catch (e) { if (isCurrent(key)) setError(closureError(e, '关联失败')) }
    finally { if (isCurrent(key)) setBusy(false) }
  }
  if (warning.linked_issue_id) return <Stack spacing={1}>
    <Alert severity="info">已关联整改事项，办理状态与证据由整改事项统一管理。</Alert>
    <Typography variant="body2">{warning.linked_issue?.title || '关联整改事项'} · 第 {warning.linked_issue?.round ?? '—'} 轮 · 版本 {warning.linked_issue?.version ?? '—'}</Typography>
    <Button variant="contained" disabled={disabled || busy} onClick={() => requestNavigation(() => navigate(withReturnContext(`/issues?issue_id=${encodeURIComponent(warning.linked_issue_id!)}&project_id=${encodeURIComponent(projectId || '')}`, returnTo || `${location.pathname}${location.search}`)))}>前往整改办理</Button>
  </Stack>
  if (!canRegister) return <Typography variant="body2" color="text.secondary">当前角色可查看；登记或关联整改事项需要问题登记权限。</Typography>
  return <Stack spacing={1.5} sx={{ minWidth: 0 }}>
    <Typography variant="subtitle2">转入现场整改</Typography>
    <Typography variant="caption" color="text.secondary">可将多条预警关联到同一整改事项，保留各自的计划与证据依据。</Typography>
    {error && <Alert severity="error">{error}</Alert>}
    <Tabs value={mode} onChange={(_, value) => setMode(value)}><Tab value="existing" label="关联已有整改" disabled={busy || disabled} /><Tab value="new" label="登记新整改" disabled={busy || disabled} /></Tabs>
    {mode === 'existing' ? <TextField select fullWidth label="已有整改事项" SelectProps={{ inputProps: { 'aria-label': '已有整改事项' } }} size="small" value={issueId} onChange={e => setIssueId(e.target.value)} disabled={busy || disabled}><MenuItem value="">请选择本项目未销项事项</MenuItem>{issues.map(issue => <MenuItem key={issue.id} value={issue.id} sx={{ whiteSpace: 'normal' }}>{issue.title}</MenuItem>)}</TextField> : <IssueRegistrationFields draft={draft} onChange={setDraft} disabled={busy || disabled} />}
    <Button variant="outlined" onClick={save} disabled={busy || disabled || (mode === 'existing' ? !issueId : !draft.title.trim())}>{busy ? '保存中…' : mode === 'existing' ? '确认关联整改' : '登记整改并关联'}</Button>
  </Stack>
}
