import { useEffect, useRef, useState } from 'react'
import { Accordion, AccordionDetails, AccordionSummary, Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, Typography } from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { issuesApi, type Issue } from '../../api/issues'
import { IssueRegistrationFields, newRegistration, registrationPayload } from '../issue-warning/IssueRegistration'
import { closureError, useClosureContext } from '../issue-warning/closureContext'

/** 研判仅预填协调建议；责任人、期限和正式登记仍由用户确认。 */
export default function P6RiskActionDialog({ contextKey, title, measures, sourceNote, workTaskIds, onClose, onSaved, onBusyChange }: {
  contextKey: string
  title: string
  measures: string
  sourceNote: string
  workTaskIds: readonly string[]
  onClose: () => void
  onSaved: (issue: Issue) => void
  onBusyChange?: (busy: boolean) => void
}) {
  const { key, projectId, user, isCurrent } = useClosureContext()
  const [draft, setDraft] = useState(() => ({ ...newRegistration(title), category: '进度', control_measures: measures }))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const lock = useRef(false)
  const liveScope = useRef(contextKey)
  liveScope.current = contextKey
  const canRegister = ['project_manager', 'manager', 'admin'].includes(user?.role || '')
  useEffect(() => () => { onBusyChange?.(false) }, [onBusyChange])
  const save = async () => {
    if (lock.current || !canRegister || !projectId || !draft.title.trim() || !isCurrent(key)) return
    if (draft.work_task_id && !workTaskIds.includes(draft.work_task_id)) { setError('所选施工任务不属于本次固定研判，请重新明确选择'); return }
    const captured = contextKey
    lock.current = true; setBusy(true); setError(''); onBusyChange?.(true)
    try {
      const response = await issuesApi.create({ ...registrationPayload(projectId, draft), control_measures: `${draft.control_measures.trim()}\n\n[固定研判来源]\n${sourceNote}` })
      if (!isCurrent(key) || liveScope.current !== captured) return
      if (!response.data?.id || response.data.project_id !== projectId) throw new Error('未取得当前项目的登记结果，请先到现场整改核对')
      onSaved(response.data)
    } catch (reason) {
      if (isCurrent(key) && liveScope.current === captured) setError(closureError(reason, '协调事项登记失败'))
    } finally {
      lock.current = false
      if (isCurrent(key) && liveScope.current === captured) { setBusy(false); onBusyChange?.(false) }
    }
  }
  return <Dialog open fullWidth maxWidth="sm" onClose={busy ? undefined : onClose}>
    <DialogTitle>登记进度协调事项</DialogTitle>
    <DialogContent dividers>
      <Alert severity="info">以下为计划依赖研判建议。请核对描述、责任人和期限后登记，登记不会改动计划或认定延期。</Alert>
      <Typography variant="body2" sx={{ mt: 1 }}>{workTaskIds.length ? `本次固定研判关联 ${new Set(workTaskIds).size} 项施工任务。请明确选择；未选择时按普通协调事项登记，不写入任务归属。` : '本次固定研判尚无可关联的施工任务。可先登记普通协调事项，核定任务映射后再明确关联。'}</Typography>
      {error && <Alert severity="error" sx={{ mt: 1 }}>{error}</Alert>}
      <IssueRegistrationFields draft={draft} onChange={setDraft} disabled={busy || !canRegister} taskCandidates={workTaskIds} />
      <Accordion disableGutters elevation={0} sx={{ mt: 1, '&:before': { display: 'none' } }}><AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="caption">固定研判来源 · 随事项留存</Typography></AccordionSummary><AccordionDetails><Typography variant="caption" sx={{ overflowWrap: 'anywhere', whiteSpace: 'pre-wrap' }}>{sourceNote}</Typography></AccordionDetails></Accordion>
      <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>责任人和期限保持待确认；后续整改、复核与留痕沿用现场整改流程。</Typography>
    </DialogContent>
    <DialogActions>
      <Button disabled={busy} onClick={onClose}>取消</Button>
      <Button variant="contained" disabled={busy || !canRegister || !draft.title.trim()} onClick={save}>{busy ? '登记中…' : '确认登记'}</Button>
    </DialogActions>
  </Dialog>
}
