import React, { useCallback, useEffect, useRef, useState } from 'react'
import { Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Chip, CircularProgress, MenuItem, Paper, Stack, TextField, Typography } from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { effectsApi, type EffectMeasurement, type EffectMeasurementInput, type EffectParticipant, type EffectReviewInput, type EffectStudy, type EffectStudyInput, type EffectSummary } from '../../api/effects'
import { factLedgerApi, type ConstructionTask } from '../../api/factLedger'
import { getLiveToken } from '../../api/client'
import { useAuth } from '../../hooks/useAuth'
import { useProject } from '../../store/ProjectContext'
import StudyProtocolDialog, { purposeLabels, sourceLabels } from './StudyProtocolDialog'
import MeasurementDialog, { attemptLabels } from './MeasurementDialog'
import MeasurementReviewDialog, { qualityLabels } from './MeasurementReviewDialog'
import EffectCostAttachments, { type EffectWriteGate } from './EffectCostAttachments'
import type { SourceKind } from '../../types'
import ConfigurationReuseDialog from './ConfigurationReuseDialog'
import ConfigurationPhasesPanel from './ConfigurationPhasesPanel'
import { useUIContext } from '../../store/UIContext'
import EffectRecordsQueue from './EffectRecordsQueue'
import EffectCloseDialog from './EffectCloseDialog'
import { effectReviewLabels, effectReviewState } from '../../utils/effectRecordQueue'

