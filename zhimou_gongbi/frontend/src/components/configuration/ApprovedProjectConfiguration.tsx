import { useEffect, useRef, useState } from 'react'
import { Alert, Button, Checkbox, FormControlLabel, MenuItem, Stack, TextField, Typography } from '@mui/material'
import client from '../../api/client'
import { useAuthContext } from '../../store/AuthContext'
import { useProject } from '../../store/ProjectContext'
import { useUIContext } from '../../store/UIContext'

type Kind = 'progress' | 'approval' | 'template'
type Field = { key: string; label: string; field_type: string; required: boolean; unit: string | null; aggregation: string }
type Payload = { percent_gap_pp?: number; approved_actuals_only?: true; evidence_required_for_closure?: true; daily_approver_ids?: string[]; independent_approval?: true; platform_permissions_ceiling?: true; name?: string; sections?: Field[]; preserve_history?: true }
type Row = { id: string; author_id: string; version: number; status: string; payload: Payload; baseline?: { id: string | null; version: number | null; status: string }; diff: Record<string, { before: unknown; after: unknown }> | null; current_diff?: Record<string, { before: unknown; after: unknown }>; events: { action: string; note?: string; at: string; source_id?: string }[] }
type Data = { active: { id: string | null; version: number | null; payload: Payload | null }; changes: Row[]; total: number }
const names = { progress: '进度与预警规则', approval: '权限与审批', template: '模板与推广' }
const labels: Record<string, string> = { draft: '草稿', submitted: '待独立审批', rejected: '已驳回', applied: '已生效', create: '创建', edit: '修订', submit: '提交', approve: '批准', reject: '驳回', copy: '目标项目复制草稿' }
const fieldNames: Record<string, string> = { percent_gap_pp: '落后阈值', approved_actuals_only: '实绩口径', evidence_required_for_closure: '闭合依据', daily_approver_ids: '指定审批人', independent_approval: '独立审批', platform_permissions_ceiling: '权限上限', name: '模板名称', sections: '字段配置', preserve_history: '历史保留' }
const describe = (p: Payload) => p.percent_gap_pp !== undefined ? `进度落后超过${p.percent_gap_pp}个百分点触发，批准实绩与独立复查保持强制` : p.daily_approver_ids ? `指定${p.daily_approver_ids.length}位审批人；独立审批与平台权限上限强制` : `模板：${p.name}；字段：${p.sections?.map(v => v.label + (v.required ? '（必填）' : '')).join('、')}`
const field = (): Field => ({ key: 'process', label: '施工内容', field_type: 'textarea', required: false, unit: null, aggregation: 'none' })
const defaults = (kind: Kind): Payload => kind === 'progress' ? { percent_gap_pp: 10, approved_actuals_only: true, evidence_required_for_closure: true } : kind === 'approval' ? { daily_approver_ids: [], independent_approval: true, platform_permissions_ceiling: true } : { name: '', sections: [field()], preserve_history: true }

