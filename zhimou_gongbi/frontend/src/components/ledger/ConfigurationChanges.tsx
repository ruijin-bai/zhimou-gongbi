import { useEffect, useRef, useState } from 'react'
import { Alert, Box, Button, Stack, TextField, Typography } from '@mui/material'
import { configChangesApi, type ConfigChange } from '../../api/taskConfigChanges'
const labels: Record<string, string> = { draft: '草稿', submitted: '待独立审批', rejected: '已驳回', applied: '已生效', create: '创建', edit: '修订', submit: '提交', approve: '批准并生效', reject: '驳回' }
const fields: Record<string, string> = { process_name: '工序名称', unit: '单位', target_quantity: '目标量', unit_price: '单价', currency: '币种', price_basis: '价格依据', status: '任务状态' }
export default function ConfigurationChanges({ taskId, userId, revision, disabled, onEdit, onApplied, onReady }: {
  taskId: string; userId: string; revision: number; disabled: boolean
  onEdit: (row: ConfigChange) => void; onApplied: () => void
  onReady: (ready: boolean) => void
}) {
  const [rows, setRows] = useState<ConfigChange[]>([])
  const [error, setError] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [reload, setReload] = useState(0)
  const live = useRef(true)
  const lock = useRef(false)
  useEffect(() => { live.current = true; return () => { live.current = false } }, [])
  useEffect(() => {
    let active = true
    setRows([]); setError(''); onReady(false)
    configChangesApi.list(taskId).then(r => { if (active) { setRows(r.data); onReady(true) } })
      .catch(() => { if (active) setError('配置审批服务暂不可用，尚不能保存或提交草稿。请确认后台版本已更新后刷新重试。') })
    return () => { active = false }
  }, [taskId, revision, reload, onReady])
  const act = async (row: ConfigChange, action: string) => {
    if (disabled || lock.current) return
    lock.current = true; setBusy(true); setError('')
    try {
      await configChangesApi.action(row, action, note)
      if (!live.current) return
      setNote(''); setReload(v => v + 1)
      if (action === 'approve') onApplied()
    } catch (e) {
      if (live.current) setError((e as { response?: { data?: { message?: string } } }).response?.data?.message || '操作失败，请刷新核对版本后重试。')
    } finally { lock.current = false; if (live.current) setBusy(false) }
  }
  return <Stack spacing={1} sx={{ mt: 3 }}>
    <Typography variant="h6">配置草稿与审批记录</Typography>
    <Alert severity="info">保存草稿不生效。由另一位具备计划管理权限的人员审批；批准前再次检查现行配置，历史实绩保留原口径。</Alert>
    {error && <Alert severity="error">{error}</Alert>}
    <Button disabled={busy || disabled} onClick={() => setReload(v => v + 1)}>刷新版本记录</Button>
    <TextField label="审批意见（驳回必填）" value={note} onChange={e => setNote(e.target.value)} disabled={busy || disabled} inputProps={{ maxLength: 500 }} />
    {rows.map(row => <Box key={row.id} sx={{ border: '1px solid #D8E7F4', p: 2, borderRadius: 1 }}>
      <Typography variant="subtitle2">{labels[row.status] || row.status} · 修订 {row.version} · {row.author_id === userId ? '我编制' : '其他编制人'}</Typography>
      <Typography variant="body2">原因：{row.payload.reason}</Typography>
      {Object.entries(row.payload.task || {}).filter(([key]) => key !== 'reason').map(([key, value]) => <Typography key={key} variant="body2">{fields[key] || key}：{String(row.baseline.task[key] ?? '未配置')} → {String(value ?? '未配置')}</Typography>)}
      {row.payload.mapping && <Typography variant="body2">计划作业：{row.payload.mapping.p6_task_id} · 拟分配 {Number(row.payload.mapping.allocation_ratio) * 100}%</Typography>}
      {row.payload.remove_mapping_id && <Typography variant="body2">拟取消关联：{row.payload.remove_mapping_id}，保留历史版本。</Typography>}
      <Stack direction="row" spacing={1} sx={{ mt: 1 }}>
        {row.author_id === userId && ['draft', 'rejected'].includes(row.status) && <Button disabled={disabled || busy} onClick={() => onEdit(row)}>载入修订</Button>}
        {row.author_id === userId && row.status === 'draft' && <Button disabled={disabled || busy} onClick={() => void act(row, 'submit')}>提交独立审批</Button>}
        {row.author_id !== userId && row.status === 'submitted' && <><Button variant="contained" disabled={disabled || busy} onClick={() => void act(row, 'approve')}>批准并生效</Button><Button disabled={disabled || busy || !note.trim()} onClick={() => void act(row, 'reject')}>驳回</Button></>}
      </Stack>
      <details><summary>版本与审批历史</summary>{row.events.map((e, i) => <Typography key={i} variant="caption" display="block">{e.at} · {labels[e.action] || e.action} · {e.actor_id}{e.detail?.note ? ` · ${e.detail.note}` : ''}</Typography>)}</details>
    </Box>)}
    {!rows.length && !error && <Typography variant="body2">暂无配置变更草稿</Typography>}
  </Stack>
}
