import { useCallback, useEffect, useRef, useState } from 'react'
import { Accordion, AccordionDetails, AccordionSummary, Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Stack, TextField, Typography } from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { issuesApi, type IssueOwner } from '../../api/issues'
import { measureDecisionsApi, type DecisionContext, type DecisionCreateInput, type MeasureDecision } from '../../api/measureDecisions'
import { closureError, useClosureContext } from '../issue-warning/closureContext'
import EvidencePicker from '../issue-warning/EvidencePicker'
import MeasuresComparisonPanel, { type ComparisonSelection } from './MeasuresComparisonPanel'
import MeasureDecisionDetail from './MeasureDecisionDetail'
import { useSearchParams } from 'react-router-dom'

const utc = (value: string) => /(?:Z|[+-]\d{2}:\d{2})$/i.test(value) ? value : /^\d{4}-\d{2}-\d{2}$/.test(value) ? `${value}T23:59:59Z` : `${value}Z`
const sameInstant = (a: string, b: string) => Number.isFinite(Date.parse(utc(a))) && Date.parse(utc(a)) === Date.parse(utc(b))
const safeHash = (value: string) => /^[a-f0-9]{64}$/.test(value)
const initialForm = () => ({ title: '', owner: '', responsibility: '', deadline: '', image: '', reason: '', goal: '', quantityNote: '' })

