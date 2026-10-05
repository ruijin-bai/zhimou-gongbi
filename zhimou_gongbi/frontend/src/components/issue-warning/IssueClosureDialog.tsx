import { useCallback, useEffect, useRef, useState } from 'react'
import { Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Divider, MenuItem, Paper, Stack, TextField, Typography } from '@mui/material'
import { useLocation, useNavigate } from 'react-router-dom'
import { issuesApi, type Issue, type IssueAction, type IssueHistory, type IssueOwner, type IssueTransition } from '../../api/issues'
import EvidencePicker from './EvidencePicker'
import { closureError, useClosureContext } from './closureContext'
import { measureDecisionsApi, type DecisionReviewInput, type MeasureDecision } from '../../api/measureDecisions'
import MeasureDecisionDetail from '../decision/MeasureDecisionDetail'
import ReturnToContext from '../common/ReturnToContext'
import { withReturnContext } from '../../utils/returnContext'
import { useClosureNavigation } from './useClosureNavigation'
import ConstructionTaskPicker from './ConstructionTaskPicker'
import { useConstructionTasks } from './useConstructionTasks'
import { constructionTaskLabel, constructionTaskPlans } from '../../utils/constructionTaskChoices'

export const issueStatusLabels: Record<Issue['status'], string> = { open: '已发现', dispatched: '已派发', rectifying: '整改中', resolved: '待复查', closed: '已销项', voided: '已作废' }
const actionLabels: Record<IssueAction | 'edit', string> = { dispatch: '派发整改', start: '开始整改', submit_review: '提交整改证据', close: '复查并销项', return_review: '退回整改', reopen: '重开整改', void: '作废问题', edit: '保存要求与责任' }
const historyLabels: Record<string, string> = { ...actionLabels, return: '退回整改', create: '登记问题', warning_link: '关联预警' }
const initialDraft = (issue?: Issue) => ({ owner: issue?.owner_id || '', responsibility: issue?.responsibility || '', deadline: issue?.deadline || '', measures: issue?.control_measures || '', task: issue?.work_task_id || '', taskWorkpoint: issue?.workpoint_id || '', discovery: issue?.discovery_image_id || '', note: '', image: '', reason: '' })
const initialObservation = () => ({ start: '', end: '', cutoff: '', production: '', preparation: '', cost: '', costScope: 'unspecified' as DecisionReviewInput['cost_scope'], currency: '', resources: '', basis: '', assessment: 'insufficient_evidence' as DecisionReviewInput['assessment'] })
const optionalNumber = (value: string) => value.trim() || null

