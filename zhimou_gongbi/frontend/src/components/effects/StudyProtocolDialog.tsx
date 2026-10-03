import React, { useState } from 'react'
import { Alert, Box, Button, Checkbox, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, MenuItem, Stack, TextField, Typography } from '@mui/material'
import type { EffectParticipant, EffectStudy, EffectStudyInput } from '../../api/effects'
import type { ConstructionTask } from '../../api/factLedger'
import type { SourceKind } from '../../types'
import { configurationPairId, configurationStageCodes, configurationStageLabels, readPortableTemplate, type PortableTemplate } from '../../api/effectReuse'
import PortableTemplateEditor from './PortableTemplateEditor'

export const sourceLabels: Record<SourceKind, string> = { real_capture: '声明真实采集（待核验）', demo: '演示', synthetic: '合成', legacy_unknown: '来源未知' }
export const purposeLabels = { daily_log: '日报编制', report: '报告编制', review: '证据核查', configuration: '项目配置' }
const lines = (value: string) => value.split('\n').map(item => item.trim()).filter(Boolean)
const optional = (value: string) => value.trim() || null
interface Props {
  study: EffectStudy | null; participants: EffectParticipant[]; tasks: ConstructionTask[]; busy: boolean
  initialPurpose?: EffectStudyInput['purpose']; initialWorkTaskId?: string
  onClose: () => void; onSave: (value: EffectStudyInput) => Promise<void>
}
const StudyProtocolDialog: React.FC<Props> = ({ study, participants, tasks, busy, initialPurpose, initialWorkTaskId, onClose, onSave }) => {
  const [title, setTitle] = useState(study?.title || '')
  const [purpose, setPurpose] = useState<EffectStudyInput['purpose']>(study?.purpose || initialPurpose || 'daily_log')
  const [sourceKind, setSourceKind] = useState<SourceKind>(study?.source_kind || 'legacy_unknown')
  const [taskId, setTaskId] = useState(study?.work_task_id || (tasks.some(task => task.id === initialWorkTaskId) ? initialWorkTaskId! : ''))
  const [start, setStart] = useState(study?.period_start || '')
  const [end, setEnd] = useState(study?.period_end || '')
  const [people, setPeople] = useState(study?.participant_ids || [])
  const [steps, setSteps] = useState(Array.isArray(study?.protocol.measurement_steps) ? study.protocol.measurement_steps.join('\n') : '')
  const [criteria, setCriteria] = useState(study?.quality_criteria.join('\n') || '')
  const [independent, setIndependent] = useState(study?.protocol.independent_order_control === true)
  const [arrangement, setArrangement] = useState(typeof study?.protocol.order_arrangement === 'string' ? study.protocol.order_arrangement : '')
  const [versions, setVersions] = useState({ git: study?.git_version || '', migration: study?.migration_version || '', model: study?.model_version || '', prompt: study?.prompt_version || '' })
  const [error, setError] = useState('')
  const [portable, setPortable] = useState<PortableTemplate | null>(() => readPortableTemplate(study?.protocol.portable_template))
  const save = async () => {
    const quality = lines(criteria), procedure = lines(steps)
    if (!title.trim() || !quality.length || !procedure.length) { setError('请填写研究名称、测量步骤和至少一条质量条件。'); return }
    if (quality.length > 50 || quality.some(item => item.length > 500) || new Set(quality).size !== quality.length) { setError('质量条件须不重复，每条最多500字，总计不超过50条。'); return }
    if (start && end && end < start) { setError('结束日期不能早于开始日期。'); return }
    if (independent && !arrangement.trim()) { setError('请说明独立顺序安排；没有实际安排时取消勾选。'); return }
    if (people.some(id => !participants.some(person => person.id === id))) { setError('参与人权限已变化，请重新选择当前项目人员。'); return }
    setError('')
    // Target drafts can change planned options. Rebuild derived steps/contracts
    // so exported protocol does not retain a conflicting source plan.
    const { portable_template: _oldTemplate, implementation_steps: _oldSteps, measurement_contract: _oldContract, ...baseProtocol } = study?.protocol || {}
    const portableProtocol = portable ? {
      portable_template: portable,
      implementation_steps: configurationStageCodes.map(code => ({ step_code: code, label: configurationStageLabels[code], pair_id: configurationPairId(code), planned_option: portable.configuration[code], quality_codes: portable.quality_codes, initial_state: 'unrecorded' })),
      measurement_contract: { input_sha256_rule: 'frozen_target_step_input', output_sha256_optional: true, time_components: ['active_minutes', 'wait_minutes', 'review_minutes', 'rework_minutes'], preferred_time_basis: portable.time_basis, unknown_values: 'null', configuration_applied: false },
    } : {}
    try {
      await onSave({ title: title.trim(), purpose, source_kind: sourceKind, work_task_id: taskId || null,
        period_start: start || null, period_end: end || null, participant_ids: people,
        git_version: optional(versions.git), migration_version: optional(versions.migration), model_version: optional(versions.model), prompt_version: optional(versions.prompt),
        quality_criteria: quality, protocol: { ...(purpose === 'configuration' ? baseProtocol : study?.protocol), ...(purpose === 'configuration' ? portableProtocol : {}), measurement_steps: procedure, independent_order_control: independent, order_arrangement: arrangement.trim() } })
    } catch (e) { setError(e instanceof Error ? e.message : '保存失败') }
  }
  return <Dialog open fullWidth maxWidth="md" onClose={busy ? undefined : onClose} PaperProps={{ sx: { m: { xs: 1, sm: 3 }, width: { xs: 'calc(100% - 16px)', sm: '100%' } } }}>
    <DialogTitle>{study ? '编辑研究协议' : '新建使用研究'}</DialogTitle>
    <DialogContent dividers>
      <Stack spacing={2}>
        {error && <Alert severity="error">{error}</Alert>}
        <Typography variant="body2" color="text.secondary">先约定输入、操作步骤与相同质量条件，由经理冻结后开始测量。声明真实来源也需要后续核验。</Typography>
        <TextField label="研究名称" size="small" fullWidth value={title} disabled={busy} inputProps={{ maxLength: 200 }} onChange={e => setTitle(e.target.value)} required />
        <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' }, gap: 2 }}>
          <TextField id="effect-purpose" label="测量工作" select size="small" value={purpose} disabled={busy || !!study} onChange={e => setPurpose(e.target.value as EffectStudyInput['purpose'])}>{Object.entries(purposeLabels).map(([value, label]) => <MenuItem key={value} value={value}>{label}</MenuItem>)}</TextField>
          <TextField id="effect-source" label="资料来源性质" select size="small" value={sourceKind} disabled={busy || !!study} onChange={e => setSourceKind(e.target.value as SourceKind)}>{Object.entries(sourceLabels).map(([value, label]) => <MenuItem key={value} value={value}>{label}</MenuItem>)}</TextField>
          <TextField id="effect-task" label="关联施工任务（可不选）" select size="small" value={taskId} disabled={busy} onChange={e => setTaskId(e.target.value)}>
            <MenuItem value="">整个项目 / 无特定施工任务</MenuItem>
            {tasks.map(task => <MenuItem key={task.id} value={task.id}>{task.process_name || task.process_code}{task.unit ? ` · ${task.unit}` : ''}{task.status === 'closed' ? ' · 已关闭' : ''}</MenuItem>)}
          </TextField>
          <TextField id="effect-participants" label="实际参与人员" select size="small" value={people} disabled={busy} SelectProps={{ multiple: true, renderValue: value => (value as string[]).map(id => { const person = participants.find(item => item.id === id); return person ? person.full_name || person.username : '人员权限已变化' }).join('、') }} onChange={e => setPeople(typeof e.target.value === 'string' ? e.target.value.split(',') : e.target.value)} helperText="操作人须在冻结的参与名单中；复核人需独立。">
            {participants.map(person => <MenuItem key={person.id} value={person.id}><Checkbox checked={people.includes(person.id)} size="small" />{person.full_name || person.username}</MenuItem>)}
          </TextField>
          <TextField label="测量开始日期（可不填）" type="date" size="small" value={start} disabled={busy} InputLabelProps={{ shrink: true }} onChange={e => setStart(e.target.value)} />
          <TextField label="测量结束日期（可不填）" type="date" size="small" value={end} disabled={busy} InputLabelProps={{ shrink: true }} onChange={e => setEnd(e.target.value)} />
        </Box>
        <TextField label="测量步骤（每行一步）" size="small" fullWidth multiline minRows={3} value={steps} disabled={busy} onChange={e => setSteps(e.target.value)} helperText="说明使用同一资料如何完成人工与系统尝试，以及何时开始、暂停和停止计时。" required />
        <TextField label="相同质量条件（每行一条）" size="small" fullWidth multiline minRows={3} value={criteria} disabled={busy} onChange={e => setCriteria(e.target.value)} helperText="独立复核逐条检查，不能以更低的质量条件换取较少工时。" required />
        {purpose === 'configuration' && <PortableTemplateEditor value={portable} disabled={busy} onChange={setPortable} />}
        <FormControlLabel control={<Checkbox checked={independent} disabled={busy} onChange={e => setIndependent(e.target.checked)} />} label="已有实际的独立操作顺序安排" />
        <TextField label="顺序与学习效应控制说明" size="small" fullWidth multiline minRows={2} value={arrangement} disabled={busy} onChange={e => setArrangement(e.target.value)} helperText="例如不同操作人按分配顺序完成；同人重复操作仍仅作为观察。" />
        <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' }, gap: 2 }}>
          {([['git', '软件版本'], ['migration', '数据库版本'], ['model', '实际模型版本'], ['prompt', '提示版本']] as const).map(([key, label]) => <TextField key={key} label={`${label}（未知可空）`} size="small" value={versions[key]} disabled={busy} inputProps={{ maxLength: key === 'model' ? 150 : 100 }} onChange={e => setVersions(old => ({ ...old, [key]: e.target.value }))} />)}
        </Box>
        {study && <Typography variant="caption" color="text.secondary">正在编辑版本 {study.version}。发生版本冲突时保留本表单，请关闭并重新打开当前协议后再核对修改。</Typography>}
      </Stack>
    </DialogContent>
    <DialogActions><Button disabled={busy} onClick={onClose}>取消</Button><Button variant="contained" disabled={busy} onClick={save}>{busy ? '保存中…' : '保存草稿'}</Button></DialogActions>
  </Dialog>
}
export default StudyProtocolDialog
