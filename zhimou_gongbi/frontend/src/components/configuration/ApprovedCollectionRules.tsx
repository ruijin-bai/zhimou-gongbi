import { useEffect, useRef, useState } from 'react'
import { Alert, Box, Button, Checkbox, FormControlLabel, MenuItem, Stack, TextField, Typography } from '@mui/material'
import client from '../../api/client'
import { useAuthContext } from '../../store/AuthContext'

type Payload = { require_capture_time: boolean; required_daily_fields: string[]; timezone: string; cutoff: string }
type Row = { id: string; author_id: string; version: number; status: string; payload: Payload; events: { action: string; at: string; note: string }[] }
type Rules = { active: { id: string | null; version: number | null; payload: Payload }; changes: Row[] }
const defaults: Payload = { require_capture_time: false, required_daily_fields: [], timezone: 'Asia/Shanghai', cutoff: '18:00' }
const fields = [['work_task_id', '施工任务'], ['quantity_done', '工程量'], ['personnel_count', '人员投入'], ['machinery_count', '机械投入'], ['images', '现场影像']]
const labels: Record<string, string> = { draft: '草稿', submitted: '待独立审批', rejected: '已驳回', applied: '已生效', create: '创建', edit: '修订', submit: '提交', approve: '批准', reject: '驳回' }
export default function ApprovedCollectionRules({ projectId }: { projectId: string }) {
  const { user } = useAuthContext()
  const [data, setData] = useState<Rules | null>(null)
  const [payload, setPayload] = useState<Payload>(defaults)
  const [editing, setEditing] = useState<Row | null>(null)
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [revision, setRevision] = useState(0)
  const lock = useRef(false)
  const mounted = useRef(true)
  const canManage = !!user && ['admin', 'manager', 'project_manager'].includes(user.role)
  useEffect(() => { mounted.current = true; return () => { mounted.current = false } }, [])
  useEffect(() => {
    let live = true
    setData(null); setError('')
    client.get(`/collection-report-rules/${projectId}`).then(r => {
      if (live) setData(r.data as Rules)
    }).catch(() => { if (live) setError('正式规则服务未就绪或没有查看权限，保存与审批已禁用。请确认后台及048迁移已就绪。') })
    return () => { live = false }
  }, [projectId, revision])
  const act = async (action: string, row?: Row) => {
    if (!data || !canManage || lock.current) return
    lock.current = true; setBusy(true); setError('')
    try {
      if (!row) await client.post(`/collection-report-rules/${projectId}`, { payload, note })
      else await client.post(`/collection-report-rules/changes/${row.id}/transition`, {
        expected_version: row.version, action, note, ...(action === 'edit' ? { payload } : {}),
      })
      if (mounted.current) { setEditing(null); setNote(''); setRevision(v => v + 1) }
    } catch (e) {
      if (mounted.current) setError((e as { response?: { data?: { message?: string } } }).response?.data?.message || '操作失败，请刷新核对版本后重试。')
    } finally { lock.current = false; if (mounted.current) setBusy(false) }
  }
  const disabled = !data || !canManage || busy
  return <Stack spacing={2} sx={{ p: 3 }}>
    <Typography variant="h6">正式采集与报告规则</Typography>
    <Alert severity="info">此处保存服务端草稿，由另一位管理人员独立审批后生效。与外面的本机模拟设置分开；不自动发布模拟配置。</Alert>
    {error && <Alert severity="error">{error}</Alert>}
    <Button disabled={busy} onClick={() => setRevision(v => v + 1)}>刷新服务与版本</Button>
    <Typography>当前口径：{data?.active.id ? `已批准 · 修订 ${data.active.version}` : data ? '沿用系统既有强制规则' : '待读取'}</Typography>
    {data && <Typography variant="body2">拍摄时间：{data.active.payload.require_capture_time ? '必填' : '沿用采集要求'}；日报附加必填：{fields.filter(([key]) => data.active.payload.required_daily_fields.includes(key)).map(([, title]) => title).join('、') || '无'}；周期：周一至周日／自然月。</Typography>}
    <Typography variant="subtitle1">{editing ? `修订草稿 · ${editing.version}` : '新规则草稿'}</Typography>
    <FormControlLabel control={<Checkbox disabled={disabled} checked={payload.require_capture_time} onChange={e => setPayload(p => ({ ...p, require_capture_time: e.target.checked }))} />} label="上传必须显式填写拍摄时间" />
    <Box>{fields.map(([key, title]) => <FormControlLabel key={key} label={`日报要求${title}`} control={<Checkbox disabled={disabled} checked={payload.required_daily_fields.includes(key)} onChange={e => setPayload(p => ({ ...p, required_daily_fields: e.target.checked ? [...p.required_daily_fields, key] : p.required_daily_fields.filter(v => v !== key) }))} />} />)}</Box>
    <Stack direction="row" spacing={1}>
      <TextField select label="时间口径" value={payload.timezone} disabled={disabled} onChange={e => setPayload(p => ({ ...p, timezone: e.target.value }))}><MenuItem value="Asia/Shanghai">北京时间</MenuItem><MenuItem value="Africa/Lagos">拉各斯时间</MenuItem></TextField>
      <TextField type="time" label="约定截止时间" value={payload.cutoff} disabled={disabled} onChange={e => setPayload(p => ({ ...p, cutoff: e.target.value }))} InputLabelProps={{ shrink: true }} />
    </Stack>
    <Alert severity="info">截止时间与时区保存到报告快照，供核对；本轮不启用自动调度、不按此时间删除已批准实绩。日报附加检查使用创建时的规则，历史日报与冻结报告保持原口径。</Alert>
    <TextField label="变更原因／审批意见（驳回必填）" value={note} onChange={e => setNote(e.target.value)} disabled={disabled} inputProps={{ maxLength: 500 }} />
    <Button variant="contained" disabled={disabled || !note.trim()} onClick={() => void act(editing ? 'edit' : 'create', editing || undefined)}>保存服务端草稿</Button>
    {editing && <Button disabled={busy} onClick={() => { setEditing(null); setPayload(defaults) }}>取消修订</Button>}
    {data?.changes.map(row => <Box key={row.id} sx={{ border: '1px solid #D8E7F4', borderRadius: 1, p: 2 }}>
      <Typography variant="subtitle2">{labels[row.status]} · 修订 {row.version} · {row.author_id === user?.id ? '我编制' : '其他编制人'}</Typography>
      <Typography variant="body2">拍摄时间 {row.payload.require_capture_time ? '必填' : '沿用既有'} · 附加必填 {fields.filter(([key]) => row.payload.required_daily_fields.includes(key)).map(([, title]) => title).join('、') || '无'} · {row.payload.timezone} {row.payload.cutoff}</Typography>
      {row.status === 'submitted' && <Typography variant="body2" sx={{ color: '#956000', my: 1 }}>与当前生效规则的差异：{[
        data.active.payload.require_capture_time !== row.payload.require_capture_time && '拍摄时间要求',
        JSON.stringify([...data.active.payload.required_daily_fields].sort()) !== JSON.stringify([...row.payload.required_daily_fields].sort()) && '日报附加必填项',
        data.active.payload.timezone !== row.payload.timezone && '时间口径',
        data.active.payload.cutoff !== row.payload.cutoff && '约定截止时间',
      ].filter(Boolean).join('、') || '无字段变化'}。批准时服务端再次检查基线与版本。</Typography>}
      <Typography variant="caption">{row.events.map(e => `${labels[e.action]} ${e.at} ${e.note}`).join('；')}</Typography>
      <Stack direction="row" spacing={1} sx={{ mt: 1 }}>
        {row.author_id === user?.id && ['draft', 'rejected'].includes(row.status) && <Button disabled={disabled} onClick={() => { setEditing(row); setPayload(row.payload); setNote('') }}>修订</Button>}
        {row.author_id === user?.id && row.status === 'draft' && <Button disabled={disabled} onClick={() => void act('submit', row)}>提交审批</Button>}
        {row.author_id !== user?.id && row.status === 'submitted' && <><Button disabled={disabled} onClick={() => void act('approve', row)}>批准并生效</Button><Button disabled={disabled || !note.trim()} onClick={() => void act('reject', row)}>驳回</Button></>}
      </Stack>
    </Box>)}
    <Typography variant="caption">批准实绩、来源去重、人工修改和冻结版本保护保持强制开启。自动整理触发待 AI 与自动化接入。</Typography>
  </Stack>
}