/** Fixed task assumptions → append-only decision → existing responsibility workflow. */
export default function MeasureDecisionWorkspace({ projectId, importId, taskId, asOf, factCutoff, workTaskName, canRegister, onBusyChange }: {
  projectId: string; importId: string; taskId: string; asOf: string; factCutoff: string; workTaskName: string; canRegister: boolean; onBusyChange?: (busy: boolean) => void
}) {
  const { key, projectId: currentProjectId, isCurrent } = useClosureContext()
  const [params] = useSearchParams()
  const scope = `${key}:${projectId}:${importId}:${taskId}:${asOf}:${factCutoff}`
  const historyScope = `${key}:${projectId}:${importId}:${taskId}`
  const [expanded, setExpanded] = useState<{ scope: string; id: string } | null>(null)
  const expandedId = expanded?.scope === historyScope ? expanded.id : params.get('focus_decision_id') || ''
  const live = useRef(scope); live.current = scope
  const liveHistory = useRef(historyScope); liveHistory.current = historyScope
  const [context, setContext] = useState<{ scope: string; data: DecisionContext } | null>(null)
  const [contextError, setContextError] = useState(''), [contextBusy, setContextBusy] = useState(false)
  const [taskChoice, setTaskChoice] = useState(''), [selection, setSelection] = useState<ComparisonSelection | null>(null)
  const [form, setForm] = useState(initialForm), [owners, setOwners] = useState<IssueOwner[]>([])
  const [ownerError, setOwnerError] = useState(''), [ownerBusy, setOwnerBusy] = useState(false)
  const [saved, setSaved] = useState<{ scope: string; data: MeasureDecision[] } | null>(null)
  const [listError, setListError] = useState(''), [listBusy, setListBusy] = useState(false), [error, setError] = useState(''), [busy, setBusy] = useState(false)
  const contextSeq = useRef(0), listSeq = useRef(0), ownerSeq = useRef(0), lock = useRef(false)
  const attempt = useRef<{ body: string; id: string } | null>(null)
  const valid = context?.scope === scope && currentProjectId === projectId && isCurrent(key) ? context.data : null
  const chosen = valid?.task_options.find(task => task.id === taskChoice)
  const precisionGaps = chosen?.precision_gaps || (Array.isArray(chosen?.configuration?.precision_gaps) ? chosen.configuration.precision_gaps.filter((gap): gap is string => typeof gap === 'string') : [])
  const validateDetail = useCallback((row: MeasureDecision) => !!row?.id && row.project_id === projectId && row.import_id === importId && row.p6_task_id === taskId && row.issue?.project_id === projectId && row.issue.id === row.issue_id && row.issue.work_task_id === row.work_task_id && row.comparison_snapshot?.version === 'measure_comparison_v1' && safeHash(row.context_sha256) && Array.isArray(row.reviews), [projectId, importId, taskId])
  const readContext = useCallback(async () => {
    const seq = ++contextSeq.current, captured = scope
    if (currentProjectId !== projectId || !isCurrent(key)) return
    setContextBusy(true); setContextError(''); setContext(null)
    try {
      const response = await measureDecisionsApi.context({ project_id: projectId, import_id: importId, p6_task_id: taskId, as_of: asOf, fact_cutoff: utc(factCutoff) })
      if (seq !== contextSeq.current || live.current !== captured || !isCurrent(key)) return
      const value = response.data
      if (!value || value.project_id !== projectId || value.import_id !== importId || value.p6_task_id !== taskId || value.as_of !== asOf || !sameInstant(value.fact_cutoff, factCutoff) || !safeHash(value.context_sha256) || !Array.isArray(value.task_options) || new Set(value.task_options.map(task => task.id)).size !== value.task_options.length) throw new Error('任务依据与当前计划、作业或截点不一致，请重新读取')
      setContext({ scope: captured, data: value })
    } catch (reason) { if (seq === contextSeq.current && live.current === captured && isCurrent(key)) setContextError(closureError(reason, '任务依据读取失败')) }
    finally { if (seq === contextSeq.current && live.current === captured && isCurrent(key)) setContextBusy(false) }
  }, [scope, currentProjectId, projectId, importId, taskId, asOf, factCutoff, key, isCurrent])
  const readList = useCallback(async () => {
    const seq = ++listSeq.current, captured = historyScope
    if (currentProjectId !== projectId || !isCurrent(key)) return
    setListBusy(true); setListError(''); setSaved(null)
    try {
      const response = await measureDecisionsApi.list({ project_id: projectId, import_id: importId, p6_task_id: taskId })
      if (seq !== listSeq.current || liveHistory.current !== captured || !isCurrent(key)) return
      if (!Array.isArray(response.data) || !response.data.every(validateDetail)) throw new Error('已存决定不属于当前项目、计划或作业，请重新读取')
      setSaved({ scope: captured, data: response.data })
    } catch (reason) { if (seq === listSeq.current && liveHistory.current === captured && isCurrent(key)) setListError(closureError(reason, '已存决定读取失败')) }
    finally { if (seq === listSeq.current && liveHistory.current === captured && isCurrent(key)) setListBusy(false) }
  }, [historyScope, currentProjectId, projectId, importId, taskId, key, isCurrent, validateDetail])
  const readOwners = useCallback(async () => {
    const seq = ++ownerSeq.current, captured = scope
    if (!canRegister || currentProjectId !== projectId || !isCurrent(key)) return
    setOwnerBusy(true); setOwnerError('')
    try {
      const response = await issuesApi.owners(projectId)
      if (seq !== ownerSeq.current || live.current !== captured || !isCurrent(key)) return
      if (!Array.isArray(response.data) || response.data.some(owner => !owner.id || !owner.name) || new Set(response.data.map(owner => owner.id)).size !== response.data.length) throw new Error('本项目责任人名单无效，请重新读取')
      setOwners(response.data)
    } catch (reason) { if (seq === ownerSeq.current && live.current === captured && isCurrent(key)) setOwnerError(closureError(reason, '责任人读取失败')) }
    finally { if (seq === ownerSeq.current && live.current === captured && isCurrent(key)) setOwnerBusy(false) }
  }, [scope, key, projectId, currentProjectId, canRegister, isCurrent])
  useEffect(() => { void readContext(); return () => { contextSeq.current++ } }, [readContext])
  useEffect(() => { void readList(); return () => { listSeq.current++ } }, [readList])
  useEffect(() => {
    setTaskChoice(''); setSelection(null); setForm(initialForm()); setError(''); attempt.current = null
  }, [scope])
  useEffect(() => { setOwners([]); void readOwners(); return () => { ownerSeq.current++ } }, [readOwners])
  useEffect(() => () => onBusyChange?.(false), [onBusyChange])
  const save = async () => {
    if (!valid || !chosen || !selection || !canRegister || lock.current || contextBusy || ownerBusy || ownerError || !isCurrent(key)) return
    if (!form.title.trim() || !form.owner || !owners.some(owner => owner.id === form.owner) || !form.responsibility.trim() || !form.reason.trim() || !form.goal.trim() || (selection.quantityBasis === 'manual_assumption' && !form.quantityNote.trim())) { setError('请明确本项目责任人、责任单位、选择理由与复查目标；人工剩余量还需填写数量依据。'); return }
    const captured = scope
    const input: Omit<DecisionCreateInput, 'request_id'> = { project_id: projectId, import_id: importId, p6_task_id: taskId, work_task_id: chosen.id, as_of: asOf, fact_cutoff: utc(valid.fact_cutoff), expected_context_sha256: valid.context_sha256,
      comparison: selection.comparison, selected_option_id: selection.selectedOptionId, quantity_basis: selection.quantityBasis, quantity_note: selection.quantityBasis === 'manual_assumption' ? form.quantityNote.trim() : null, selection_reason: form.reason.trim(), review_goal: form.goal.trim(),
      issue: { title: form.title.trim(), risk_level: valid.risk.severity === 'critical' ? 'critical' : 'high', owner_id: form.owner, responsibility: form.responsibility.trim(), deadline: form.deadline || null, discovery_image_id: form.image || null, control_measures: `${selection.comparison.measures.find(option => option.id === selection.selectedOptionId)?.name || '处置方案'}；选择理由：${form.reason.trim()}；复查目标：${form.goal.trim()}` } }
    const body = JSON.stringify(input)
    if (!attempt.current || attempt.current.body !== body) attempt.current = { body, id: crypto.randomUUID() }
    lock.current = true; setBusy(true); setError(''); onBusyChange?.(true)
    try {
      const response = await measureDecisionsApi.create({ ...input, request_id: attempt.current.id })
      if (live.current !== captured || !isCurrent(key)) return
      if (!validateDetail(response.data) || response.data.work_task_id !== chosen.id || response.data.context_sha256 !== valid.context_sha256 || response.data.request_id !== attempt.current.id) throw new Error('保存回包与当前决定不一致，请刷新已存决定核对，勿重复创建')
      setSelection(null); setForm(initialForm()); attempt.current = null
      await readList()
    } catch (reason) { if (live.current === captured && isCurrent(key)) setError(closureError(reason, '决定保存失败')) }
    finally { lock.current = false; if (live.current === captured && isCurrent(key)) { setBusy(false); onBusyChange?.(false) } }
  }
  const rows = saved?.scope === historyScope && isCurrent(key) ? saved.data : null
  return <Stack spacing={1.5} sx={{ minWidth: 0 }} data-testid="measure-decision-workspace">
    {ownerError && <Alert severity="error" action={<Button size="small" disabled={ownerBusy || busy} onClick={readOwners}>重读本项目责任人</Button>}>{ownerError}。责任人未核定，不能保存决定。</Alert>}
    <MeasuresComparisonPanel contextKey={`${scope}:${taskChoice}`} quantityUnit={chosen?.unit} remainingQuantity={chosen?.remaining_quantity} workTaskName={workTaskName} canRegister={canRegister} canSelect={!!chosen && !contextBusy} disabled={busy}
      beforeFields={<Stack spacing={1}>
        {contextError && <Alert severity="error" action={<Button size="small" disabled={contextBusy} onClick={readContext}>重读任务依据</Button>}>{contextError}</Alert>}
        <TextField select fullWidth size="small" label="关联施工任务" value={chosen?.id || ''} disabled={!valid || contextBusy || busy} SelectProps={{ SelectDisplayProps: { 'aria-label': '关联施工任务', 'aria-labelledby': undefined } }} onChange={event => { setTaskChoice(event.target.value); setSelection(null); setForm(initialForm()); setError(''); attempt.current = null }}>
          <MenuItem value="">请明确选择施工任务</MenuItem>{valid?.task_options.map(task => <MenuItem key={task.id} value={task.id}>{[task.code, task.name].filter(Boolean).join(' · ')} · {task.unit || '单位未知'}</MenuItem>)}
        </TextField>
        <Typography variant="caption" color="text.secondary">{contextBusy ? '正在核对固定截点的有效任务…' : valid?.task_options.length ? '只列该截点有效的确认映射；即使仅一项也由你明确选择。' : '该截点没有可办理的确认任务，请先核对任务映射。'}</Typography>
        {chosen && <Typography variant="body2">所选任务：{chosen.name} · {{ real_capture: '实地采集', demo: '演示资料', synthetic: '合成资料', legacy_unknown: '历史来源未核定' }[chosen.source_kind] || '来源未核定'} · 剩余 {chosen.remaining_quantity ?? '未取得'} {chosen.unit || '单位未知'}。不足时请明确填写人工假设。</Typography>}
        {!!precisionGaps.length && <Alert severity="warning">{precisionGaps.join('；')}。原数量未取得时不能补用当前数；请明确记录人工假设依据。</Alert>}
      </Stack>} onSelect={value => { if (!chosen || !isCurrent(key)) return; setSelection(value); setForm({ ...initialForm(), title: `${chosen.name}：${value.comparison.measures.find(option => option.id === value.selectedOptionId)?.name || '处置决定'}` }); setError(''); attempt.current = null }} />
    <Stack direction="row" gap={1} justifyContent="space-between" alignItems="center"><Typography variant="subtitle2">该作业已存决定</Typography><Button size="small" disabled={listBusy || busy} onClick={readList}>刷新已存决定</Button></Stack>
    {listError && <Alert severity="error">{listError}。读取失败不能当作没有决定。</Alert>}
    {!listBusy && rows && expandedId && !rows.some(row => row.id === expandedId) && <Alert severity="info">来源处置决定未在当前项目、计划和作业下取得，请核对来源；未打开其他决定替代。</Alert>}
    {listBusy ? <Typography variant="body2">正在回读决定与办理状态…</Typography> : rows && !rows.length ? <Typography variant="body2" color="text.secondary">尚未保存处置决定。</Typography> : rows?.map(row => <Accordion key={row.id} expanded={expandedId === row.id} onChange={(_, open) => setExpanded({ scope: historyScope, id: open ? row.id : '' })} disableGutters elevation={0} sx={{ border: '1px solid #E2E8F0', '&:before': { display: 'none' } }}><AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>{row.comparison_snapshot.results.find(option => option.option_id === row.selected_option_id)?.name || '处置决定'} · {row.as_of} · {row.issue.status === 'closed' ? '已销项' : '办理中'}</Typography></AccordionSummary><AccordionDetails><MeasureDecisionDetail decision={row} effectNavigationDisabled={busy} /></AccordionDetails></Accordion>)}
    <Dialog open={!!selection && !!chosen} fullWidth maxWidth="sm" onClose={busy ? undefined : () => setSelection(null)} data-testid="measure-decision-create">
      <DialogTitle>保存处置决定与责任事项</DialogTitle><DialogContent dividers sx={{ overflowWrap: 'anywhere' }}>
        <Stack spacing={1.5} sx={{ pt: .5 }}>{error && <Alert severity="error">{error}</Alert>}
          <Alert severity="info">保存全部备选和原假设，建立独立责任事项。正式计算以保存后的结果为准；后续独立复查不自动认定改善。</Alert>
          <Typography variant="body2">关联任务：{chosen?.name}；选择：{selection?.comparison.measures.find(option => option.id === selection.selectedOptionId)?.name}</Typography>
          {selection?.quantityBasis === 'manual_assumption' && <TextField fullWidth multiline minRows={2} label="剩余量人工假设依据" value={form.quantityNote} disabled={busy} onChange={event => setForm(current => ({ ...current, quantityNote: event.target.value }))} />}
          {(['title', 'responsibility', 'reason', 'goal'] as const).map(field => <TextField key={field} fullWidth size="small" label={{ title: '责任事项名称', responsibility: '责任单位', reason: '选择理由', goal: '实施后复查目标' }[field]} value={form[field]} multiline={field === 'reason' || field === 'goal'} minRows={field === 'reason' || field === 'goal' ? 2 : 1} disabled={busy} onChange={event => setForm(current => ({ ...current, [field]: event.target.value }))} />)}
          {ownerError && <Alert severity="error" action={<Button size="small" disabled={ownerBusy || busy} onClick={readOwners}>重读本项目责任人</Button>}>{ownerError}。已填输入保留，请重新核对责任人。</Alert>}
          <TextField select fullWidth size="small" label="决定责任人" value={form.owner} disabled={busy || ownerBusy || !!ownerError} helperText={ownerBusy ? '正在核对本项目责任人…' : !owners.length && !ownerError ? '本项目暂无可用责任人，请核对项目成员。' : undefined} SelectProps={{ SelectDisplayProps: { 'aria-label': '决定责任人', 'aria-labelledby': undefined } }} onChange={event => setForm(current => ({ ...current, owner: event.target.value }))}><MenuItem value="">请选择本项目责任人</MenuItem>{owners.map(owner => <MenuItem key={owner.id} value={owner.id}>{owner.name}</MenuItem>)}</TextField>
          {!ownerError && <Button size="small" disabled={ownerBusy || busy} onClick={readOwners}>重读本项目责任人</Button>}
          <TextField fullWidth size="small" type="date" label="决定办理期限" value={form.deadline} InputLabelProps={{ shrink: true }} disabled={busy} onChange={event => setForm(current => ({ ...current, deadline: event.target.value }))} />
          <EvidencePicker label="决定发现影像" value={form.image} onChange={id => setForm(current => ({ ...current, image: id }))} workpointId={chosen?.workpoint_id} disabled={busy} />
          <Button size="small" disabled={contextBusy || busy} onClick={readContext}>刷新任务依据</Button>
        </Stack>
      </DialogContent><DialogActions><Button disabled={busy} onClick={() => setSelection(null)}>取消</Button><Button variant="contained" disabled={busy || contextBusy || ownerBusy || !!ownerError || !valid || !chosen} onClick={save}>{busy ? '保存中…' : '确认保存决定'}</Button></DialogActions>
    </Dialog>
  </Stack>
}
