import { useCallback, useEffect, useRef, useState } from 'react'
import { Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Paper, Stack, TextField, Typography } from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { useLocation, useNavigate } from 'react-router-dom'
import { warningsApi, type WarningAction, type WarningItem } from '../../api/warnings'
import { issuesApi, type IssueOwner } from '../../api/issues'
import { actionMeta, actionRequiresNote, allowedWarningActions, blockedActions, canAct, canManageWarnings } from '../../utils/warningDesk'
import { WARNING_STATUS_LABELS } from '../../utils/constants'
import WarningIssueLink from './WarningIssueLink'
import { closureError, useClosureContext } from './closureContext'
import { warningEvidenceLink, warningRiskLink } from '../../utils/warningRiskLink'
import ReturnToContext from '../common/ReturnToContext'
import { withReturnContext } from '../../utils/returnContext'
import { useClosureNavigation } from './useClosureNavigation'

export default function WarningClosureDialog({ warningId, onClose, onChanged }: { warningId: string; onClose: () => void; onChanged: () => void }) {
  const { key, projectId, user, isCurrent } = useClosureContext()
  const navigate = useNavigate()
  const location = useLocation()
  const [warning, setWarning] = useState<WarningItem | null>(null)
  const [note, setNote] = useState('')
  const [ownerId, setOwnerId] = useState('')
  const [dueDate, setDueDate] = useState('')
  const [savedDraft, setSavedDraft] = useState({ ownerId: '', dueDate: '' })
  const [linkState, setLinkState] = useState({ dirty: false, busy: false })
  const [owners, setOwners] = useState<IssueOwner[]>([])
  const [busy, setBusy] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const initialized = useRef(false)
  const request = useRef(0)
  const canManage = canManageWarnings(user?.role)
  const operating = !!busy || linkState.busy
  const dirty = linkState.dirty || !!note || JSON.stringify({ ownerId, dueDate }) !== JSON.stringify(savedDraft)
  const requestNavigation = useClosureNavigation(dirty, operating)
  const close = () => requestNavigation(onClose)
  const returnParams = new URLSearchParams(location.search)
  returnParams.set('warning_id', warningId)
  if (projectId) returnParams.set('project_id', projectId)
  const returnTo = `${location.pathname}?${returnParams}`
  const go = (target: string) => requestNavigation(() => navigate(withReturnContext(target, returnTo)))
  const load = useCallback(async () => {
    const seq = ++request.current
    if (!projectId || !isCurrent(key)) return
    setLoading(true)
    try {
      const res = await warningsApi.get(warningId, projectId)
      if (!isCurrent(key) || seq !== request.current) return
      if (res.data.project_id !== projectId || res.data.id !== warningId) throw new Error('该预警不属于当前项目或事项')
      setWarning(res.data); setError('')
      if (!initialized.current) { setOwnerId(res.data.owner_id || ''); setDueDate(res.data.due_date?.slice(0, 10) || ''); setSavedDraft({ ownerId: res.data.owner_id || '', dueDate: res.data.due_date?.slice(0, 10) || '' }); initialized.current = true }
    } catch (e) { if (isCurrent(key) && seq === request.current) { setWarning(null); setError(closureError(e, '预警详情加载失败')) } }
    finally { if (isCurrent(key) && seq === request.current) setLoading(false) }
  }, [key, projectId, warningId, isCurrent])
  useEffect(() => { void load(); return () => { request.current += 1 } }, [load])
  useEffect(() => {
    let active = true
    if (projectId && canManage) issuesApi.owners(projectId).then(res => { if (active && isCurrent(key)) setOwners(res.data || []) }).catch(e => { if (active && isCurrent(key)) setError(closureError(e, '责任人加载失败')) })
    return () => { active = false }
  }, [key, projectId, canManage, isCurrent])
  const run = async (action: WarningAction) => {
    if (!warning || !projectId || operating || loading || !isCurrent(key) || !Number.isInteger(warning.version)) return
    if (!canAct(warning, action, user?.id || null, user?.role)) return
    if (actionRequiresNote(action) && !note.trim()) { setError('请填写本次处置、复查或退回原因。'); return }
    setBusy(action); setError('')
    try {
      await warningsApi.transition(warning.id, projectId, { action, expected_version: warning.version, note: note.trim() || undefined,
        ...(ownerId && ['open', 'acknowledged', 'in_progress'].includes(warning.status) ? { owner_id: ownerId, owner_name: owners.find(owner => owner.id === ownerId)?.name } : {}),
        due_date: dueDate ? `${dueDate}T23:59:59` : undefined })
      if (!isCurrent(key)) return
      setNote(''); setSavedDraft({ ownerId, dueDate }); onChanged(); void load()
    } catch (e) { if (isCurrent(key)) setError(closureError(e, '预警状态更新失败')) }
    finally { if (isCurrent(key)) setBusy('') }
  }
  const blocked = warning ? blockedActions(warning, user?.id || null, user?.role) : []
  const linked = async () => { await load(); if (isCurrent(key)) onChanged() }
  const riskLink = warning ? warningRiskLink(warning.evidence_refs, warning.plan_version, warning) : null
  const evidenceLink = warning ? warningEvidenceLink(warning.evidence_refs, warning.plan_version, warning) : null
  return <Dialog open fullWidth maxWidth="md" onClose={operating ? undefined : close} data-testid="warning-closure-dialog">
    <DialogTitle>预警详情</DialogTitle><DialogContent dividers sx={{ overflowWrap: 'anywhere' }}>
      {error && <Alert severity="error" sx={{ mb: 1.5 }}>{error}</Alert>}<Button size="small" onClick={load} disabled={loading || operating}>刷新最新版本</Button>
      {loading && <Typography variant="body2">加载中…</Typography>}
      {warning && <><Typography variant="h6" sx={{ mt: 1 }}>{warning.title}</Typography><Stack direction="row" flexWrap="wrap" gap={1} sx={{ my: 1 }}><Chip size="small" label={WARNING_STATUS_LABELS[warning.status]} /><Typography variant="body2">第 {warning.round} 轮 · 版本 {warning.version}</Typography></Stack>
        <Box sx={{ display: 'grid', gridTemplateColumns: { xs: 'minmax(0, 1fr)', md: 'minmax(0, 1fr) minmax(0, 330px)' }, gap: 2 }}>
          <Stack spacing={1.5} sx={{ minWidth: 0 }}><Paper variant="outlined" sx={{ p: 1.5 }}><Typography variant="subtitle2">偏差与依据</Typography><Typography variant="body2" sx={{ my: 1, whiteSpace: 'pre-wrap' }}>{warning.detail || '暂无补充说明'}</Typography><Alert severity={warning.evidence_sufficient ? 'info' : 'warning'}>{warning.evidence_label}{!warning.evidence_sufficient ? '：先补齐资料，再判断是否实际落后。' : ''}</Alert>
            <Accordion disableGutters elevation={0} sx={{ '&:before': { display: 'none' } }}><AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="caption">规则版本与计算口径</Typography></AccordionSummary><AccordionDetails><Typography variant="caption" color="text.secondary" component="div">{warning.rule_code}@{warning.rule_version}<br />计划版本：{warning.plan_version || '未记录'}<br />计划内部任务：{typeof warning.evidence_refs?.p6_task_id === 'string' ? warning.evidence_refs.p6_task_id : '旧记录未注明'}<br />截至：{warning.as_of || '未记录'}<br />实绩截点：{warning.fact_cutoff || '未记录'}</Typography></AccordionDetails></Accordion>
            <Button size="small" disabled={!riskLink} onClick={() => riskLink && go(riskLink)}>查看关键节点研判与处置方案</Button><Button size="small" disabled={!evidenceLink} onClick={() => evidenceLink && go(evidenceLink)}>查看实绩与证据</Button>
            {!riskLink && <Typography variant="caption" component="p">原计划版本、任务或统计截点缺失/冲突，暂不能按原口径回查；未改用最新计划。</Typography>}
            {riskLink && !evidenceLink && <Typography variant="caption" component="p">未保存明确的施工任务引用，请先核对计划关联；未扩大为整个分项的实绩。</Typography>}
          </Paper><Paper variant="outlined" sx={{ p: 1.5 }}><Typography variant="subtitle2">处置经过</Typography>{warning.events?.length ? warning.events.map((event, index) => <Box key={`${event.round}:${index}`} sx={{ mt: 1, pl: 1.25, borderLeft: '2px solid #DCE5EF' }}><Typography variant="body2">{actionMeta(event.action).label} · {event.actor_name || event.actor_id || '未记录办理人'}</Typography><Typography variant="caption" color="text.secondary">第 {event.round} 轮 · {event.created_at?.slice(0, 16).replace('T', ' ') || '未记录时间'}</Typography>{event.note && <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{event.note}</Typography>}</Box>) : <Typography variant="body2">暂无处置记录</Typography>}</Paper></Stack>
          <Stack spacing={1.5} sx={{ minWidth: 0 }}>
            <WarningIssueLink key={warning.id} warning={warning} onChanged={linked} disabled={!!busy || loading} onDraftState={setLinkState} returnTo={returnTo}/>
            {!warning.linked_issue_id && <>
              <Typography variant="subtitle2">预警办理</Typography><Typography variant="body2">责任：{warning.owner_name || '未指派'} · 期限：{warning.due_date?.slice(0, 10) || '未设定'}</Typography>
              {!canManage && <Alert severity="info">当前角色可查看预警并登记整改；预警独立办理需要管理层权限。</Alert>}
              {canManage && <>{blocked.map(item => <Alert key={item.action} severity="info">{item.reason}</Alert>)}
                {['open', 'acknowledged', 'in_progress'].includes(warning.status) && <TextField select fullWidth size="small" label="预警跟进责任人" SelectProps={{ inputProps: { 'aria-label': '预警跟进责任人' } }} value={ownerId} onChange={e => setOwnerId(e.target.value)} disabled={operating}><MenuItem value="">保持未指派</MenuItem>{ownerId && !owners.some(owner => owner.id === ownerId) && <MenuItem value={ownerId}>已指派 · {ownerId}</MenuItem>}{owners.map(owner => <MenuItem key={owner.id} value={owner.id}>{owner.name}</MenuItem>)}</TextField>}
                <TextField fullWidth size="small" type="date" label="处理期限" value={dueDate} InputLabelProps={{ shrink: true }} onChange={e => setDueDate(e.target.value || warning.due_date?.slice(0, 10) || '')} disabled={operating} />
                <TextField fullWidth size="small" multiline minRows={3} label={warning.status === 'pending_review' ? '复查结论或退回原因' : '处置说明'} value={note} onChange={e => setNote(e.target.value)} disabled={operating} />
                {allowedWarningActions(warning).map(action => <Button key={action} variant={['close', 'submit_review', 'acknowledge', 'start'].includes(action) ? 'contained' : 'outlined'} disabled={operating || loading || !Number.isInteger(warning.version) || !canAct(warning, action, user?.id || null, user?.role)} onClick={() => run(action)}>{busy === action ? '处理中…' : actionMeta(action).label}</Button>)}
              </>}
            </>}
          </Stack>
        </Box>
      </>}
    </DialogContent><DialogActions><ReturnToContext label="返回来源工作区" disabled={operating} /><Button onClick={close} disabled={operating}>返回清单</Button></DialogActions>
  </Dialog>
}
