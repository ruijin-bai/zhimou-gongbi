import React, { useCallback, useEffect, useRef, useState } from 'react'
import { Alert, Box, Button, CircularProgress, MenuItem, Paper, Stack, TextField, Typography } from '@mui/material'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { captureApi } from '../../api/captureRecords'
import type { CaptureItem, CaptureRecord } from '../../types/capture'
import { useAuth } from '../../hooks/useAuth'
import { useProject } from '../../store/ProjectContext'
import { useUIContext } from '../../store/UIContext'
import { withReturnContext } from '../../utils/returnContext'

type Risk = 'low' | 'medium' | 'high' | 'critical'
type Confirmation = Parameters<typeof captureApi.confirmClue>[2]
const riskNames: Record<Risk, string> = { low: '低', medium: '中', high: '高', critical: '紧急' }
const CaptureClueQueue: React.FC = () => {
  const { user, token, canReview } = useAuth(), { currentProject, projectKey } = useProject()
  const navigate = useNavigate(), [params] = useSearchParams(), { requestNavigation, setUnsavedChanges } = useUIContext()
  const [page, setPage] = useState(1), [loading, setLoading] = useState(false), [busy, setBusy] = useState(false)
  const [error, setError] = useState(''), [notice, setNotice] = useState(''), [issueId, setIssueId] = useState('')
  const [snapshot, setSnapshot] = useState<{ scope: string; records: CaptureRecord[]; total: number } | null>(null)
  const [choice, setChoice] = useState<{ scope: string; record: CaptureRecord; item: CaptureItem; title: string; risk: Risk | '' } | null>(null)
  const scope = `${user?.id}:${token}:${currentProject?.id}:${projectKey}:${page}`
  const scopeRef = useRef(scope); scopeRef.current = scope
  const seq = useRef(0), busyRef = useRef(false), attempt = useRef<{ scope: string; itemId: string; body: Confirmation } | null>(null)
  const current = snapshot?.scope === scope ? snapshot : null, selected = choice?.scope === scope ? choice : null
  const from = `/dashboard?${params}`
  const goIssue = (id: string) => requestNavigation(() => navigate(withReturnContext(`/issues?focus=${id}`, from)))
  const load = useCallback(async () => {
    if (!token || !currentProject) return
    const serial = ++seq.current; setLoading(true); setError('')
    try {
      const result = await captureApi.list(token, currentProject.id, 'pending_clue', !canReview, page)
      if (result.items.some(record => record.project_id !== currentProject.id)) throw new Error('线索结果与当前项目不一致')
      if (!canReview && result.items.some(record => record.created_by !== user?.id)) throw new Error('线索结果与当前作者不一致')
      if (scopeRef.current === scope && serial === seq.current) setSnapshot({ scope, records: result.items, total: result.total })
    } catch (e) { if (scopeRef.current === scope && serial === seq.current) { setSnapshot(null); setError(e instanceof Error ? e.message : '线索读取失败') } }
    finally { if (scopeRef.current === scope && serial === seq.current) setLoading(false) }
  }, [scope, token, currentProject?.id, page, canReview, user?.id])
  useEffect(() => { void load(); setChoice(null); setNotice(''); setIssueId(''); attempt.current = null; return () => { ++seq.current } }, [load])
  useEffect(() => { setUnsavedChanges(!!selected || busy, undefined, busy ? { blocked: true, message: '正在核对线索登记回执，请稍候' } : undefined); return () => setUnsavedChanges(false) }, [selected, busy, setUnsavedChanges])
  const confirm = async () => {
    if (!token || !selected?.risk || !selected.title.trim() || busyRef.current) return
    const local = selected
    const saved = attempt.current
    const body: Confirmation = saved?.scope === scope && saved.itemId === local.item.id ? saved.body : {
      expected_record_version: local.record.version, request_id: crypto.randomUUID(), title: local.title.trim(), risk_level: local.risk as Risk,
    }
    attempt.current = { scope, itemId: local.item.id, body }
    busyRef.current = true; setBusy(true); setError('')
    try {
      const result = await captureApi.confirmClue(token, local.item.id, body)
      if (scopeRef.current !== scope) return
      const item = result.items.find(row => row.id === local.item.id)
      if (result.id !== local.record.id || result.project_id !== currentProject?.id || !item?.issue_id || item.state !== 'linked') throw new Error('登记回执不完整，请刷新原记录核对')
      setIssueId(item.issue_id); setNotice('已登记到现有问题流程，原始作者、发生日期和原话已保留。责任与期限由现有派单办理。')
      setChoice(null); attempt.current = null; await load()
    } catch (e) { if (scopeRef.current === scope) setError(e instanceof Error ? e.message : '登记状态未确认，可重试原请求') }
    finally { busyRef.current = false; if (scopeRef.current === scope) setBusy(false) }
  }
  return <Paper variant="outlined" sx={{ p: 2 }} data-testid="capture-clue-queue">
    <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap"><Typography component="h2" variant="h6" sx={{ flex: 1 }}>文字线索待处理</Typography><Button disabled={busy || loading || !!attempt.current} onClick={load}>刷新线索</Button></Stack>
    <Typography variant="body2" color="text.secondary">查看现场原话，明确风险后登记到现有问题流程。照片可选，登记不会批准工程量或推断责任人。</Typography>
    {loading && <CircularProgress size={20} />}{error && <Alert severity="error" sx={{ my: 1 }}>{error}</Alert>}
    {notice && <Alert severity="success" sx={{ my: 1 }}>{notice}{issueId && <Button onClick={() => goIssue(issueId)}>进入问题办理</Button>}</Alert>}
    {current && <Typography variant="caption">待处理共 {current.total} 个记录包 · 第 {page} 页</Typography>}
    {current?.total === 0 && <Typography sx={{ py: 2 }}>当前没有待处理文字线索</Typography>}
    {current?.records.map(record => <Box key={record.id} sx={{ py: 1.5, borderBottom: 1, borderColor: 'divider', overflowWrap: 'anywhere', ...(params.get('record_id') === record.id ? { bgcolor: 'action.hover' } : {}) }}>
      <Typography variant="caption">发生日期 {record.occurrence_date} · 原作者 {record.created_by} · 自动修订版本 {record.version}</Typography>
      <Typography sx={{ whiteSpace: 'pre-wrap' }}>{record.raw_text || '结构化填报，无原话'}</Typography>
      {record.items.filter(item => item.state === 'pending_clue').map(item => <Box key={item.id} data-testid={`clue-${item.id}`} sx={{ mt: 1 }}><Typography fontWeight={600}>{item.kind === 'safety_clue' ? '安全线索' : '质量线索'} · {item.description}</Typography>
        {item.location_text && <Typography variant="body2">部位：{item.location_text}</Typography>}
        <Button disabled={busy || loading || !!selected} onClick={() => { setChoice({ scope, record, item, title: item.description.slice(0, 200), risk: '' }); setError('') }}>确认并登记问题</Button>
      </Box>)}
    </Box>)}
    {selected && <Box sx={{ my: 2, p: 1.5, border: 1, borderColor: 'divider' }}>
      <Typography variant="body2">登记来源：{selected.item.description}</Typography>
      <TextField fullWidth label="问题标题" value={selected.title} disabled={busy || !!attempt.current} inputProps={{ maxLength: 200 }} onChange={e => setChoice({ ...selected, title: e.target.value })} sx={{ my: 1 }} />
      <TextField select fullWidth label="确认风险级别" value={selected.risk} disabled={busy || !!attempt.current} onChange={e => setChoice({ ...selected, risk: e.target.value as Risk })} sx={{ mb: 1 }}>{Object.entries(riskNames).map(([key, label]) => <MenuItem key={key} value={key}>{label}</MenuItem>)}</TextField>
      <Stack direction="row" gap={1} flexWrap="wrap"><Button variant="contained" disabled={busy || !selected.risk || !selected.title.trim()} onClick={confirm}>{busy ? '核对登记回执…' : attempt.current ? '重试原登记请求' : '登记并保留来源'}</Button>
        <Button disabled={busy} onClick={() => requestNavigation(() => { setChoice(null); attempt.current = null; void load() })}>{attempt.current ? '取消重试并刷新核对' : '取消'}</Button></Stack>
    </Box>}
    {current && <Stack direction="row" gap={1} sx={{ mt: 1 }}><Button disabled={busy || loading || !!selected || page === 1} onClick={() => setPage(value => value - 1)}>上一页线索</Button><Button disabled={busy || loading || !!selected || page * 20 >= current.total} onClick={() => setPage(value => value + 1)}>下一页线索</Button></Stack>}
  </Paper>
}
export default CaptureClueQueue
