import React, { useCallback, useEffect, useRef, useState } from 'react'
import { Alert, Box, Button, CircularProgress, MenuItem, Paper, Stack, TextField, Typography } from '@mui/material'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { captureApi } from '../../api/captureRecords'
import type { CaptureItem, CaptureRecord } from '../../types/capture'
import { useAuth } from '../../hooks/useAuth'
import { useProject } from '../../store/ProjectContext'
import { useUIContext } from '../../store/UIContext'
import { withReturnContext } from '../../utils/returnContext'
import { checkedClueReceipt, readClueAttempt, saveClueAttempt, clueAttemptKey, type ClueActionAttempt } from '../../utils/clueActionAttempt'

type Risk = 'low' | 'medium' | 'high' | 'critical'
const riskNames: Record<Risk, string> = { low: '低', medium: '中', high: '高', critical: '紧急' }
const CaptureClueQueue: React.FC = () => {
  const { user, token, canReview } = useAuth(), { currentProject, projectKey } = useProject()
  const navigate = useNavigate(), [params] = useSearchParams(), { requestNavigation, setUnsavedChanges } = useUIContext()
  const [page, setPage] = useState(1), [loading, setLoading] = useState(false), [busy, setBusy] = useState(false)
  const [error, setError] = useState(''), [notice, setNotice] = useState(''), [issueId, setIssueId] = useState('')
  const [snapshot, setSnapshot] = useState<{ scope: string; records: CaptureRecord[]; total: number } | null>(null)
  const [choice, setChoice] = useState<{ scope: string; record: CaptureRecord; item: CaptureItem; mode: 'confirm' | 'reject'; title: string; risk: Risk | ''; reason: string } | null>(null)
  const [pendingAction, setPendingAction] = useState<ClueActionAttempt | null>(null)
  const scope = `${user?.id}:${token}:${currentProject?.id}:${projectKey}:${page}`
  const scopeRef = useRef(scope); scopeRef.current = scope
  const seq = useRef(0), busyRef = useRef(false), attempt = useRef<ClueActionAttempt | null>(null)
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
  useEffect(() => { void load(); setChoice(null); setNotice(''); setIssueId(''); attempt.current = user && currentProject ? readClueAttempt(localStorage, user.id, currentProject.id) : null; setPendingAction(attempt.current); return () => { ++seq.current } }, [load])
  useEffect(() => { setUnsavedChanges(!!selected || busy, undefined, busy ? { blocked: true, message: '正在核对线索登记回执，请稍候' } : undefined); return () => setUnsavedChanges(false) }, [selected, busy, setUnsavedChanges])
  const confirm = async () => {
    if (!token || !user || !currentProject || busyRef.current) return
    let saved = attempt.current
    if (saved && (saved.ownerId !== user.id || saved.projectId !== currentProject.id)) return
    if (!saved) {
      if (!selected || (selected.mode === 'confirm' ? !selected.risk || !selected.title.trim() : !selected.reason.trim())) return
      const base = { ownerId: user.id, projectId: currentProject.id, recordId: selected.record.id, itemId: selected.item.id }
      const common = { expected_record_version: selected.record.version, request_id: crypto.randomUUID() }
      saved = selected.mode === 'confirm' ? { ...base, mode: 'confirm', body: { ...common, title: selected.title.trim(), risk_level: selected.risk as Risk } } :
        { ...base, mode: 'reject', body: { ...common, reason: selected.reason.trim() } }
    }
    busyRef.current = true; setBusy(true); setError('')
    try {
      saveClueAttempt(localStorage, saved); attempt.current = saved; setPendingAction(saved)
      const result = await (saved.mode === 'confirm' ? captureApi.confirmClue(token, saved.itemId, saved.body) : captureApi.rejectClue(token, saved.itemId, saved.body))
      if (scopeRef.current !== scope) return
      const item = checkedClueReceipt(result, saved)
      localStorage.removeItem(clueAttemptKey(saved.ownerId, saved.projectId))
      setIssueId(item.issue_id || ''); setNotice(saved.mode === 'confirm' ? '已登记到现有问题流程，原始作者、发生日期和原话已保留。责任与期限由现有派单办理。' : '已保留不登记说明、办理人与时间，原话和既有受理版本仍可回看。')
      setChoice(null); attempt.current = null; setPendingAction(null); await load()
    } catch (e) { if (scopeRef.current === scope) setError(e instanceof Error ? e.message : '登记状态未确认，可重试原请求') }
    finally { busyRef.current = false; if (scopeRef.current === scope) setBusy(false) }
  }
  const reconcile = async () => {
    const saved = attempt.current
    if (!saved || !token || !user || saved.ownerId !== user.id || saved.projectId !== currentProject?.id || busyRef.current) return
    busyRef.current = true; setBusy(true); setError('')
    try {
      const record = await captureApi.get(token, saved.recordId)
      if (scopeRef.current !== scope) return
      const item = record.items.find(value => value.id === saved.itemId)
      if (record.project_id !== saved.projectId || !item) throw new Error('原记录与办理请求不一致，保持原请求待核')
      if (record.version <= saved.body.expected_record_version) { setNotice('原版本尚无新办理回执，请回读原办理请求。'); return }
      // Advancing CAS version proves an old uncaptured request can no longer newly apply.
      localStorage.removeItem(clueAttemptKey(saved.ownerId, saved.projectId)); attempt.current = null; setPendingAction(null); setChoice(null)
      setNotice(item.state === 'pending_clue' ? '原记录版本已更新，请按当前线索重新办理。' : '原线索已有办理记录，原请求不再重复提交。')
      setIssueId(item.issue_id || ''); await load()
    } catch (e) { if (scopeRef.current === scope) setError(e instanceof Error ? e.message : '原记录暂不能核对，保留原请求') }
    finally { busyRef.current = false; if (scopeRef.current === scope) setBusy(false) }
  }
  return <Paper variant="outlined" sx={{ p: 2 }} data-testid="capture-clue-queue">
    <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap"><Typography component="h2" variant="h6" sx={{ flex: 1 }}>文字线索待处理</Typography><Button disabled={busy || loading || !!attempt.current} onClick={load}>刷新线索</Button></Stack>
    <Typography variant="body2" color="text.secondary">查看现场原话，明确风险后登记到现有问题流程。照片可选，登记不会批准工程量或推断责任人。</Typography>
    {loading && <CircularProgress size={20} />}{error && <Alert severity="error" sx={{ my: 1 }}>{error}</Alert>}
    {notice && <Alert severity="success" sx={{ my: 1 }}>{notice}{issueId && <Button onClick={() => goIssue(issueId)}>进入问题办理</Button>}</Alert>}
    {pendingAction && pendingAction.ownerId === user?.id && pendingAction.projectId === currentProject?.id && !selected && <Alert severity="info">上次{pendingAction.mode === 'confirm' ? '登记' : '不登记'}请求状态待核，原输入已保留。<Button disabled={busy} onClick={confirm}>回读原办理请求</Button></Alert>}
    {pendingAction && <Button disabled={busy} onClick={reconcile}>核对原记录</Button>}
    {current && <Typography variant="caption">待处理共 {current.total} 个记录包 · 第 {page} 页</Typography>}
    {current?.total === 0 && <Typography sx={{ py: 2 }}>当前没有待处理文字线索</Typography>}
    {current?.records.map(record => <Box key={record.id} sx={{ py: 1.5, borderBottom: 1, borderColor: 'divider', overflowWrap: 'anywhere', ...(params.get('record_id') === record.id ? { bgcolor: 'action.hover' } : {}) }}>
      <Typography variant="caption">发生日期 {record.occurrence_date} · 原作者 {record.created_by} · 自动修订版本 {record.version}</Typography>
      <Typography sx={{ whiteSpace: 'pre-wrap' }}>{record.raw_text || '结构化填报，无原话'}</Typography>
      {record.items.filter(item => item.state === 'pending_clue').map(item => <Box key={item.id} data-testid={`clue-${item.id}`} sx={{ mt: 1 }}><Typography fontWeight={600}>{item.kind === 'safety_clue' ? '安全线索' : '质量线索'} · {item.description}</Typography>
        {item.location_text && <Typography variant="body2">部位：{item.location_text}</Typography>}
        <Button disabled={busy || loading || !!selected || !!pendingAction} onClick={() => { setChoice({ scope, record, item, mode: 'confirm', title: item.description.slice(0, 200), risk: '', reason: '' }); setError('') }}>确认并登记问题</Button>
        <Button disabled={busy || loading || !!selected || !!pendingAction} onClick={() => { setChoice({ scope, record, item, mode: 'reject', title: item.description, risk: '', reason: '' }); setError('') }}>不登记并留底</Button>
      </Box>)}
    </Box>)}
    {selected && <Box sx={{ my: 2, p: 1.5, border: 1, borderColor: 'divider' }}>
      <Typography variant="body2">登记来源：{selected.item.description}</Typography>
      {selected.mode === 'confirm' ? <><TextField fullWidth label="问题标题" value={selected.title} disabled={busy || !!attempt.current} inputProps={{ maxLength: 200 }} onChange={e => setChoice({ ...selected, title: e.target.value })} sx={{ my: 1 }} />
      <TextField select fullWidth label="确认风险级别" value={selected.risk} disabled={busy || !!attempt.current} onChange={e => setChoice({ ...selected, risk: e.target.value as Risk })} sx={{ mb: 1 }}>{Object.entries(riskNames).map(([key, label]) => <MenuItem key={key} value={key}>{label}</MenuItem>)}</TextField></> : <TextField fullWidth label="不登记原因" multiline value={selected.reason} disabled={busy || !!attempt.current} inputProps={{ maxLength: 1000 }} onChange={e => setChoice({ ...selected, reason: e.target.value })} sx={{ my: 1 }} />}
      <Stack direction="row" gap={1} flexWrap="wrap"><Button variant="contained" disabled={busy || (selected.mode === 'confirm' ? !selected.risk || !selected.title.trim() : !selected.reason.trim())} onClick={confirm}>{busy ? '核对办理回执…' : attempt.current ? selected.mode === 'confirm' ? '重试原登记请求' : '回读原办理请求' : selected.mode === 'confirm' ? '登记并保留来源' : '保存不登记说明'}</Button>
        <Button disabled={busy || !!pendingAction} onClick={() => requestNavigation(() => { setChoice(null); void load() })}>取消</Button></Stack>
    </Box>}
    {current && <Stack direction="row" gap={1} sx={{ mt: 1 }}><Button disabled={busy || loading || !!selected || page === 1} onClick={() => setPage(value => value - 1)}>上一页线索</Button><Button disabled={busy || loading || !!selected || page * 20 >= current.total} onClick={() => setPage(value => value + 1)}>下一页线索</Button></Stack>}
  </Paper>
}
export default CaptureClueQueue