export default function IssueClosureDialog({ issueId, onClose, onChanged, workpointLabels = {} }: { issueId: string; onClose: () => void; onChanged: () => void; workpointLabels?: Record<string, string> }) {
  const { key, projectId, user, isCurrent } = useClosureContext()
  const navigate = useNavigate()
  const location = useLocation()
  const [issue, setIssue] = useState<Issue | null>(null)
  const [history, setHistory] = useState<IssueHistory[]>([])
  const [owners, setOwners] = useState<IssueOwner[]>([])
  const [decision, setDecision] = useState<MeasureDecision | null>(null)
  const [decisionState, setDecisionState] = useState<'loading' | 'known' | 'error'>('loading')
  const [decisionError, setDecisionError] = useState('')
  const [observation, setObservation] = useState(initialObservation)
  const reviewAttempt = useRef<{ body: string; id: string } | null>(null)
  const [draft, setDraft] = useState(initialDraft)
  const [savedDraft, setSavedDraft] = useState(initialDraft)
  const [taskEdited, setTaskEdited] = useState(false)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [confirmDelete, setConfirmDelete] = useState(false)
  const taskRead = useConstructionTasks()
  const currentTask = taskRead.items.find(task => task.id === issue?.work_task_id)
  const initialized = useRef(false)
  const request = useRef(0)
  const actionLock = useRef(false)
  const dirty = JSON.stringify(draft) !== JSON.stringify(savedDraft) || (taskEdited && draft.task !== issue?.work_task_id) || JSON.stringify(observation) !== JSON.stringify(initialObservation())
  const requestNavigation = useClosureNavigation(dirty, !!busy)
  const close = () => requestNavigation(onClose)
  const go = (target: string) => requestNavigation(() => navigate(withReturnContext(target, `${location.pathname}${location.search}`)))
  const baseRead = useRef<{ seq: number; data: Issue } | null>(null)
  const linkedRead = useRef<{ seq: number; data: MeasureDecision | null } | null>(null)
  const associationReady = decisionState === 'known'
  const observationCostLabel = observation.costScope === 'incremental_same_basis' ? '同范围实际增量费用' : observation.costScope === 'total_cost' ? '观察区间总费用' : '实际费用（范围待核）'
  const canManage = ['project_manager', 'manager', 'admin'].includes(user?.role || '')
  const canRectify = ['technician', 'project_manager', 'manager', 'admin'].includes(user?.role || '') && (!issue?.owner_id || issue.owner_id === user?.id || canManage)
  const independent = !!issue && issue.owner_id !== user?.id && issue.review_submitted_by !== user?.id
  const actorName = (id: string | null) => !id ? '未记录' : owners.find(owner => owner.id === id)?.name || history.find(event => event.actor_id === id)?.detail.actor_name || (id === user?.id ? user.full_name || user.username : '已记录办理人')
  const sourceParams = new URLSearchParams(location.search)
  const focusedIssueId = sourceParams.get('issue_id') || sourceParams.get('focus')
  if (focusedIssueId !== issueId) sourceParams.set('issue_id', issueId)
  const effectReturnTo = location.pathname === '/issues' && focusedIssueId === issueId
    ? `${location.pathname}${location.search}` : `/issues?${sourceParams}`
  const load = useCallback(async () => {
    const seq = ++request.current
    if (!projectId || !isCurrent(key)) return
    setLoading(true); setDecisionState('loading'); setDecisionError(''); setDecision(null)
    baseRead.current = null; linkedRead.current = null
    const linkedMatches = (row: MeasureDecision, basic?: Issue) => !!row && typeof row === 'object' && !Array.isArray(row) && row.project_id === projectId && row.issue_id === issueId && row.issue?.id === issueId && row.issue?.project_id === projectId && Number.isInteger(row.issue?.version) && row.issue.version >= 1 && Number.isInteger(row.issue?.round) && row.issue.round >= 1 && row.comparison_snapshot?.version === 'measure_comparison_v1' && /^[a-f0-9]{64}$/.test(row.context_sha256) && (!basic || (row.work_task_id === basic.work_task_id && row.issue.version === basic.version && row.issue.round === basic.round))
    // A missing decision endpoint is unknown, never an ordinary unlinked Issue.
    // Base details remain readable, but mutations wait for an explicit result.
    void measureDecisionsApi.byIssue(issueId).then(linked => {
      if (!isCurrent(key) || seq !== request.current) return
      if (linked.data !== null && !linkedMatches(linked.data, baseRead.current?.seq === seq ? baseRead.current.data : undefined)) throw new Error('关联决定与当前事项、项目或版本不一致，请刷新核对')
      linkedRead.current = { seq, data: linked.data }; setDecision(linked.data); setDecisionState('known')
    }).catch(reason => {
      if (!isCurrent(key) || seq !== request.current) return
      setDecision(null); setDecisionState('error'); setDecisionError(closureError(reason, '关联决定读取失败'))
    })
    try {
      const [detail, events] = await Promise.all([issuesApi.get(issueId), issuesApi.history(issueId)])
      if (!isCurrent(key) || seq !== request.current) return
      if (detail.data?.project_id !== projectId || detail.data.id !== issueId) throw new Error('该整改事项不属于当前项目或事项')
      baseRead.current = { seq, data: detail.data }
      // The independent callback may have completed during the awaited base read.
      const association = linkedRead.current as { seq: number; data: MeasureDecision | null } | null
      if (association?.seq === seq && association.data && !linkedMatches(association.data, detail.data)) { setDecision(null); setDecisionState('error'); setDecisionError('关联决定与当前事项、项目或版本不一致，请刷新核对。办理暂不可用。') }
      setIssue(detail.data); setHistory(events.data || [])
      if (!initialized.current) { setDraft(initialDraft(detail.data)); setSavedDraft(initialDraft(detail.data)); initialized.current = true }
      setError('')
    } catch (e) { if (isCurrent(key) && seq === request.current) { setIssue(null); setHistory([]); setDecision(null); setError(closureError(e, '整改详情加载失败')) } }
    finally { if (isCurrent(key) && seq === request.current) setLoading(false) }
  }, [key, projectId, issueId, isCurrent])
  useEffect(() => { void load(); return () => { request.current += 1 } }, [load])
  useEffect(() => {
    let active = true
    if (projectId && canManage) issuesApi.owners(projectId).then(res => { if (active && isCurrent(key)) setOwners(res.data || []) }).catch(e => { if (active && isCurrent(key)) setError(closureError(e, '责任人加载失败')) })
    return () => { active = false }
  }, [key, projectId, canManage, isCurrent])
  const change = (field: keyof typeof draft, value: string) => setDraft(cur => ({ ...cur, [field]: value }))
  const run = async (action: IssueAction | 'edit') => {
    if (!issue || !isCurrent(key) || !associationReady || busy || actionLock.current || loading || !Number.isInteger(issue.version)) return
    if (action === 'dispatch' && !draft.owner) { setError('派发前请选择本项目整改责任人。'); return }
    if (['return_review', 'reopen', 'void'].includes(action) && !draft.reason.trim()) { setError('请填写退回、重开或作废原因。'); return }
    if (action === 'submit_review' && !draft.note.trim()) { setError('请填写整改说明。'); return }
    if (action === 'close' && !draft.note.trim()) { setError('请填写复查结论。'); return }
    const decisionReview = !!decision && ['close', 'return_review'].includes(action)
    if (decisionReview) {
      if (!independent || !canManage) return
      if (!draft.note.trim() || !observation.start || !observation.end || observation.end < observation.start || !/(?:Z|[+-]\d{2}:\d{2})$/i.test(observation.cutoff) || !Number.isFinite(Date.parse(observation.cutoff))) { setError('请填写复查结论、有效观察起止日期及带时区的已知事实截点。'); return }
      const baselineCutoff = decision!.fact_cutoff
      const baselineInstant = Date.parse(/(?:Z|[+-]\d{2}:\d{2})$/i.test(baselineCutoff) ? baselineCutoff : `${baselineCutoff}Z`)
      if (observation.start <= decision!.as_of || Date.parse(observation.cutoff) < baselineInstant || observation.end > new Date(observation.cutoff).toISOString().slice(0, 10)) { setError('观察区间须在原决定施工截至日期之后，复查事实截点不得早于原截点或观察结束。'); return }
      if ([observation.production, observation.preparation, observation.cost].some(value => value.trim()) && !observation.basis.trim()) { setError('岗位填报作业日或费用，包括明确填0，都须说明测量依据。'); return }
    }
    actionLock.current = true; setBusy(action); setError('')
    try {
      let result
      if (decision && decisionReview) {
        const input: Omit<DecisionReviewInput, 'request_id'> = { expected_context_sha256: decision.context_sha256, expected_issue_version: issue.version, expected_issue_round: issue.round,
          action: action === 'close' ? 'approve_review' : 'return_review', assessment: observation.assessment, note: action === 'close' ? draft.note.trim() : `${draft.note.trim()}\n退回原因：${draft.reason.trim()}`, review_image_id: draft.image || null,
          start_date: observation.start, end_date: observation.end, fact_cutoff: observation.cutoff.trim(), production_shifts: optionalNumber(observation.production), preparation_shifts: optionalNumber(observation.preparation), cost_amount: optionalNumber(observation.cost), cost_scope: observation.costScope, currency: observation.currency.trim() || null, resource_note: observation.resources.trim() || null, measurement_basis: observation.basis.trim() || null }
        const body = JSON.stringify(input)
        if (!reviewAttempt.current || reviewAttempt.current.body !== body) reviewAttempt.current = { body, id: crypto.randomUUID() }
        const reviewed = await measureDecisionsApi.review(decision.id, { ...input, request_id: reviewAttempt.current.id })
        if (!isCurrent(key)) return
        if (reviewed.data?.id !== decision.id || reviewed.data.project_id !== projectId || reviewed.data.work_task_id !== issue.work_task_id || reviewed.data.issue_id !== issue.id || reviewed.data.issue?.id !== issue.id || reviewed.data.issue.project_id !== projectId || reviewed.data.issue.work_task_id !== issue.work_task_id || !Number.isInteger(reviewed.data.issue.version) || reviewed.data.issue.version <= issue.version || reviewed.data.issue.round !== issue.round + (action === 'return_review' ? 1 : 0) || reviewed.data.context_sha256 !== decision.context_sha256 || !Array.isArray(reviewed.data.reviews) || reviewed.data.issue.status !== (action === 'close' ? 'closed' : 'rectifying')) throw new Error('复查回包与当前决定或责任事项不一致，请刷新核对')
        setDecision(reviewed.data); setObservation(initialObservation()); reviewAttempt.current = null
        result = { data: reviewed.data.issue }
      } else if (action === 'edit') result = await issuesApi.update(issue.id, { expected_version: issue.version, ...(!decision ? { control_measures: draft.measures } : {}),
        responsibility: draft.responsibility, deadline: draft.deadline || undefined, discovery_image_id: draft.discovery || undefined,
        ...(!decision && taskEdited && draft.task && draft.task !== issue.work_task_id ? { work_task_id: draft.task, ...(!issue.workpoint_id && draft.taskWorkpoint ? { workpoint_id: draft.taskWorkpoint } : {}) } : {}),
        ...(canManage && draft.owner ? { owner_id: draft.owner } : {}), reason: draft.reason.trim() || undefined })
      else {
        const payload: IssueTransition = { action, expected_version: issue.version }
        if (action === 'dispatch') Object.assign(payload, { owner_id: draft.owner, responsibility: draft.responsibility || undefined, deadline: draft.deadline || undefined })
        if (action === 'submit_review') Object.assign(payload, { discovery_image_id: draft.discovery || undefined, rectification_note: draft.note.trim(), rectification_image_id: draft.image || undefined })
        if (action === 'close') Object.assign(payload, { review_note: draft.note.trim(), review_image_id: draft.image || undefined })
        if (['return_review', 'reopen', 'void'].includes(action)) payload.reason = draft.reason.trim()
        result = await issuesApi.transition(issue.id, payload)
      }
      if (!isCurrent(key)) return
      setIssue(result.data); setDraft(initialDraft(result.data)); setSavedDraft(initialDraft(result.data)); setTaskEdited(false); onChanged(); void load()
    } catch (e) { if (isCurrent(key)) setError(closureError(e)) }
    finally { actionLock.current = false; if (isCurrent(key)) setBusy('') }
  }
  const remove = async () => {
    if (!issue || !isCurrent(key) || !associationReady || decision) return
    setBusy('delete'); setError('')
    try { await issuesApi.remove(issue.id); if (isCurrent(key)) { onChanged(); onClose() } }
    catch (e) { if (isCurrent(key)) setError(closureError(e, '删除失败')) }
    finally { if (isCurrent(key)) setBusy('') }
  }
  const actions: IssueAction[] = !issue ? [] : issue.status === 'open' ? (canManage ? ['dispatch', 'void'] : [])
    : issue.status === 'dispatched' ? [...(canRectify ? ['start' as const] : []), ...(canManage ? ['void' as const] : [])]
    : issue.status === 'rectifying' ? [...(canRectify ? ['submit_review' as const] : []), ...(canManage ? ['void' as const] : [])]
    : issue.status === 'resolved' ? (canManage ? ['close', 'return_review', 'void'] : []) : canManage ? ['reopen'] : []
  return <Dialog open fullWidth maxWidth="md" onClose={busy ? undefined : close} data-testid="issue-closure-dialog">
    <DialogTitle>整改详情</DialogTitle>
    <DialogContent dividers sx={{ overflowWrap: 'anywhere' }}>
      {error && <Alert severity="error" sx={{ mb: 1.5 }}>{error}</Alert>}
      {decisionState === 'loading' && <Typography variant="body2" color="text.secondary">正在核对关联决定，办理暂不可用；基础详情可继续查看。</Typography>}
      {decisionState === 'error' && <Alert severity="warning" sx={{ mb: 1.5 }}>{decisionError}。关联状态未知，所有办理暂不可用；请刷新最新版本重试，不能当作普通未关联事项。</Alert>}
      <Button size="small" onClick={load} disabled={loading || !!busy}>刷新最新版本</Button>
      {loading && <Typography variant="body2">加载中…</Typography>}
      {issue && <>
        <Typography variant="h6" sx={{ mt: 1 }}>{issue.title}</Typography>
        <Stack direction="row" flexWrap="wrap" gap={1} sx={{ my: 1 }}><Chip size="small" label={issueStatusLabels[issue.status]} /><Typography variant="body2">第 {issue.round} 轮 · 版本 {issue.version}</Typography></Stack>
        <Box sx={{ display: 'grid', gridTemplateColumns: { xs: 'minmax(0, 1fr)', md: 'minmax(0, 1fr) minmax(0, 300px)' }, gap: 2 }}>
          <Stack spacing={1.5} sx={{ minWidth: 0 }}>
            <Paper variant="outlined" sx={{ p: 1.5 }}><Typography variant="subtitle2">整改要求与当前证据</Typography><Typography variant="body2" sx={{ mt: 1, whiteSpace: 'pre-wrap' }}>{issue.control_measures || '未记录整改要求'}</Typography>
              <Typography variant="body2" sx={{ mt: 1 }}>责任：{issue.owner_id ? actorName(issue.owner_id) : '未指派'} · {issue.responsibility || '未填写责任单位'}</Typography><Typography variant="body2">期限：{issue.deadline || '未设定'}</Typography>
              <Typography variant="body2" sx={{ mt: 1, overflowWrap: 'anywhere' }}>关联施工任务：{!issue.work_task_id ? '暂未关联，不能按分项推断任务实绩。' : currentTask ? constructionTaskLabel(currentTask) : `已记录关联，任务资料待核对（${issue.work_task_id}）`}</Typography>
              {currentTask && constructionTaskPlans(currentTask) && <Typography variant="caption" color="text.secondary">当前P6关联：{constructionTaskPlans(currentTask)}</Typography>}
              {issue.work_task_id && taskRead.error && <Alert severity="warning" action={<Button onClick={taskRead.retry}>重读任务</Button>}>任务名称与当前计划关联读取失败；已记录任务标识保留。</Alert>}
              <Typography variant="body2" sx={{ mt: 1 }}>整改：{issue.rectification_note || '本轮尚未提交'}</Typography><Typography variant="body2">复查：{issue.review_note || '本轮尚未复查'}</Typography>
              <Typography variant="caption" color="text.secondary">本轮提交人：{actorName(issue.review_submitted_by)}；复查人：{actorName(issue.reviewed_by)}</Typography>
              <Stack direction="row" gap={1} flexWrap="wrap">{issue.capture_record_id && canManage && <Button size="small" onClick={() => go(`/dashboard?queue=my-records&record_id=${encodeURIComponent(issue.capture_record_id!)}`)}>来源文字填报</Button>}{issue.daily_log_id && <Button size="small" onClick={() => go(`/daily-logs/${encodeURIComponent(issue.daily_log_id!)}`)}>来源日报</Button>}{(['discovery', 'rectification', 'review'] as const).map((phase, index) => {
                const id = issue[`${phase}_image_id`]; return id && <Button key={phase} size="small" onClick={() => go(`/images?focus=${encodeURIComponent(id)}`)}>{['发现影像', '整改影像', '复查影像'][index]}</Button>
              })}{issue.linked_warning_ids?.map(id => <Button key={id} size="small" onClick={() => go(`/project-control/warnings?warning_id=${encodeURIComponent(id)}`)}>关联预警</Button>)}</Stack>
            </Paper>
            {decision && <Paper variant="outlined" sx={{ p: 1.5 }}><Typography variant="subtitle2" sx={{ mb: 1 }}>原处置决定与实施复查</Typography><MeasureDecisionDetail decision={decision} showIssueLink={false} effectReturnTo={effectReturnTo} effectNavigationDisabled={loading || !!busy || !associationReady} /></Paper>}
            <Paper variant="outlined" sx={{ p: 1.5 }}><Typography variant="subtitle2">逐轮处理记录</Typography>{history.length ? history.map(event => <Box key={event.id} sx={{ mt: 1, borderLeft: '2px solid #DCE5EF', pl: 1.25 }}>
              <Typography variant="body2">{historyLabels[event.action] || event.action} · {event.detail.actor_name || event.actor_id || '未记录办理人'}</Typography>
              <Typography variant="caption" color="text.secondary">{event.legacy ? '历史记录，轮次或签名资料不完整' : `第 ${event.detail.round} 轮 · 版本 ${event.detail.version}`} · {event.created_at?.slice(0, 16).replace('T', ' ') || '未记录时间'}</Typography>
              {(event.detail.reason || event.detail.legacy_note) && <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{event.detail.reason || event.detail.legacy_note}</Typography>}
              {(() => {
                const snapshot = ['return', 'return_review', 'reopen'].includes(event.action) ? event.detail.before : event.detail.after
                return snapshot && <Stack direction="row" gap={0.5} flexWrap="wrap">{(['discovery_image_id', 'rectification_image_id', 'review_image_id'] as const).map((field, index) => {
                  const id = snapshot[field]
                  return typeof id === 'string' && id && <Button key={field} size="small" onClick={() => go(`/images?focus=${encodeURIComponent(id)}`)}>留存{['发现影像', '整改影像', '复查影像'][index]}</Button>
                })}</Stack>
              })()}
            </Box>) : <Typography variant="body2">暂无历史记录</Typography>}</Paper>
          </Stack>
          <Stack spacing={1.5} sx={{ minWidth: 0 }} component="fieldset" disabled={!associationReady} style={{ border: 0, padding: 0, margin: 0 }}>
            {['open', 'dispatched', 'rectifying'].includes(issue.status) && canRectify && <>
              <ConstructionTaskPicker {...taskRead} value={draft.task} workpointId={issue.workpoint_id || ''} workpointLabels={workpointLabels} readOnly={!!decision} disabled={!!busy || loading || !associationReady} allowClear={!issue.work_task_id} onChange={task => { setTaskEdited(true); setDraft(value => ({ ...value, task: task?.id || '', taskWorkpoint: task?.workpoint_id || issue.workpoint_id || '' })) }} />
              {canManage && <TextField select fullWidth size="small" label="整改责任人" SelectProps={{ inputProps: { 'aria-label': '整改责任人' } }} value={draft.owner} onChange={e => change('owner', e.target.value)} disabled={!!busy}><MenuItem value="">请选择责任人</MenuItem>{draft.owner && !owners.some(owner => owner.id === draft.owner) && <MenuItem value={draft.owner}>已指派 · {draft.owner}</MenuItem>}{owners.map(owner => <MenuItem key={owner.id} value={owner.id}>{owner.name}</MenuItem>)}</TextField>}
              <TextField fullWidth size="small" label="责任单位" value={draft.responsibility} onChange={e => change('responsibility', e.target.value)} disabled={!!busy} />
              <TextField fullWidth size="small" type="date" label="整改期限" value={draft.deadline} InputLabelProps={{ shrink: true }} onChange={e => change('deadline', e.target.value)} disabled={!!busy} />
              <TextField fullWidth size="small" label="整改要求" multiline minRows={2} value={draft.measures} onChange={e => change('measures', e.target.value)} disabled={!!busy || !!decision} helperText={decision ? '原决定措施已留存；需要调整时新增决定，原记录保留。' : undefined} />
              <EvidencePicker label="发现影像（可选）" value={draft.discovery} onChange={id => change('discovery', id)} workpointId={issue.workpoint_id} disabled={!!busy || !associationReady} />
              <Button size="small" onClick={() => run('edit')} disabled={!!busy || loading || !associationReady}>保存要求与责任</Button>
            </>}
            {issue.status === 'rectifying' && canRectify && <><TextField fullWidth multiline minRows={3} label="整改说明" value={draft.note} onChange={e => change('note', e.target.value)} disabled={!!busy} /><EvidencePicker label="整改影像（可选）" value={draft.image} onChange={id => change('image', id)} workpointId={issue.workpoint_id} disabled={!!busy || !associationReady} /></>}
            {issue.status === 'resolved' && <>
              {!independent && <Alert severity="info">责任人和本轮提交人不得复查、销项或退回自己的处置。</Alert>}
              {!issue.review_submitted_by && <Alert severity="warning">本轮缺少真实提交人，需由独立复查人退回重新提交，不能补签销项。</Alert>}
              {canManage && independent && <><TextField fullWidth multiline minRows={3} label="复查结论" value={draft.note} onChange={e => change('note', e.target.value)} disabled={!!busy} /><EvidencePicker label="复查影像（可选）" value={draft.image} onChange={id => change('image', id)} workpointId={issue.workpoint_id} disabled={!!busy || !associationReady} /></>}
              {decision && canManage && independent && <Stack spacing={1.5} data-testid="measure-review-input">
                <Alert severity="info">记录基线之后的观察区间，再独立核对批准净量。资源、作业日和费用为岗位复查输入；未知请留空，销项不等于改善证明。</Alert>
                <TextField select fullWidth size="small" label="实施复查判断" value={observation.assessment} disabled={!!busy} SelectProps={{ SelectDisplayProps: { 'aria-label': '实施复查判断', 'aria-labelledby': undefined } }} onChange={e => setObservation(current => ({ ...current, assessment: e.target.value as DecisionReviewInput['assessment'] }))}><MenuItem value="insufficient_evidence">证据不足</MenuItem><MenuItem value="not_improved">未改善</MenuItem><MenuItem value="observed_improvement">发现同口径改善差异</MenuItem></TextField>
                {(['start', 'end'] as const).map(field => <TextField key={field} fullWidth size="small" type="date" label={field === 'start' ? '复查观察开始' : '复查观察结束'} value={observation[field]} InputLabelProps={{ shrink: true }} disabled={!!busy} onChange={e => setObservation(current => ({ ...current, [field]: e.target.value }))} />)}
                <TextField fullWidth size="small" label="复查已知事实截至（UTC）" value={observation.cutoff} placeholder="2026-10-02T12:00:00Z" helperText="明确填写含Z或时区偏移的时间" disabled={!!busy} onChange={e => setObservation(current => ({ ...current, cutoff: e.target.value }))} />
                <TextField select fullWidth size="small" label="实际费用范围" value={observation.costScope} disabled={!!busy} SelectProps={{ SelectDisplayProps: { 'aria-label': '实际费用范围', 'aria-labelledby': undefined } }} onChange={e => setObservation(current => ({ ...current, costScope: e.target.value as DecisionReviewInput['cost_scope'] }))} helperText="只有同原方案范围的增量费用可作费用差额；总费用与范围待核保留原额，不作差额。"><MenuItem value="unspecified">范围待核</MenuItem><MenuItem value="incremental_same_basis">同原方案范围的增量费用</MenuItem><MenuItem value="total_cost">观察区间总费用</MenuItem></TextField>
                {(['production', 'preparation', 'cost', 'currency', 'resources', 'basis'] as const).map(field => <TextField key={field} fullWidth size="small" label={{ production: '实际生产作业日', preparation: '实际准备作业日', cost: observationCostLabel, currency: '实际费用币种', resources: '实际岗位与资源', basis: '作业日与费用测量依据' }[field]} value={observation[field]} multiline={field === 'resources' || field === 'basis'} minRows={field === 'resources' || field === 'basis' ? 2 : 1} disabled={!!busy} inputProps={['production', 'preparation', 'cost'].includes(field) ? { inputMode: 'decimal' } : undefined} onChange={e => setObservation(current => ({ ...current, [field]: field === 'currency' ? e.target.value.toUpperCase() : e.target.value }))} />)}
              </Stack>}
            </>}
            {canManage && <TextField fullWidth multiline minRows={2} label="退回、重开或作废原因" value={draft.reason} onChange={e => change('reason', e.target.value)} disabled={!!busy} />}
            {actions.map(action => <Button key={action} variant={['dispatch', 'start', 'submit_review', 'close', 'reopen'].includes(action) ? 'contained' : 'outlined'}
              disabled={!!busy || loading || !associationReady || (['close', 'return_review'].includes(action) && !independent) || (action === 'close' && !issue.review_submitted_by)} onClick={() => run(action)}>{busy === action ? '处理中…' : actionLabels[action]}</Button>)}
            {canManage && issue.status === 'open' && !issue.linked_warning_ids?.length && !decision && <Button size="small" color="error" disabled={!!busy || !associationReady} onClick={() => setConfirmDelete(true)}>删除未进入流程的问题</Button>}
          </Stack>
        </Box>
      </>}
    </DialogContent><DialogActions><ReturnToContext label="返回来源工作区" disabled={!!busy} /><Button onClick={close} disabled={!!busy}>返回清单</Button></DialogActions>
    <Dialog open={confirmDelete} onClose={busy ? undefined : () => setConfirmDelete(false)}><DialogTitle>删除问题</DialogTitle><DialogContent>仅未进入流程且未关联预警的问题可删除。</DialogContent><Divider /><DialogActions><Button disabled={!!busy} onClick={() => setConfirmDelete(false)}>取消</Button><Button color="error" disabled={!!busy || !associationReady || !!decision} onClick={remove}>确认删除</Button></DialogActions></Dialog>
  </Dialog>
}
