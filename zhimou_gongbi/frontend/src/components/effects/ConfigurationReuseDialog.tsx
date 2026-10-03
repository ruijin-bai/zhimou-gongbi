import React, { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Alert, Box, Button, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Stack, TextField, Typography } from '@mui/material'
import { getLiveToken } from '../../api/client'
import type { EffectStudy } from '../../api/effects'
import { configurationOptionText, configurationStageCodes, configurationStageLabels, effectReuseApi, readPortableTemplate, type EffectReusePreview } from '../../api/effectReuse'
import { useAuth } from '../../hooks/useAuth'
import { useProject } from '../../store/ProjectContext'
import type { SourceKind } from '../../types'
import { sourceLabels } from './StudyProtocolDialog'

export interface ReuseTargetProject { id: string; name: string; is_active?: boolean }
export interface ConfigurationReuseDialogProps {
  sourceStudy: EffectStudy
  sourceProject: { id: string; name: string }
  /** 根页面传入当前身份有权限的项目选项；服务端仍独立核验双项目权限。 */
  targetProjects: ReuseTargetProject[]
  canCreate: boolean
  onClose: () => void
  onCreated: (targetProjectId: string, newStudyId: string) => void
}
interface WorkspaceProps extends ConfigurationReuseDialogProps { token: string; isScopeCurrent: () => boolean }
const sameId = (left: string, right: string) => left.replace(/-/g, '').toLowerCase() === right.replace(/-/g, '').toLowerCase()
const errorCode = (error: unknown) => (error as { code?: number } | null)?.code
const failureMessage = (error: unknown) => errorCode(error) === 409
  ? '来源版本或模板已变化，本次未覆盖。填写内容已保留，请重新预览后核对再创建。'
  : errorCode(error) === 403 ? '当前身份没有来源或目标项目的操作权限，请核对项目和岗位。'
    : '模板复用未完成，请核对服务状态后重试。'
const validPreview = (preview: EffectReusePreview) => preview.available && Number.isInteger(preview.source_version) && preview.source_version >= 1
  && /^[a-f0-9]{64}$/.test(preview.source_protocol_sha256) && typeof preview.template_sha256 === 'string'
  && /^[a-f0-9]{64}$/.test(preview.template_sha256) && preview.configuration_applied === false && preview.records_copied === false
  && readPortableTemplate(preview.portable_template) !== null