export default function ApprovedProjectConfiguration({ projectId, kind }: { projectId: string; kind: Kind }) {
  const { setUnsavedChanges } = useUIContext()
  const lock = useRef(false), mounted = useRef(true)
  const [baseline, setBaseline] = useState(() => JSON.stringify(defaults(kind)))
  const { user } = useAuthContext(), { projects } = useProject()
  const [data, setData] = useState<Data | null>(null), [payload, setPayload] = useState<Payload>(() => defaults(kind))
  const [editing, setEditing] = useState<Row | null>(null), [note, setNote] = useState(''), [target, setTarget] = useState('')
  const dirty = baseline !== JSON.stringify(payload) || !!note.trim()
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; setUnsavedChanges(false) } }, [setUnsavedChanges])
  const [error, setError] = useState(''), [notice, setNotice] = useState(''), [busy, setBusy] = useState(false), [page, setPage] = useState(1), [revision, setRevision] = useState(0)
  const [people, setPeople] = useState<{ id: string; name: string }[]>([])
  useEffect(() => { let live = true; if (kind === 'approval') client.get(`/project-configuration/eligible-approvers/${projectId}`).then(r => { if (live) setPeople(r.data as { id: string; name: string }[]) }).catch(() => { if (live) setError('无法读取审批人员，请刷新后重试。') }); return () => { live = false } }, [projectId, kind])
  const canManage = !!user && ['admin', 'manager', 'project_manager'].includes(user.role)
  useEffect(() => {
    let live = true
    setData(null)
    client.get(`/project-configuration/${projectId}/${kind}`, { params: { page } }).then(r => { if (live) { setData(r.data as Data); setError('') } }).catch(() => { if (live) setError('正式配置服务未就绪或无权限，保存与审批禁用。') })
    return () => { live = false }
  }, [projectId, kind, page, revision])
  const act = async (action: string, row?: Row) => {
    if (lock.current || !data || !canManage) return false
    lock.current = true
    setBusy(true); setError(''); setNotice('')
    try {
      if (action === 'copy' && row) await client.post(`/project-configuration/templates/${row.id}/copy`, { target_project_id: target, note })
      else if (row) await client.post(`/project-configuration/changes/${row.id}/transition`, { expected_version: row.version, action, note, ...(action === 'edit' ? { payload } : {}) })
      else await client.post(`/project-configuration/${projectId}/${kind}`, { payload, note })
      if (!mounted.current) return true
      if (action === 'create' || action === 'edit') setBaseline(JSON.stringify(payload))
      setNotice(action === 'copy' ? '目标项目服务端草稿已创建，需在目标项目重新审批。' : action === 'approve' ? '已独立批准，后续请求使用新规则；历史事实不回写。' : '已保存服务端；草稿和提交均不生效。')
      setEditing(null); setNote(''); setRevision(v => v + 1)
      return true
    } catch (e) { if (mounted.current) setError((e as { response?: { data?: { message?: string } } }).response?.data?.message || '操作失败，请刷新核对版本。'); return false }
    finally { lock.current = false; if (mounted.current) setBusy(false) }
  }
  useEffect(() => { setUnsavedChanges(dirty, async () => act(editing ? 'edit' : 'create', editing || undefined)); return () => { setUnsavedChanges(false) } }, [dirty, payload, note, editing, data, canManage, setUnsavedChanges])
  const disabled = !data || !canManage || busy
  const editField = (index: number, patch: Partial<Field>) => setPayload(p => ({ ...p, sections: p.sections?.map((v, i) => i === index ? { ...v, ...patch } : v) }))
  return <Stack spacing={2} sx={{ p: 3 }}>
    <Typography variant="h6">正式{names[kind]}</Typography>
    <Alert severity="info">服务端草稿、版本差异与独立审批。演示配置不会自动带入。{kind === 'progress' ? '当前接通分项正式进度偏差阈值，证据不足单列；基线与权重沿用已确认计划口径。' : kind === 'approval' ? '指定人员必须已有平台日报审批权限且属于当前项目；规则只收紧后续新日报的审批人范围，不授予新权限。未指定名单时沿用平台权限。' : '已批准字段模板用于后续新日报；推广仅创建目标草稿，不复制成员、密钥、业务资料或自动启用规则。'}</Alert>
    {error && <Alert severity="error">{error}</Alert>}{notice && <Alert severity="success">{notice}</Alert>}
    <Button onClick={() => setRevision(v => v + 1)} disabled={busy}>刷新配置与版本</Button>
    <Typography>当前配置：{data?.active.id ? `已批准 · 修订${data.active.version}` : '沿用既有系统规则'}</Typography>
    {data?.active.payload && <Typography variant="body2">{describe(data.active.payload)}</Typography>}
    <Typography variant="subtitle1">{editing ? `修订草稿 · ${editing.version}` : '新服务端草稿'}</Typography>
    {kind === 'progress' && <TextField label="进度落后阈值（百分点，超过触发）" type="number" value={payload.percent_gap_pp} disabled={disabled} onChange={e => setPayload(p => ({ ...p, percent_gap_pp: Number(e.target.value) }))} />}
    {kind === 'approval' && <Stack>{people.map(person => <FormControlLabel key={person.id} label={person.name} control={<Checkbox disabled={disabled} checked={payload.daily_approver_ids?.includes(person.id) || false} onChange={e => setPayload(p => ({ ...p, daily_approver_ids: e.target.checked ? [...(p.daily_approver_ids || []), person.id] : p.daily_approver_ids?.filter(id => id !== person.id) }))} />} />)}<Typography variant="caption">仅列当前项目已有日报审批权限的有效成员；空名单沿用平台权限。</Typography></Stack>}
    {kind === 'template' && <><TextField label="正式模板名称" value={payload.name} disabled={disabled} onChange={e => setPayload(p => ({ ...p, name: e.target.value }))} />{payload.sections?.map((v, i) => <Stack key={i} spacing={1} sx={{ border: '1px solid #D8E7F4', p: 2 }}><TextField label="字段编码" value={v.key} disabled={disabled} onChange={e => editField(i, { key: e.target.value })} /><TextField label="字段名称" value={v.label} disabled={disabled} onChange={e => editField(i, { label: e.target.value })} /><TextField select label="字段类型" value={v.field_type} disabled={disabled} onChange={e => editField(i, { field_type: e.target.value })}>{[['text', '单行文本'], ['textarea', '多行说明'], ['number', '数值']].map(([key, label]) => <MenuItem key={key} value={key}>{label}</MenuItem>)}</TextField><FormControlLabel label="必填" control={<Checkbox checked={v.required} disabled={disabled} onChange={e => editField(i, { required: e.target.checked })} />} /><Button disabled={disabled || payload.sections?.length === 1} onClick={() => setPayload(p => ({ ...p, sections: p.sections?.filter((_, n) => n !== i) }))}>删除字段</Button></Stack>)}<Button disabled={disabled || (payload.sections?.length || 0) >= 50} onClick={() => setPayload(p => ({ ...p, sections: [...(p.sections || []), { ...field(), key: '', label: '' }] }))}>添加字段</Button></>}
    <TextField label="变更原因／审批意见（驳回必填）" value={note} disabled={disabled} onChange={e => setNote(e.target.value)} inputProps={{ maxLength: 500 }} />
    <Button variant="contained" disabled={disabled || !note.trim()} onClick={() => void act(editing ? 'edit' : 'create', editing || undefined)}>保存服务端配置草稿</Button>
    {data?.changes.map(row => <Stack key={row.id} spacing={1} sx={{ p: 2, border: '1px solid #D8E7F4', borderRadius: 1 }}>
      <Typography>{labels[row.status]} · 修订{row.version} · {row.author_id === user?.id ? '我编制' : '其他编制人'}</Typography>
      <Typography variant="body2">原基线差异：{row.diff == null ? '原基线不可用，无法核对' : Object.keys(row.diff).map(k => fieldNames[k] || k).join('、') || '无字段变化'}{row.baseline?.status === 'initial' ? '（首次配置修订）' : row.baseline?.version ? `（基线修订${row.baseline.version}）` : ''}</Typography>
      <Typography variant="caption">与当前生效版本差异：{row.current_diff === undefined ? '未提供比较结果' : Object.keys(row.current_diff).map(k => fieldNames[k] || k).join('、') || '无字段变化'}；原基线差异保留历史变更含义。</Typography>
      <Typography variant="body2">{describe(row.payload)}</Typography>
      {row.events.map((e, i) => <Typography key={i} variant="caption">{labels[e.action] || e.action} · {e.at} · {e.note || ''}{e.source_id ? ` · 来源版本 ${e.source_id}` : ''}</Typography>)}
      <Stack direction="row" spacing={1}>
        {row.author_id === user?.id && ['draft', 'rejected'].includes(row.status) && <Button disabled={disabled} onClick={() => { setEditing(row); setPayload(row.payload); setBaseline(JSON.stringify(row.payload)); setNote('') }}>修订配置</Button>}
        {row.author_id === user?.id && row.status === 'draft' && <Button disabled={disabled} onClick={() => void act('submit', row)}>提交独立审批</Button>}
        {row.author_id !== user?.id && row.status === 'submitted' && <><Button disabled={disabled} onClick={() => void act('approve', row)}>批准并生效</Button><Button disabled={disabled || !note.trim()} onClick={() => void act('reject', row)}>驳回配置</Button></>}
      </Stack>
      {kind === 'template' && row.status === 'applied' && <Stack spacing={1}><TextField select label="推广目标项目" value={target} onChange={e => setTarget(e.target.value)} disabled={disabled}>{projects.filter(p => p.id !== projectId).map(p => <MenuItem key={p.id} value={p.id}>{p.name}</MenuItem>)}</TextField><Button disabled={disabled || !target || !note.trim()} onClick={() => void act('copy', row)}>创建目标项目草稿</Button></Stack>}
    </Stack>)}
    <Stack direction="row" spacing={1}><Button disabled={busy || page === 1} onClick={() => setPage(p => p - 1)}>上一页</Button><Typography>第{page}页 · 共{data?.total ?? '—'}条</Typography><Button disabled={busy || page * 20 >= (data?.total || 0)} onClick={() => setPage(p => p + 1)}>下一页</Button></Stack>
  </Stack>
}
