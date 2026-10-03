import { useCallback, useEffect, useRef, useState } from 'react'
import { Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Stack, TextField, Typography } from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { warningsApi, type OutboxItem, type OutboxResult } from '../../api/warnings'
import { useUIContext } from '../../store/UIContext'
import { canManageWarnings } from '../../utils/warningDesk'
import { closureError, useClosureContext } from './closureContext'

const channelNames: Record<string, string> = { in_app: '站内通知', webhook: '项目通知网关' }
const statusNames: Record<string, string> = { pending: '待投递', failed: '投递失败', delivered: '已投递' }
const channelStateNames: Record<string, string> = { disabled: '未启用', not_configured: '待配置', configured: '已配置', invalid: '配置无效' }
const channelName = (channel: string) => channelNames[channel] || channel
const statusName = (status: string) => statusNames[status] || status
const channelStateName = (state: string) => channelStateNames[state] || '状态信息未获取'
const count = (value: unknown): number | undefined => typeof value === 'number' && Number.isInteger(value) && value >= 0 ? value : undefined
const time = (value: string | null) => value ? value.slice(0, 19).replace('T', ' ') : '未安排'
type RetryDraft = { scope: string; id: string; note: string; busy: boolean; error: string }

export default function NotificationDeliveryPanel({ refreshKey = 0 }: { refreshKey?: number }) {
  const { key, projectId, user, isCurrent } = useClosureContext()
  const { showSnackbar } = useUIContext()
  const canManage = canManageWarnings(user?.role)
  const [result, setResult] = useState<{ scope: string; refreshKey: number; data: OutboxResult | null; loading: boolean; error: string }>({ scope: '', refreshKey: -1, data: null, loading: false, error: '' })
  const [expandedScope, setExpandedScope] = useState('')
  const [draft, setDraft] = useState<RetryDraft | null>(null)
  const request = useRef(0)
  const loading = !!projectId && canManage && (result.scope !== key || result.refreshKey !== refreshKey || result.loading)
  const data = result.scope === key && !loading ? result.data : null
  const error = result.scope === key && !loading ? result.error : ''
  const currentDraft = draft?.scope === key && canManage ? draft : null
  const retryItem = data?.items.find(item => item.id === currentDraft?.id)
  const retryAllowed = (item: OutboxItem | undefined) => !!item && item.status === 'failed' && !!item.warning_id && count(item.attempt) !== undefined

  const load = useCallback(async () => {
    const seq = ++request.current
    if (!projectId || !canManage || !isCurrent(key)) return
    setResult({ scope: key, refreshKey, data: null, loading: true, error: '' })
    try {
      const response = await warningsApi.outbox(projectId)
      if (!isCurrent(key) || seq !== request.current) return
      if (!response.data || !Array.isArray(response.data.items)) throw new Error('通知投递返回格式不完整')
      setResult({ scope: key, refreshKey, data: response.data, loading: false, error: '' })
    } catch (cause) {
      if (isCurrent(key) && seq === request.current) setResult({ scope: key, refreshKey, data: null, loading: false, error: cause instanceof Error ? cause.message : '读取失败' })
    }
  }, [key, projectId, canManage, isCurrent, refreshKey])
  useEffect(() => { setExpandedScope(''); setDraft(null) }, [key])
  useEffect(() => {
    void load()
    return () => { request.current += 1 }
  }, [key, load, refreshKey])

  const requeue = async () => {
    if (!currentDraft || !projectId || !retryAllowed(retryItem) || currentDraft.busy || !isCurrent(key)) return
    const note = currentDraft.note.trim()
    if (!note || note.length > 500) return
    const item = retryItem!
    setDraft(current => current?.scope === key ? { ...current, busy: true, error: '' } : current)
    try {
      await warningsApi.retryOutbox(item.id, projectId, { expected_attempt: item.attempt, note })
      if (!isCurrent(key)) return
      setDraft(null)
      showSnackbar('已重新排队，等待后台投递；本次操作没有立即发送。', 'info')
      void load()
    } catch (cause) {
      if (!isCurrent(key)) return
      setDraft(current => current?.scope === key ? { ...current, busy: false, error: closureError(cause, '重新排队失败') } : current)
      const code = (cause as { code?: number; response?: { status?: number } })?.code || (cause as { response?: { status?: number } })?.response?.status
      if (code === 409) void load()
    } finally {
      if (isCurrent(key)) setDraft(current => current?.scope === key ? { ...current, busy: false } : current)
    }
  }

  if (!canManage) return null
  return <Box data-testid="notification-delivery-panel" sx={{ mt: 1.25, pt: 1.25, borderTop: '1px solid #E2E8F0', minWidth: 0, overflowWrap: 'anywhere' }}>
    <Typography variant="subtitle2" sx={{ color: '#1565A0', mb: .75 }}>通知投递</Typography>
    {!projectId ? <Typography variant="body2" color="text.secondary">选择项目后查看通知投递。</Typography> : loading ? <Stack direction="row" gap={1} alignItems="center"><CircularProgress size={16} /><Typography variant="body2">核对当前项目通知投递…</Typography></Stack> : error ? <Alert severity="warning" action={<Button size="small" onClick={() => void load()}>刷新通知</Button>}>通知投递暂不可用：{error}</Alert> : data && <>
      <Stack direction="row" gap={1} flexWrap="wrap" aria-label="当前项目完整投递统计">
        {([['pending', '待发'], ['failed', '失败'], ['delivered', '已投递'], ['retrying', '重试中']] as const).map(([field, label]) => <Typography key={field} variant="body2" sx={{ color: field === 'failed' && (count(data.counts?.failed) || 0) > 0 ? '#B42318' : '#1F2933', fontWeight: 600 }}>{label} {count(data.counts?.[field]) ?? (field === 'pending' ? count(data.pending) : undefined) ?? '—'}</Typography>)}
      </Stack>
      {!data.counts && <Typography variant="caption" color="warning.main" sx={{ display: 'block', mt: .5 }}>完整投递统计信息未获取；待发之外的数量尚不明确。</Typography>}
      <Stack direction="row" gap={.75} flexWrap="wrap" sx={{ mt: .75 }}>
        {data.channels?.length ? data.channels.map(channel => <Chip key={channel.channel} size="small" variant="outlined" color={channel.state === 'invalid' ? 'warning' : 'default'} label={`${channelName(channel.channel)} · ${channelStateName(channel.state)} · 目标 ${count(channel.target_count) ?? '—'}`} />) : <Typography variant="caption" color="warning.main">外部渠道信息未获取。</Typography>}
      </Stack>
      <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: .5 }}>配置状态不代表已发送；已投递不代表收件人已读。</Typography>
      {data.scheduler_enabled === false ? <Typography variant="caption" color="warning.main" sx={{ display: 'block' }}>后台自动投递未启用，排队后等待后台投递。</Typography> : data.scheduler_enabled === undefined && <Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>后台调度状态信息未获取。</Typography>}
      {data.channels?.some(channel => channel.state !== 'configured') && <Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>外部渠道未启用或未正确配置时不会发送；重新排队只保留待投递记录。</Typography>}
      <Accordion disableGutters elevation={0} expanded={expandedScope === key} onChange={(_, expanded) => setExpandedScope(expanded ? key : '')} sx={{ bgcolor: 'transparent', '&:before': { display: 'none' } }}>
        <AccordionSummary expandIcon={<ExpandMoreIcon />} sx={{ px: 0, minHeight: 36, '& .MuiAccordionSummary-content': { my: .75 } }}><Typography variant="body2">投递明细（显示 {data.items.length}{count(data.total) !== undefined ? ` / 共 ${data.total}` : ''} 条）</Typography></AccordionSummary>
        <AccordionDetails sx={{ px: 0, pt: 0, pb: .5 }}>
          {count(data.total) !== undefined && data.total! > data.items.length && <Typography variant="caption" color="text.secondary">明细仅显示最近 {data.items_limit ?? data.items.length} 条；上方统计覆盖当前项目完整队列。</Typography>}
          {!data.items.length && <Typography variant="body2" color="text.secondary">当前明细没有投递记录。</Typography>}
          <Box role="list" aria-label="通知投递明细">{data.items.map(item => <Box role="listitem" key={item.id} data-testid={`delivery-${item.id}`} sx={{ py: 1, borderBottom: '1px solid #EEF2F6', minWidth: 0 }}>
            <Stack direction="row" gap={1} flexWrap="wrap" alignItems="center"><Typography variant="body2" fontWeight={600}>{channelName(item.channel)}</Typography><Chip size="small" variant="outlined" color={item.status === 'failed' ? 'warning' : 'default'} label={statusName(item.status)} /><Typography variant="caption" color="text.secondary">尝试 {count(item.attempt) ?? '—'} 次</Typography>{retryAllowed(item) && <Button size="small" onClick={() => setDraft({ scope: key, id: item.id, note: '', busy: false, error: '' })}>重新排队</Button>}</Stack>
            <Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>收件人引用：{item.recipient_ref || '未登记'} · 下一次：{time(item.next_attempt_at)}</Typography>
            {item.receipt && <Typography variant="caption" sx={{ display: 'block', whiteSpace: 'pre-wrap' }}>投递回执：{item.receipt}</Typography>}
            {item.last_error && <Typography variant="caption" color="warning.main" sx={{ display: 'block', whiteSpace: 'pre-wrap' }}>失败原因：{item.last_error}</Typography>}
            {item.status === 'failed' && !item.warning_id && <Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>该通知未关联预警，不能从此页重新排队。</Typography>}
          </Box>)}</Box>
        </AccordionDetails>
      </Accordion>
    </>}
    <Dialog open={!!currentDraft} onClose={() => { if (!currentDraft?.busy) setDraft(null) }} fullWidth maxWidth="xs">
      <DialogTitle>重新排队</DialogTitle><DialogContent dividers><Stack gap={1.5}>
        <Typography variant="body2">本操作只重新排队，交由后台投递，不会立即发送。</Typography>
        {data?.scheduler_enabled === false && <Typography variant="body2" color="warning.main">后台自动投递未启用，排队后仍须等待后台投递。</Typography>}
        {retryItem && retryItem.channel !== 'in_app' && data?.channels?.some(channel => channel.channel === retryItem.channel && channel.state !== 'configured') && <Typography variant="body2" color="warning.main">外部渠道尚未启用或未正确配置，重新排队后也不会发送。</Typography>}
        {loading && <Typography variant="body2">正在刷新当前记录，原因草稿已保留。</Typography>}
        {!loading && data && !retryAllowed(retryItem) && <Typography variant="body2" color="warning.main">当前记录已不是可重排的失败预警通知，请核对最新明细。</Typography>}
        {currentDraft?.error && <Alert severity="warning">{currentDraft.error}</Alert>}
        <TextField fullWidth size="small" multiline minRows={2} label="重排原因" value={currentDraft?.note || ''} disabled={currentDraft?.busy} inputProps={{ maxLength: 500 }} helperText="写明重新排队原因，最多500字。" onChange={event => setDraft(current => current?.scope === key ? { ...current, note: event.target.value } : current)} />
      </Stack></DialogContent><DialogActions><Button disabled={currentDraft?.busy} onClick={() => setDraft(null)}>取消</Button><Button variant="contained" disabled={loading || !retryAllowed(retryItem) || !currentDraft?.note.trim() || currentDraft.busy} onClick={() => void requeue()}>{currentDraft?.busy ? '排队中…' : '确认重新排队'}</Button></DialogActions>
    </Dialog>
  </Box>
}