const ReuseWorkspace: React.FC<WorkspaceProps> = ({ sourceStudy, sourceProject, targetProjects, canCreate, token, isScopeCurrent, onClose, onCreated }) => {
  const targets = targetProjects.filter(project => project.is_active !== false && !sameId(project.id, sourceProject.id))
  const [targetId, setTargetId] = useState('')
  const [title, setTitle] = useState('')
  const [sourceKind, setSourceKind] = useState<SourceKind | ''>('')
  const [preview, setPreview] = useState<{ targetId: string; value: EffectReusePreview } | null>(null)
  const [refresh, setRefresh] = useState(0)
  const [loading, setLoading] = useState(false)
  const [creating, setCreating] = useState(false)
  const [created, setCreated] = useState(false)
  const [error, setError] = useState('')
  const mounted = useRef(false)
  const locked = useRef(false)
  const completed = useRef(false)
  const sequence = useRef(0)
  const createController = useRef<AbortController | null>(null)
  const targetRef = useRef(targetId)
  targetRef.current = targetId
  const blockedSource = sourceStudy.status === 'draft' || !sameId(sourceStudy.project_id, sourceProject.id)
  const current = () => mounted.current && isScopeCurrent() && getLiveToken() === token && localStorage.getItem('token') === token
  useLayoutEffect(() => {
    mounted.current = true
    return () => { mounted.current = false; sequence.current += 1; createController.current?.abort() }
  }, [])
  const targetAvailable = targets.some(project => project.id === targetId)
  useEffect(() => {
    const request = ++sequence.current
    setPreview(null); setError('')
    if (!targetId || !targetAvailable || blockedSource || !current()) { setLoading(false); return }
    const controller = new AbortController()
    setLoading(true)
    const active = () => current() && request === sequence.current && targetRef.current === targetId && !controller.signal.aborted
    void effectReuseApi.preview(targetId, sourceProject.id, sourceStudy.id, controller.signal).then(response => {
      if (!active()) return
      if (response.data.available && !validPreview(response.data)) throw new Error('invalid preview')
      setPreview({ targetId, value: response.data })
    }).catch(reason => { if (active()) setError(failureMessage(reason)) }).finally(() => { if (active()) setLoading(false) })
    return () => { controller.abort(); sequence.current += 1 }
    // 所属scope切换由外层key卸载；目标切换与刷新各自使旧回包失效。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [targetId, targetAvailable, blockedSource, sourceProject.id, sourceStudy.id, refresh])
  const ready = preview?.targetId === targetId && validPreview(preview.value) ? preview.value : null
  const template = ready && readPortableTemplate(ready.portable_template)
  const create = async () => {
    if (locked.current || completed.current || !current() || blockedSource || !canCreate || !ready || !targetAvailable || !sourceKind || !title.trim()) return
    const target = targetId
    locked.current = true; setCreating(true); setError('')
    const controller = new AbortController()
    createController.current = controller
    try {
      const response = await effectReuseApi.createCopy(target, sourceProject.id, sourceStudy.id, {
        expected_source_version: ready.source_version, expected_source_protocol_sha256: ready.source_protocol_sha256,
        expected_template_sha256: ready.template_sha256!, title: title.trim(), source_kind: sourceKind,
      }, controller.signal)
      if (!current() || targetRef.current !== target || controller.signal.aborted) return
      const created = response.data
      if (!sameId(created.project_id, target) || created.status !== 'draft' || created.purpose !== 'configuration'
        || created.source_kind !== sourceKind || created.reuse_status !== 'draft_requires_target_selection' || created.configuration_applied !== false
        || created.measurements_copied !== 0 || created.reviews_copied !== 0 || created.attachments_copied !== 0
        || !created.id || created.participant_ids.length !== 0 || created.work_task_id !== null
        || created.period_start !== null || created.period_end !== null || created.git_version !== null
        || created.migration_version !== null || created.model_version !== null || created.prompt_version !== null) throw new Error('invalid target')
      completed.current = true; setCreated(true)
      onCreated(target, created.id)
    } catch (reason) {
      if (current() && targetRef.current === target && !controller.signal.aborted) {
        setError(failureMessage(reason))
        if (errorCode(reason) === 409) setPreview(null)
      }
    } finally {
      locked.current = false
      if (current()) setCreating(false)
      createController.current = null
    }
  }
  return <Dialog open fullWidth maxWidth="md" onClose={creating ? undefined : onClose} PaperProps={{ sx: { m: { xs: 1, sm: 3 }, width: { xs: 'calc(100% - 16px)', sm: '100%' } } }}>
    <DialogTitle>复用配置到其他项目</DialogTitle>
    <DialogContent dividers><Stack spacing={1.5} sx={{ minWidth: 0 }}>
      <Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>来源：{sourceProject.name} · {sourceStudy.title}</Typography>
      <Typography variant="body2" color="text.secondary">先核对受控模板，再建立目标项目草稿。目标人员、来源性质、施工任务、测量周期及软件 / 模型 / 提示版本需重新选定。</Typography>
      {blockedSource && <Alert severity="warning">来源研究需属于当前项目并已冻结或结束，才可预览复用。</Alert>}
      {!targets.length && <Alert severity="info">当前没有可选的其他项目。需要当前身份同时拥有来源和目标项目权限。</Alert>}
      {!canCreate && <Alert severity="info">当前岗位可预览模板，不能创建目标研究。</Alert>}
      {error && <Alert severity="error">{error}</Alert>}
      {created && <Alert severity="success">目标配置草稿已建立。请到目标项目完善参与人、任务、周期及版本，再冻结并逐步登记实际实施。</Alert>}
      <TextField id="configuration-reuse-target" label="目标项目" select fullWidth size="small" value={targetAvailable ? targetId : ''} disabled={creating || created || blockedSource || !targets.length} onChange={event => setTargetId(event.target.value)} required>
        <MenuItem value="">请选择其他项目</MenuItem>
        {targets.map(project => <MenuItem key={project.id} value={project.id} sx={{ whiteSpace: 'normal', overflowWrap: 'anywhere' }}>{project.name}</MenuItem>)}
      </TextField>
      {targetId && targetAvailable && !blockedSource && <Button size="small" variant="outlined" sx={{ alignSelf: 'flex-start' }} disabled={loading || creating} onClick={() => setRefresh(value => value + 1)}>重新预览来源模板</Button>}
      {loading && <Stack direction="row" spacing={1} alignItems="center"><CircularProgress size={18} /><Typography variant="body2">正在核对双项目权限与来源模板…</Typography></Stack>}
      {preview?.targetId === targetId && !preview.value.available && <Alert severity="info">来源没有有效的受控便携模板。请先建立配置研究，选择九项计划选项并冻结协议，再进行复用。历史记录不会自动转换成模板。</Alert>}
      {template && <Box sx={{ border: '1px solid #DDE5EF', minWidth: 0 }}>
        <Typography variant="subtitle2" sx={{ px: 1.5, py: 1, bgcolor: '#F4F8FC', color: '#174A77' }}>九项计划选项 · 尚未在目标项目实施</Typography>
        {configurationStageCodes.map(code => <Box key={code} sx={{ px: 1.5, py: 0.75, borderTop: '1px solid #E6EBF1', display: 'grid', gridTemplateColumns: { xs: '100px minmax(0,1fr)', sm: '150px minmax(0,1fr)' }, gap: 1 }}>
          <Typography variant="body2">{configurationStageLabels[code]}</Typography><Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>{configurationOptionText(template.configuration[code])}</Typography>
        </Box>)}
      </Box>}
      {ready && <Typography variant="caption" color="text.secondary">本次预览来源版本 {ready.source_version}。复制质量检查项；不复制人员、业务记录、照片、费用或实际配置结果。</Typography>}
      <TextField label="目标研究名称" size="small" fullWidth value={title} disabled={creating || created || !canCreate || !targetAvailable} inputProps={{ maxLength: 200 }} onChange={event => setTitle(event.target.value)} required />
      <TextField id="configuration-reuse-source" label="目标资料来源性质（须明确选择）" size="small" select fullWidth value={sourceKind} disabled={creating || created || !canCreate || !targetAvailable} onChange={event => setSourceKind(event.target.value as SourceKind | '')} helperText="来源性质创建后不可重标；声明真实采集仍须后续核验。" required>
          <MenuItem value="">请选择目标来源性质</MenuItem>{Object.entries(sourceLabels).map(([value, label]) => <MenuItem key={value} value={value}>{label}</MenuItem>)}
      </TextField>
    </Stack></DialogContent>
    <DialogActions><Button disabled={creating} onClick={onClose}>{created ? '关闭' : '取消'}</Button><Button variant="contained" disabled={creating || created || loading || blockedSource || !canCreate || !ready || !targetAvailable || !sourceKind || !title.trim()} onClick={() => { void create() }}>{creating ? '创建中…' : '创建目标项目草稿'}</Button></DialogActions>
  </Dialog>
}
const ConfigurationReuseDialog: React.FC<ConfigurationReuseDialogProps> = props => {
  const { currentProject, projectKey } = useProject()
  const { user, token } = useAuth()
  const scope = currentProject && user && token ? `${currentProject.id}:${projectKey}:${user.id}:${token}:${props.sourceStudy.id}` : ''
  const liveScope = useRef(scope)
  liveScope.current = scope
  if (!scope || !currentProject || !token || !sameId(currentProject.id, props.sourceProject.id)) return null
  return <ReuseWorkspace key={scope} {...props} token={token} isScopeCurrent={() => liveScope.current === scope} />
}
export default ConfigurationReuseDialog
