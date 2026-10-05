import React, { useCallback, useEffect, useRef, useState } from 'react'
import { Alert, Autocomplete, Box, Button, CircularProgress, Paper, Stack, TextField, Typography } from '@mui/material'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { captureApi } from '../../api/captureRecords'
import { factLedgerApi, type ConstructionTask } from '../../api/factLedger'
import { workbenchApi, type AssociationItem } from '../../api/workbench'
import type { CaptureRecord } from '../../types/capture'
import { useAuth } from '../../hooks/useAuth'
import { useProject } from '../../store/ProjectContext'
import { useUIContext } from '../../store/UIContext'
import { withReturnContext } from '../../utils/returnContext'
import CaptureAITrace from '../common/CaptureAITrace'

const unitKey = (unit: string | null | undefined) => (unit || '').trim().toLowerCase().replace(/³/g, '3').replace(/²/g, '2')
const states: Record<string, string> = { draft: '草稿', pending_mapping: '后台待关联', pending_review: '待现有独立复核', submitted_note: '情况已受理', pending_clue: '线索待岗位处理', linked: '已关联问题', rejected_clue: '线索已办理，不登记原因已留底', confirmed: '已确认', committed: '已受理' }

const CaptureQueues: React.FC<{ association: boolean }> = ({ association }) => {
  const { user, token } = useAuth(), { currentProject, projectKey } = useProject(), navigate = useNavigate()
  const [params] = useSearchParams(), { requestNavigation, setUnsavedChanges } = useUIContext()
  const [page, setPage] = useState(1)
  const scope = `${user?.id}:${token}:${currentProject?.id}:${projectKey}:${association}:${page}`
  const scopeRef = useRef(scope); scopeRef.current = scope
  const seq = useRef(0), detailSeq = useRef(0), busyRef = useRef(false)
  const [snapshot, setSnapshot] = useState<{ scope: string; items: AssociationItem[]; records: CaptureRecord[]; total: number; tasks: ConstructionTask[] } | null>(null)
  const [loading, setLoading] = useState(false), [error, setError] = useState(''), [notice, setNotice] = useState('')
  const [choice, setChoice] = useState<{ item: AssociationItem; task: ConstructionTask | null; scope: string } | null>(null)
  const [busy, setBusy] = useState(false), [followLog, setFollowLog] = useState('')
  const [detail, setDetail] = useState<{ scope: string; record: CaptureRecord } | null>(null)
  const attempt = useRef<{ itemId: string; taskId: string; version: number; key: string; scope: string } | null>(null)
  const current = snapshot?.scope === scope ? snapshot : null
  const selected = choice?.scope === scope ? choice : null
  const from = `/dashboard?${params}`
  const load = useCallback(async () => {
    const id = ++seq.current
    if (!token || !currentProject) return
    setLoading(true); setError('')
    try {
      if (association) {
        const [res, tasks] = await Promise.all([workbenchApi.get(currentProject.id, undefined, undefined, 'association'), factLedgerApi.listTasks({ project_id: currentProject.id })])
        if (res.data.project_id !== currentProject.id || res.data.modules.association?.state !== 'ready' || !res.data.modules.association.data) throw new Error('待关联队列暂不可用')
        if (tasks.data.items.some(task => task.project_id !== currentProject.id)) throw new Error('任务结果与当前项目不一致')
        if (scopeRef.current !== scope || id !== seq.current) return
        setSnapshot({ scope, items: res.data.modules.association.data.items, total: res.data.modules.association.data.total, records: [], tasks: tasks.data.items })
      } else {
        const res = await captureApi.list(token, currentProject.id, undefined, true, page)
        if (res.items.some(record => record.project_id !== currentProject.id || record.created_by !== user?.id)) throw new Error('记录结果与当前账号不一致')
        if (scopeRef.current !== scope || id !== seq.current) return
        setSnapshot({ scope, items: [], records: res.items, total: res.total, tasks: [] })
      }
    } catch (e) { if (scopeRef.current === scope && id === seq.current) { setSnapshot(null); setError(e instanceof Error ? e.message : '队列读取失败') } }
    finally { if (scopeRef.current === scope && id === seq.current) setLoading(false) }
  }, [scope, association, token, currentProject?.id, user?.id, page])
  useEffect(() => { void load(); setChoice(null); setDetail(null); setNotice(''); setFollowLog(''); attempt.current = null; return () => { ++seq.current; ++detailSeq.current } }, [load])
  useEffect(() => { setUnsavedChanges(!!selected?.task || busy, undefined, busy ? { blocked: true, message: '正在核对关联受理回执，请稍候' } : undefined); return () => setUnsavedChanges(false) }, [selected?.task, busy, setUnsavedChanges])
  const openSource = async (recordId: string) => {
    if (!token || busyRef.current) return
    const id = ++detailSeq.current; setError(''); setDetail(null)
    try { const record = await captureApi.get(token, recordId); if (scopeRef.current === scope && id === detailSeq.current) { if (record.project_id !== currentProject?.id) throw new Error('来源属于另一项目'); setDetail({ scope, record }) } }
    catch (e) { if (scopeRef.current === scope && id === detailSeq.current) setError(e instanceof Error ? e.message : '来源读取失败') }
  }
  const associate = async () => {
    if (!token || !selected?.task || busyRef.current) return
    const local = selected, task = selected.task
    const saved = attempt.current
    const key = saved?.scope === scope && saved.itemId === local.item.item_id && saved.taskId === task.id && saved.version === local.item.record_version ? saved.key : crypto.randomUUID()
    attempt.current = { scope, itemId: local.item.item_id, taskId: task.id, version: local.item.record_version, key }
    busyRef.current = true; setBusy(true); setError(''); setNotice('')
    try {
      const result = await captureApi.associate(token, local.item.item_id, { work_task_id: task.id, expected_record_version: local.item.record_version, request_id: key })
      if (scopeRef.current !== scope) return
      if (result.id !== local.item.record_id || result.project_id !== currentProject?.id) throw new Error('关联回执与当前记录不一致，请读取队列核对')
      const linked = result.items.find(item => item.id === local.item.item_id)
      if (!linked?.daily_log_id || linked.state !== 'pending_review') throw new Error('关联回执缺少待复核记录，请刷新核对')
      setChoice(null); attempt.current = null; setFollowLog(linked.daily_log_id); setDetail({ scope, record: result })
      setNotice('任务已关联，已进入原有独立复核。关联本身不批准工程量。'); await load()
    } catch (e) { if (scopeRef.current === scope) setError(e instanceof Error ? e.message : '关联受理未确认，可重试原请求') }
    finally { busyRef.current = false; if (scopeRef.current === scope) setBusy(false) }
  }
  const source = detail?.scope === scope ? detail.record : null
  useEffect(() => { const id = params.get('record_id'); if (id && !association) void openSource(id) }, [scope, params.get('record_id')])
  return <Paper variant="outlined" sx={{ p: 2 }} data-testid="capture-queue">
    <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap"><Typography component="h2" variant="h6" sx={{ flex: 1 }}>{association ? '后台待关联' : '我的已受理记录'}</Typography><Button disabled={busy || loading} onClick={load}>刷新队列</Button></Stack>
    <Typography variant="body2" color="text.secondary">{association ? '按原话选择本项目任务，保留原作者、发生日期与量值；后续沿用现有独立复核。' : '后台待关联的记录已受理，现场可继续填报。草稿及待复核记录可从原入口继续办理。'}</Typography>
    {loading && <CircularProgress size={20} sx={{ my: 1 }} />}
    {error && <Alert severity="error" sx={{ my: 1 }}>{error}</Alert>}
    {notice && <Alert severity="success" sx={{ my: 1 }}>{notice}{followLog && <Button onClick={() => requestNavigation(() => navigate(withReturnContext(`/review?focus=${followLog}`, from)))}>进入现有复核</Button>}</Alert>}
    {current && <Typography variant="caption" color="text.secondary">{association ? `待关联共 ${current.total} 条，本次显示前 ${current.items.length} 条` : `共 ${current.total} 个记录包，第 ${page} 页显示 ${current.records.length} 个`}</Typography>}
    {current && (association ? current.items.length === 0 : current.records.length === 0) && <Typography sx={{ py: 2 }}>当前没有{association ? '待关联条目' : '记录包'}</Typography>}
    {current?.items.map(item => <Box key={item.item_id} data-testid={`association-${item.item_id}`} sx={{ py: 1.5, borderBottom: 1, borderColor: 'divider', overflowWrap: 'anywhere', ...(params.get('record_id') === item.record_id ? { bgcolor: 'action.hover' } : {}) }}>
      <Typography fontWeight={600}>{item.description}</Typography>
      <Typography variant="body2" color="text.secondary">{item.occurrence_date} · {item.location_text || '部位待关联'} · {item.process || '工序待关联'} · {item.quantity == null ? '量值未知' : `${item.quantity} ${item.unit || '单位待核'}`}</Typography>
      <Stack direction="row" gap={1} flexWrap="wrap"><Button disabled={busy || loading} onClick={() => requestNavigation(() => { setChoice({ item, task: null, scope }); setError('') })}>选择任务关联</Button><Button disabled={busy || loading} onClick={() => openSource(item.record_id)}>查看原始记录</Button></Stack>
    </Box>)}
    {selected && <Box sx={{ my: 2, p: 1.5, border: 1, borderColor: 'divider' }}>
      <Typography variant="body2">关联：{selected.item.description} · 原作者 {selected.item.author_id}</Typography>
      <Autocomplete options={(current?.tasks || []).filter(task => task.status === 'open' && unitKey(task.unit) === unitKey(selected.item.unit))} value={selected.task} disabled={busy}
        getOptionLabel={task => `${task.process_code} · ${task.process_name || '施工任务'} · ${task.unit || '单位待核'}`} isOptionEqualToValue={(a, b) => a.id === b.id}
        onChange={(_, task) => { setChoice({ ...selected, task }); attempt.current = null }} renderInput={props => <TextField {...props} label="后台关联施工任务" sx={{ my: 1 }} />} />
      <Stack direction="row" gap={1}><Button variant="contained" disabled={busy || !selected.task} onClick={associate}>{busy ? '正在核对受理…' : '关联并进入现有复核'}</Button><Button disabled={busy || loading} onClick={() => requestNavigation(() => { setChoice(null); attempt.current = null })}>取消关联</Button></Stack>
    </Box>}
    {current?.records.map(record => <Box key={record.id} sx={{ py: 1.5, borderBottom: 1, borderColor: 'divider', overflowWrap: 'anywhere' }}>
      <Typography>{record.occurrence_date} · 版本 {record.version} · {states[record.status] || record.status}</Typography>
      {record.items.map(item => <Typography key={item.id} variant="body2">{item.description} · {states[item.state] || item.state}{item.daily_log_id && <Button size="small" onClick={() => requestNavigation(() => navigate(withReturnContext(`/daily-logs/${item.daily_log_id}`, from)))}>查看施工记录</Button>}{item.issue_id && <Button size="small" onClick={() => requestNavigation(() => navigate(withReturnContext(`/issues?focus=${item.issue_id}`, from)))}>查看登记问题</Button>}</Typography>)}
      <Button disabled={busy || loading} onClick={() => openSource(record.id)}>查看记录包</Button>{record.items.some(item => item.state === 'pending_clue') && <Button onClick={() => requestNavigation(() => navigate(withReturnContext(`/dashboard?queue=clues&record_id=${record.id}`, from)))}>办理本人问题线索</Button>}
    </Box>)}
    {!association && current && <Stack direction="row" gap={1} alignItems="center" sx={{ mt: 1 }}><Button disabled={busy || loading || page === 1} onClick={() => setPage(value => value - 1)}>上一页记录</Button><Typography variant="caption">第 {page} 页</Typography><Button disabled={busy || loading || page * 20 >= current.total} onClick={() => setPage(value => value + 1)}>下一页记录</Button></Stack>}
    {source && <Box sx={{ mt: 2, p: 1.5, border: 1, borderColor: 'divider', overflowWrap: 'anywhere' }} data-testid="capture-source">
      <Typography fontWeight={600}>原始记录 · {source.occurrence_date} · 版本 {source.version}</Typography>
      <Typography variant="caption">原作者 {source.created_by} · 自动保存的受理修订</Typography>
      <Typography sx={{ whiteSpace: 'pre-wrap', mt: 1 }}>{source.raw_text || '结构化填报，无原话'}</Typography>
      {source.items.map(item => <Typography variant="body2" key={item.id}>{item.description} · {item.quantity == null ? '量值未填写' : `${item.quantity} ${item.unit || '单位待核'}`} · {states[item.state] || item.state}</Typography>)}
      {source.items.filter(item => item.clue_disposition).map(item => <Typography variant="body2" key={`disposition-${item.id}`}>不登记说明：{item.clue_disposition?.reason} · 办理人 {item.clue_disposition?.actor_id} · {item.clue_disposition?.at}</Typography>)}
      <Button onClick={() => setDetail(null)}>收起原始记录</Button>
      <CaptureAITrace record={source}/>
    </Box>}
  </Paper>
}
export default CaptureQueues