const statusLabels = { draft: '协议草稿', frozen: '已冻结 · 可采集', closed: '已结束 · 只读' }
const numberText = (value: string | number | null | undefined, unit = '') => value === null || value === undefined ? '未知' : `${value}${unit}`
const reasons: Record<string, string> = {
  superseded_revision: '已有新修订，旧版本保留', attempt_refused: '拒答保留在完整队列', attempt_failed: '失败保留在完整队列', attempt_not_run: '未执行保留在完整队列',
  independent_accepted_quality_unknown: '独立通过结论缺失', measurement_basis_or_component_unknown: '工时阶段或实测依据不完整', source_declared_unverified: '来源仍为声明，尚未核验', actual_cost_not_certified: '费用尚未核验',
  exactly_one_manual_and_system_attempt_required: '需恰好一条人工与一条系统尝试', frozen_input_mismatch: '配对的资料摘要不一致', same_operator_learning_effect_observational: '同人重复操作，学习效应仅作观察',
  unsuccessful_attempt_kept_in_denominator: '配对含失败、拒答或未执行', independent_same_quality_review_unknown: '相同质量的独立复核未齐', frozen_order_or_learning_control_unknown: '独立顺序或学习效应控制未知',
  fallback_target_superseded_or_missing: '人工回退对应的系统尝试已修订或缺失', zero_manual_baseline_percentage_unknown: '人工基线为0，百分比未知', source_and_cost_evidence_declared_unverified: '来源与费用仍待证据核验',
}
const reasonText = (value: string) => reasons[value] || '尚未满足对照条件'
const errorMessage = (e: unknown) => {
  const value = e as { code?: number; message?: string; data?: { detail?: unknown } }
  if (value.code === 409) return '版本已变化，本次修改未覆盖。已重载当前研究；编辑内容仍保留，请关闭表单并重新打开后核对。'
  if (value.code === 403) return '当前身份没有该操作权限，请核对岗位和冻结的参与名单。'
  if (value.code === 503) return '效果采集服务尚未就绪，请联系管理员核对数据库版本。'
  if (typeof value.data?.detail === 'string') return value.data.detail
  return value.message || '操作失败，请重试'
}
type DialogState = { kind: 'study'; value: EffectStudy | null } | { kind: 'measurement'; study: EffectStudy; value: EffectMeasurement | null; initialPairId?: string } | { kind: 'review'; study: EffectStudy; value: EffectMeasurement } | { kind: 'close'; study: EffectStudy } | null
export interface EffectStudiesPanelProps {
  /** 可在受控费用凭证之后追加实际接通的操作。 */
  measurementExtra?: (study: EffectStudy, record: EffectMeasurement, busy: boolean, reload: () => Promise<void>) => React.ReactNode
  /** 日报/报告上下文仅预填表单，任务须在当前项目已加载选项中。 */
  initialPurpose?: EffectStudyInput['purpose']
  initialWorkTaskId?: string
  initialStudyId?: string
}
interface WorkspaceProps extends EffectStudiesPanelProps { projectId: string; token: string; userId: string; canWrite: boolean; canReview: boolean }
const EffectStudiesWorkspace: React.FC<WorkspaceProps> = ({ projectId, token, userId, canWrite, canReview, measurementExtra, initialPurpose, initialWorkTaskId, initialStudyId }) => {
  const { currentProject, projects, setCurrentProject } = useProject()
  const { requestNavigation } = useUIContext()
  const navigate = useNavigate()
  const [studies, setStudies] = useState<EffectStudy[]>([])
  const [participants, setParticipants] = useState<EffectParticipant[]>([])
  const [tasks, setTasks] = useState<ConstructionTask[]>([])
  const [selectedId, setSelectedId] = useState('')
  const [study, setStudy] = useState<EffectStudy | null>(null)
  const [records, setRecords] = useState<EffectMeasurement[]>([])
  const [summary, setSummary] = useState<EffectSummary | null>(null)
  const [loading, setLoading] = useState(true)
  const [writing, setWriting] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [referenceError, setReferenceError] = useState('')
  const [dialog, setDialog] = useState<DialogState>(null)
  const [reuseStudy, setReuseStudy] = useState<EffectStudy | null>(null)
  const [reuseTarget, setReuseTarget] = useState<{ projectId: string; studyId: string } | null>(null)
  const mounted = useRef(true)
  const sequence = useRef(0)
  const locked = useRef(false)
  const selectedRef = useRef(selectedId)
  selectedRef.current = selectedId
  const busy = loading || writing
  const isCurrent = useCallback(() => mounted.current && getLiveToken() === token && localStorage.getItem('token') === token, [token])
  const loadStudy = useCallback(async (id: string, request: number) => {
    setSelectedId(id)
    // Keep same-study cards mounted during CAS reload so independent review drafts survive.
    if (selectedRef.current !== id || !id) { setStudy(null); setRecords([]); setSummary(null) }
    if (!id) return
    const [detail, queue, result] = await Promise.all([effectsApi.getStudy(projectId, id), effectsApi.measurements(projectId, id), effectsApi.summary(projectId, id)])
    if (!isCurrent() || request !== sequence.current) return
    if (detail.data.project_id !== projectId || detail.data.id !== id || result.data.study.project_id !== projectId || result.data.study.id !== id || queue.data.some(row => row.project_id !== projectId || row.study_id !== id)) throw new Error('返回资料与当前项目不一致，已拒绝显示。')
    if (detail.data.version !== result.data.study.version || queue.data.some(row => row.study_version > detail.data.version)) throw Object.assign(new Error('读取期间研究发生变化，请刷新后再核对。'), { code: 409 })
    setStudy(detail.data); setRecords(queue.data); setSummary(result.data)
  }, [projectId, isCurrent])
  const refresh = useCallback(async (preferredId?: string) => {
    const request = ++sequence.current
    setLoading(true); setError('')
    try {
      const [list, people, taskList] = await Promise.allSettled([effectsApi.listStudies(projectId), effectsApi.participants(projectId), factLedgerApi.listTasks({ project_id: projectId, include_closed: true })])
      if (!isCurrent() || request !== sequence.current) return
      if (list.status === 'rejected') throw list.reason
      if (list.value.data.some(item => item.project_id !== projectId)) throw new Error('研究列表含其他项目资料，已拒绝显示。')
      const rows = [...list.value.data].sort((a, b) => b.created_at.localeCompare(a.created_at))
      setStudies(rows)
      if (people.status === 'fulfilled') setParticipants(people.value.data)
      else setParticipants([])
      if (taskList.status === 'fulfilled') setTasks(taskList.value.data.items.filter(item => item.project_id === projectId))
      else setTasks([])
      setReferenceError(people.status === 'rejected' || taskList.status === 'rejected' ? '参与人员或施工任务加载失败，创建与编辑暂不可用。请刷新后重试。' : '')
      const requested = preferredId ?? (selectedRef.current || initialStudyId || '')
      await loadStudy(rows.some(item => item.id === requested) ? requested : rows[0]?.id || '', request)
    } catch (e) {
      if (!isCurrent() || request !== sequence.current) return
      setError(errorMessage(e)); setStudy(null); setRecords([]); setSummary(null)
    } finally { if (isCurrent() && request === sequence.current) setLoading(false) }
  }, [projectId, isCurrent, loadStudy, initialStudyId])
  useEffect(() => { mounted.current = true; void refresh(); return () => { mounted.current = false; sequence.current += 1 } }, [refresh])
  const selectStudy = async (id: string) => {
    if (locked.current || busy) return
    const request = ++sequence.current
    setLoading(true); setError(''); setNotice('')
    try { await loadStudy(id, request) }
    catch (e) { if (isCurrent() && request === sequence.current) setError(errorMessage(e)) }
    finally { if (isCurrent() && request === sequence.current) setLoading(false) }
  }
  const mutate = async (operation: () => Promise<{ data: { id?: string } }>, message: string, preferredId?: string) => {
    if (locked.current || !isCurrent()) throw new Error('操作尚未完成，请稍候。')
    locked.current = true; setWriting(true); setError(''); setNotice('')
    try {
      const response = await operation()
      if (!isCurrent()) return
      setDialog(null); setNotice(message)
      await refresh(preferredId || (dialog?.kind === 'study' && !dialog.value ? response.data.id : selectedRef.current))
    } catch (e) {
      if (!isCurrent()) return
      const message = errorMessage(e)
      if ((e as { code?: number }).code === 409) await refresh(selectedRef.current)
      if (!isCurrent()) return
      setError(message)
      throw new Error(message)
    } finally { locked.current = false; if (isCurrent()) setWriting(false) }
  }
  const saveStudy = async (data: EffectStudyInput) => {
    if (dialog?.kind !== 'study') return
    const editing = dialog.value
    await mutate(() => {
      if (!editing) return effectsApi.createStudy(projectId, data)
      const { purpose: _purpose, source_kind: _sourceKind, ...editable } = data
      return effectsApi.updateStudy(projectId, editing.id, { ...editable, expected_version: editing.version })
    }, '研究协议草稿已保存。', editing?.id)
  }
  const saveMeasurement = async (data: EffectMeasurementInput) => {
    if (dialog?.kind !== 'measurement') return
    const target = dialog
    await mutate(() => target.value ? effectsApi.reviseMeasurement(projectId, target.study.id, target.value.id, { ...data, expected_measurement_sha256: target.value.measurement_sha256 }) : effectsApi.addMeasurement(projectId, target.study.id, data), target.value ? '新修订已保存，需重新独立复核。' : '实际尝试已保存，失败与未知值完整保留。', target.study.id)
  }
  const saveReview = async (data: EffectReviewInput) => {
    if (dialog?.kind !== 'review') return
    const target = dialog
    await mutate(() => effectsApi.reviewMeasurement(projectId, target.study.id, target.value.id, data), '已保存对该精确版本的独立复核。', target.study.id)
  }
  const exportStudy = async (format: 'json' | 'csv') => {
    if (!study || busy || locked.current) return
    locked.current = true; setWriting(true); setError('')
    try { await effectsApi.exportStudy(projectId, study.id, format, isCurrent) }
    catch (e) { if (isCurrent()) setError(errorMessage(e)) }
    finally { locked.current = false; if (isCurrent()) setWriting(false) }
  }
  const runAttachmentWrite: EffectWriteGate = async operation => {
    if (locked.current || !isCurrent()) throw new Error('其他操作尚未完成，请稍候。')
    locked.current = true; setWriting(true); setError(''); setNotice('')
    try {
      const response = await operation()
      if (isCurrent()) await refresh(selectedRef.current)
      return response
    } catch (e) {
      if (isCurrent()) {
        if ((e as { code?: number }).code === 409) await refresh(selectedRef.current)
        if (isCurrent()) setError(errorMessage(e))
      }
      throw e
    } finally { locked.current = false; if (isCurrent()) setWriting(false) }
  }
  const name = (id: string) => { const person = participants.find(item => item.id === id); return person ? person.full_name || person.username : '当前不可见人员' }
  const openForCapture = study?.status === 'frozen'
  const isParticipant = !!study?.participant_ids.includes(userId)
  const runAction = (action: Promise<void>) => { void action.catch(() => undefined) }
  return <Stack spacing={2} sx={{ minWidth: 0 }}>
    <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} justifyContent="space-between" alignItems={{ sm: 'center' }}>
      <Box><Typography variant="h6" sx={{ fontSize: 18 }}>使用研究</Typography><Typography variant="body2" color="text.secondary">按冻结协议记录实际使用、失败回退和独立复核，保留完整对照队列。</Typography></Box>
      <Stack direction="row" spacing={1}><Button variant="outlined" size="small" disabled={busy} onClick={() => { void refresh() }}>刷新</Button>{canWrite && <Button variant="contained" size="small" disabled={busy || !!referenceError} onClick={() => { setNotice(''); setDialog({ kind: 'study', value: null }) }}>新建使用研究</Button>}</Stack>
    </Stack>
    {error && <Alert severity="error">{error}</Alert>}{notice && <Alert severity="success">{notice}</Alert>}{referenceError && <Alert severity="warning">{referenceError}</Alert>}
    {reuseTarget && <Alert severity="success" action={<Button color="inherit" size="small" onClick={() => {
      const target = projects.find(project => project.id === reuseTarget.projectId && project.is_active !== false)
      if (!target || !isCurrent()) return
      requestNavigation(() => {
        if (!isCurrent()) return
        setCurrentProject(target)
        navigate(`/project-control/ledger?view=effects&study_id=${encodeURIComponent(reuseTarget.studyId)}`)
      })
    }}>前往目标项目完善协议</Button>}>已建立“{projects.find(project => project.id === reuseTarget.projectId)?.name || '目标项目'}”配置草稿；尚未实施，请重新选择参与人、任务、周期与版本。</Alert>}
    {!canWrite && <Alert severity="info">当前岗位可核对完整记录并导出，采集由参与人员完成。</Alert>}
    {!!studies.length && <TextField id="effect-study-select" label="选择使用研究" select fullWidth size="small" value={selectedId} disabled={busy} onChange={e => { void selectStudy(e.target.value) }}>{studies.map(item => <MenuItem key={item.id} value={item.id} sx={{ whiteSpace: 'normal', overflowWrap: 'anywhere' }}>{item.title} · {sourceLabels[item.source_kind]} · {statusLabels[item.status]}</MenuItem>)}</TextField>}
    {loading && <Stack direction="row" spacing={1} alignItems="center"><CircularProgress size={20} /><Typography variant="body2">正在核对当前项目的研究资料…</Typography></Stack>}
    {!loading && !studies.length && !error && <Paper variant="outlined" sx={{ p: 2 }}><Typography variant="subtitle2">当前项目还没有使用研究</Typography><Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>选择一项实际工作，约定人工与系统使用同一资料、相同质量条件，再由经理冻结协议开始采集。</Typography></Paper>}
    {study && <>
      <Paper variant="outlined" sx={{ p: { xs: 1.5, sm: 2 }, minWidth: 0 }}>
        <Stack spacing={1.5}>
          <Stack direction="row" spacing={1} useFlexGap flexWrap="wrap"><Chip size="small" label={statusLabels[study.status]} color={study.status === 'frozen' ? 'primary' : 'default'} /><Chip size="small" label={sourceLabels[study.source_kind]} /><Chip size="small" label={purposeLabels[study.purpose]} /><Chip size="small" variant="outlined" label={`研究版本 ${study.version}`} /></Stack>
          <Typography variant="subtitle1" sx={{ fontWeight: 600, overflowWrap: 'anywhere' }}>{study.title}</Typography>
          <Typography variant="body2">测量周期：{study.period_start || '未限定'} 至 {study.period_end || '未限定'}；实际参与人：{study.participant_ids.length ? study.participant_ids.map(name).join('、') : '尚未声明'}</Typography>
          <Typography variant="body2" color="text.secondary">关联任务：{study.work_task_id ? tasks.find(task => task.id === study.work_task_id)?.process_name || tasks.find(task => task.id === study.work_task_id)?.process_code || '当前不可见任务' : '整个项目 / 无特定任务'}</Typography>
          <Stack direction="row" spacing={1} useFlexGap flexWrap="wrap">
            {canWrite && study.status === 'draft' && (study.created_by === userId || canReview) && <Button variant="outlined" size="small" disabled={busy || !!referenceError} onClick={() => setDialog({ kind: 'study', value: study })}>编辑协议草稿</Button>}
            {canReview && study.status === 'draft' && <Button variant="contained" size="small" disabled={busy || !study.participant_ids.length} onClick={() => runAction(mutate(() => effectsApi.freezeStudy(projectId, study.id, study.version), '协议已冻结，可按约定开始采集。', study.id))}>冻结协议，开始采集</Button>}
            {canWrite && openForCapture && <Button variant="contained" size="small" disabled={busy || !isParticipant} onClick={() => setDialog({ kind: 'measurement', study, value: null })}>记录实际尝试</Button>}
            <Button variant="outlined" size="small" disabled={busy} onClick={() => { void exportStudy('json') }}>导出完整JSON</Button><Button variant="outlined" size="small" disabled={busy} onClick={() => { void exportStudy('csv') }}>导出完整CSV</Button>
            {study.status !== 'draft' && <Button variant="outlined" size="small" disabled={busy} onClick={() => { setReuseTarget(null); setReuseStudy(study) }}>复用到其他项目</Button>}
            {canReview && openForCapture && <Button size="small" disabled={busy} onClick={() => { setError(''); setDialog({ kind: 'close', study }) }}>结束采集</Button>}
          </Stack>
          {openForCapture && canWrite && !isParticipant && <Typography variant="caption" color="warning.main">当前账号不在冻结的参与名单中，可查看；需要采集请另建包含实际参与人的研究。</Typography>}
          {study.status === 'draft' && !study.participant_ids.length && <Typography variant="caption" color="warning.main">冻结前需在草稿中选择实际参与人员。</Typography>}
          <Accordion disableGutters elevation={0} sx={{ borderTop: '1px solid #E2E8F0', '&:before': { display: 'none' } }}><AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="body2">查看协议与质量条件</Typography></AccordionSummary><AccordionDetails><Stack spacing={1}>
            <Typography variant="subtitle2">测量步骤</Typography>{Array.isArray(study.protocol.measurement_steps) && study.protocol.measurement_steps.every(step => typeof step === 'string') ? study.protocol.measurement_steps.map((step, index) => <Typography key={index} variant="body2" sx={{ overflowWrap: 'anywhere' }}>{index + 1}. {step}</Typography>) : <Typography variant="body2" color="text.secondary">本协议尚未提供可展示的步骤，请核对协议来源。</Typography>}
            <Typography variant="subtitle2">相同质量条件</Typography>{study.quality_criteria.map((criterion, index) => <Typography key={criterion} variant="body2" sx={{ overflowWrap: 'anywhere' }}>{index + 1}. {criterion}</Typography>)}
            <Typography variant="body2">独立顺序安排：{study.protocol.independent_order_control === true ? '已声明，待核验' : '尚未声明'}</Typography>{typeof study.protocol.order_arrangement === 'string' && study.protocol.order_arrangement && <Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>{study.protocol.order_arrangement}</Typography>}
            <Typography variant="caption" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>软件：{study.git_version || '未知'}；数据库：{study.migration_version || '未知'}；模型：{study.model_version || '未知'}；提示：{study.prompt_version || '未知'}</Typography>
            <Typography variant="caption" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>冻结协议摘要：{study.protocol_sha256}</Typography>
          </Stack></AccordionDetails></Accordion>
        </Stack>
      </Paper>
      <ConfigurationPhasesPanel study={study} records={records} busy={busy} canRecord={canWrite && isParticipant} participantName={name} onRecordStep={(_, pairId) => setDialog({ kind: 'measurement', study, value: null, initialPairId: pairId })} />
      {summary && <Paper variant="outlined" sx={{ p: { xs: 1.5, sm: 2 } }}><Stack spacing={1.5}>
        <Typography variant="subtitle2">完整采集队列 · 当前尝试 {summary.queue_count} 条，含历史修订 {summary.all_revision_count} 条</Typography>
        <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr', lg: 'repeat(4,1fr)' }, gap: 1 }}>
          {(Object.keys(sourceLabels) as SourceKind[]).map(kind => { const group = summary.source_groups[kind]; return <Box key={kind} sx={{ p: 1, border: '1px solid #E2E8F0', minWidth: 0 }}><Typography variant="body2" sx={{ fontWeight: 600 }}>{sourceLabels[kind]}</Typography><Typography variant="body2">{group ? `${group.current_attempt_count} 条当前尝试` : '未知'}</Typography><Typography variant="caption" color="text.secondary">{group ? `完成 ${group.statuses.completed} · 拒答 ${group.statuses.refused} · 失败 ${group.statuses.failed} · 未执行 ${group.statuses.not_run}` : '当前未返回来源分组'}</Typography></Box> })}
        </Box>
        <Typography variant="body2">严格节省比例：{numberText(summary.strict_savings_percent)}；实际费用核验：{numberText(summary.verified_actual_cost)}</Typography>
        {!!Object.keys(summary.declared_amounts_by_currency).length && <Typography variant="body2">费用声明（未核验，分币种）：{Object.entries(summary.declared_amounts_by_currency).map(([currency, amount]) => `${currency} ${amount === null ? '重复账单，合计未知' : amount}`).join('；')}</Typography>}
        {!!summary.cost_records_with_unknown_currency && <Typography variant="caption" color="warning.main">{summary.cost_records_with_unknown_currency} 条费用声明缺币种，未纳入币种合计。</Typography>}
        {!!summary.duplicate_cost_references.length && <Alert severity="warning">存在多次引用同一账单的费用声明，相关币种合计保持未知，请核对实际分摊依据。</Alert>}
        {!!summary.pairs.length && <Accordion disableGutters elevation={0} sx={{ borderTop: '1px solid #E2E8F0', '&:before': { display: 'none' } }}><AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="body2">逐组人工与系统对照 · {summary.pairs.length} 组</Typography></AccordionSummary><AccordionDetails sx={{ px: 0 }}><Stack spacing={1}>{summary.pairs.map(pair => <Box key={pair.pair_id} sx={{ pt: 1, borderTop: '1px solid #E2E8F0' }}>
          <Typography variant="body2" sx={{ fontWeight: 600, overflowWrap: 'anywhere' }}>{pair.pair_id} · {pair.comparison_level === 'paired_recorded_unverified' ? '记录对照，待验证' : pair.comparison_level === 'observational' ? '观察记录' : '对照依据不足'}</Typography>
          <Typography variant="body2">人工工作：{numberText(pair.manual_labor_minutes, '分钟')}；系统全流程人工工作（含回退）：{numberText(pair.system_workflow_labor_minutes_including_fallback, '分钟')}</Typography>
          <Typography variant="body2">记录差值：{numberText(pair.observed_difference_minutes, '分钟')}；记录差值比例：{numberText(pair.recorded_difference_percent, '%')}；严格节省比例：{numberText(pair.strict_savings_percent)}</Typography>
          <Typography variant="caption" color="text.secondary">{pair.exclusion_reasons.map(reasonText).join('；')}</Typography>
        </Box>)}</Stack></AccordionDetails></Accordion>}
        <Typography variant="caption" color="text.secondary">声明来源与记录差值不等于已证实项目成效。同人重复操作只作观察；失败、拒答、未执行不会从队列隐藏。</Typography>
      </Stack></Paper>}
      <EffectRecordsQueue key={study.id} study={study} records={records} busy={busy} participantName={name} renderRecord={row => <Paper variant="outlined" sx={{ p: { xs: 1.5, sm: 2 }, minWidth: 0, opacity: row.current_revision ? 1 : 0.8 }}>
        <Stack spacing={1}>
          <Stack direction="row" spacing={1} useFlexGap flexWrap="wrap"><Chip size="small" label={row.method === 'manual' ? '人工方法' : '使用智眸工笔'} /><Chip size="small" label={attemptLabels[row.attempt_status]} color={row.attempt_status === 'failed' || row.attempt_status === 'refused' ? 'warning' : 'default'} /><Chip size="small" variant="outlined" label={`版本 ${row.revision}${row.current_revision ? ' · 当前' : ' · 已修订'}`} />{row.fallback_for_id && <Chip size="small" label="失败后人工回退" />}</Stack>
          <Typography variant="body2" sx={{ fontWeight: 600, overflowWrap: 'anywhere' }}>{row.pair_id} · 操作人 {name(row.operator_id)}</Typography>
          <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr 1fr', sm: 'repeat(4,1fr)' }, gap: 1 }}>{([['主动工作', row.active_minutes], ['被动等待', row.wait_minutes], ['人工复核', row.review_minutes], ['返工', row.rework_minutes]] as const).map(([label, value]) => <Box key={label}><Typography variant="caption" color="text.secondary">{label}</Typography><Typography variant="body2">{numberText(value, '分钟')}</Typography></Box>)}</Box>
          <Typography variant="body2">人工工作合计：{numberText(row.human_labor_minutes, '分钟')}；墙钟间隔（仅参考）：{numberText(row.wall_elapsed_minutes, '分钟')}</Typography>
          <Typography variant="body2">独立复核：{effectReviewLabels[effectReviewState(row, study)]}{effectReviewState(row, study) !== 'pending' && row.quality_review && ` · ${name(row.quality_review.reviewed_by)}`}</Typography>
          <Typography variant="caption" color="text.secondary">{row.inclusion_exclusion_reasons.map(reasonText).join('；')}</Typography>
          <Stack direction="row" spacing={1} useFlexGap flexWrap="wrap">
            {canWrite && openForCapture && row.current_revision && row.operator_id === userId && <Button variant="outlined" size="small" disabled={busy || !isParticipant} onClick={() => setDialog({ kind: 'measurement', study, value: row })}>追加修订</Button>}
            {canReview && openForCapture && row.current_revision && <Button variant="outlined" size="small" disabled={busy || row.operator_id === userId} onClick={() => setDialog({ kind: 'review', study, value: row })}>独立质量复核</Button>}
          </Stack>
          {canReview && openForCapture && row.current_revision && row.operator_id === userId && <Typography variant="caption" color="text.secondary">本人操作的记录不能自审，请另一位有权限的经理独立复核。</Typography>}
          <Accordion disableGutters elevation={0} sx={{ '&:before': { display: 'none' } }}><AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="body2">查看计时依据、资料与复核历史</Typography></AccordionSummary><AccordionDetails><Stack spacing={1}>
            <Typography variant="caption" sx={{ overflowWrap: 'anywhere' }}>资料摘要：{row.input_sha256}</Typography>
            {Object.entries(row.time_basis).map(([field, basis]) => <Typography key={field} variant="body2" sx={{ overflowWrap: 'anywhere' }}>{({ active_minutes: '主动工作', wait_minutes: '被动等待', review_minutes: '人工复核', rework_minutes: '返工' } as Record<string, string>)[field] || '计时'}：{basis?.reference || '未知'}</Typography>)}
            <Typography variant="body2">费用声明：{row.actual_cost === null ? '未知' : `${row.actual_cost} ${row.currency || '币种未知'}`}；账单引用：{row.bill_reference || '未知'}（未核验）</Typography>
            {row.note && <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{row.note}</Typography>}
            {row.all_reviews.map(review => <Box key={review.id}><Typography variant="body2">{qualityLabels[review.quality_result]} · {name(review.reviewed_by)} · {review.created_at}</Typography>{Object.entries(review.criteria_results).map(([criterion, value]) => <Typography key={criterion} variant="caption" display="block" sx={{ overflowWrap: 'anywhere' }}>{criterion}：{value === true ? '通过' : value === false ? '未通过' : '尚未核对'}</Typography>)}{review.evidence_reference && <Typography variant="caption" display="block" sx={{ overflowWrap: 'anywhere' }}>依据：{review.evidence_reference}</Typography>}{review.note && <Typography variant="caption" display="block" sx={{ overflowWrap: 'anywhere' }}>{review.note}</Typography>}</Box>)}
            <Typography variant="caption" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>记录摘要：{row.measurement_sha256}</Typography>
          </Stack></AccordionDetails></Accordion>
          <EffectCostAttachments study={study} record={row} busy={busy} reload={() => refresh(study.id)} runWrite={runAttachmentWrite} />
          {measurementExtra?.(study, row, busy, () => refresh(study.id))}
        </Stack>
      </Paper>} />
    </>}
    {dialog?.kind === 'study' && <StudyProtocolDialog key={`study-${dialog.value?.id || 'new'}-${dialog.value?.version || 0}`} study={dialog.value} participants={participants} tasks={tasks} busy={busy} initialPurpose={initialPurpose} initialWorkTaskId={initialWorkTaskId} onClose={() => setDialog(null)} onSave={saveStudy} />}
    {dialog?.kind === 'measurement' && <MeasurementDialog key={`measurement-${dialog.value?.id || dialog.initialPairId || 'new'}-${dialog.study.version}`} study={dialog.study} records={records} revision={dialog.value} initialPairId={dialog.initialPairId} busy={busy} onClose={() => setDialog(null)} onSave={saveMeasurement} />}
    {reuseStudy && currentProject?.id === projectId && <ConfigurationReuseDialog sourceStudy={reuseStudy} sourceProject={currentProject} targetProjects={projects} canCreate={canWrite} onClose={() => setReuseStudy(null)} onCreated={(targetProjectId, newStudyId) => {
      if (!isCurrent()) return
      setReuseStudy(null); setReuseTarget({ projectId: targetProjectId, studyId: newStudyId })
    }} />}
    {dialog?.kind === 'review' && <MeasurementReviewDialog key={`review-${dialog.value.id}-${dialog.study.version}`} study={dialog.study} record={dialog.value} busy={busy} onClose={() => setDialog(null)} onSave={saveReview} />}
    {dialog?.kind === 'close' && <EffectCloseDialog study={dialog.study} records={records} summary={summary} busy={busy} error={error} onCancel={() => setDialog(null)} onConfirm={() => { const target = dialog.study; runAction(mutate(() => effectsApi.closeStudy(projectId, target.id, target.version), '本研究已结束，完整记录仍可核对与导出。', target.id)) }} />}
  </Stack>
}
const EffectStudiesPanel: React.FC<EffectStudiesPanelProps> = props => {
  const { currentProject, projectKey } = useProject()
  const { user, token, canCreateRecords, canReview } = useAuth()
  const [params] = useSearchParams()
  const requestedPurpose = params.get('purpose')
  const contextPurpose = requestedPurpose && Object.prototype.hasOwnProperty.call(purposeLabels, requestedPurpose) ? requestedPurpose as EffectStudyInput['purpose'] : undefined
  if (!currentProject || !user || !token) return <Alert severity="info">请选择有权限的项目后查看使用研究。</Alert>
  // Entire workspace, forms and monotonic timer unmount on project/account/token change.
  return <EffectStudiesWorkspace key={`${currentProject.id}:${projectKey}:${user.id}:${token}`} {...props} initialStudyId={props.initialStudyId || params.get('study_id') || undefined} initialPurpose={props.initialPurpose || contextPurpose} initialWorkTaskId={props.initialWorkTaskId || params.get('work_task_id') || undefined} projectId={currentProject.id} token={token} userId={user.id} canWrite={canCreateRecords} canReview={canReview} />
}
export default EffectStudiesPanel
