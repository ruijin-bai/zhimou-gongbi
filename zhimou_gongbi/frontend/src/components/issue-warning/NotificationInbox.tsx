import { useCallback, useEffect, useRef, useState } from 'react'
import { Alert, Badge, Button, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, Pagination, Paper, Stack, Typography } from '@mui/material'
import NotificationsNoneIcon from '@mui/icons-material/NotificationsNone'
import { useNavigate } from 'react-router-dom'
import { notificationsApi, type InboxMessage, type InboxPage } from '../../api/notifications'
import { useUIContext } from '../../store/UIContext'
import { closureError, useClosureContext } from './closureContext'

export default function NotificationInbox() {
  const { key, projectId, isCurrent } = useClosureContext()
  const { requestNavigation } = useUIContext()
  const navigate = useNavigate()
  const [openScope, setOpenScope] = useState('')
  const [page, setPage] = useState(1)
  const [data, setData] = useState<{ scope: string; value: InboxPage } | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  const [loading, setLoading] = useState(false)
  const request = useRef(0)
  const currentData = data?.scope === key ? data.value : null
  const load = useCallback(async () => {
    const seq = ++request.current
    if (!projectId || !isCurrent(key)) return
    setLoading(true)
    try {
      const res = await notificationsApi.list(projectId, page)
      if (!isCurrent(key) || seq !== request.current) return
      if (res.data.items.some(message => message.project_id !== projectId)) throw new Error('收件箱返回了其他项目消息')
      setData({ scope: key, value: res.data }); setError('')
    } catch (e) { if (isCurrent(key) && seq === request.current) { setData(null); setError(closureError(e, '站内信读取失败')) } }
    finally { if (isCurrent(key) && seq === request.current) setLoading(false) }
  }, [key, projectId, page, isCurrent])
  useEffect(() => { setOpenScope(''); setPage(1); setData(null); setError(''); setBusy(''); return () => { request.current += 1 } }, [key])
  useEffect(() => { void load() }, [load])
  const read = async (message: InboxMessage) => {
    if (!projectId || !isCurrent(key) || message.project_id !== projectId) return
    setBusy(message.id); setError('')
    try { await notificationsApi.read(message.id, projectId); if (isCurrent(key)) void load() }
    catch (e) { if (isCurrent(key)) setError(closureError(e, '标记已读失败')) }
    finally { if (isCurrent(key)) setBusy('') }
  }
  const openRecord = (message: InboxMessage) => {
    if (!isCurrent(key) || message.project_id !== projectId) return
    const issueId = message.payload.issue_id
    const warningId = message.warning_id || message.payload.warning_id || message.payload.warning_ids?.[0]
    const route = issueId ? `/issues?issue_id=${encodeURIComponent(issueId)}` : warningId ? `/project-control/warnings?warning_id=${encodeURIComponent(warningId)}` : ''
    if (route) requestNavigation(() => { if (isCurrent(key)) { setOpenScope(''); navigate(route) } })
  }
  return <>
    <IconButton aria-label="本人站内信" disabled={!projectId} onClick={() => { setOpenScope(key); void load() }} sx={{ color: '#1565A0' }}><Badge badgeContent={currentData?.unread || 0} color="error" max={99}><NotificationsNoneIcon /></Badge></IconButton>
    <Dialog open={openScope === key} onClose={() => setOpenScope('')} fullWidth maxWidth="sm">
      <DialogTitle>本人站内信</DialogTitle><DialogContent dividers sx={{ overflowWrap: 'anywhere' }}><Stack spacing={1.5}>
        <Typography variant="body2" color="text.secondary">仅当前项目发送给本人的已投递通知 · 未读 {currentData?.unread ?? '—'} 条</Typography>
        {error && <Alert severity="error">{error}</Alert>}{loading && <Typography variant="body2">读取中…</Typography>}
        {!loading && currentData?.items.length === 0 && <Typography variant="body2">暂无站内信</Typography>}
        {currentData?.items.map(message => <Paper key={message.id} variant="outlined" sx={{ p: 1.5, bgcolor: message.read_at ? '#fff' : '#F5F8FB' }}>
          <Typography variant="subtitle2">{message.payload.title || '整改或预警通知'}</Typography><Typography variant="caption" color="text.secondary">{message.read_at ? '已读' : '未读'} · 第 {message.payload.round ?? '—'} 轮 · {message.delivered_at?.slice(0, 16).replace('T', ' ') || '未注明时间'}</Typography>
          {(message.payload.reason || message.payload.note) && <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', mt: 0.5 }}>{message.payload.reason || message.payload.note}</Typography>}
          <Stack direction="row" gap={1} flexWrap="wrap">{!message.read_at && <Button size="small" disabled={!!busy} onClick={() => read(message)}>{busy === message.id ? '保存中…' : '标为已读'}</Button>}{(message.payload.issue_id || message.warning_id || message.payload.warning_id || message.payload.warning_ids?.length) && <Button size="small" onClick={() => openRecord(message)}>查看事项</Button>}</Stack>
        </Paper>)}
        <Pagination count={Math.max(1, Math.ceil((currentData?.total || 0) / 20))} page={page} onChange={(_, value) => setPage(value)} size="small" />
      </Stack></DialogContent><DialogActions><Button onClick={load} disabled={loading}>刷新收件箱</Button><Button onClick={() => setOpenScope('')}>关闭</Button></DialogActions>
    </Dialog>
  </>
}
