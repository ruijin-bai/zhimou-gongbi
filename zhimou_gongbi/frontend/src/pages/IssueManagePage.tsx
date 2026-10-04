/** 现场问题列表；处置与证据由同一个版本控制入口办理。 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { Alert, Box, Button, Chip, Stack, Tab, Tabs, TablePagination, TextField, Tooltip, Typography, useMediaQuery, useTheme } from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import { useLocation, useNavigate } from 'react-router-dom'
import PageHeader from '../components/common/PageHeader'
import ReturnToContext from '../components/common/ReturnToContext'
import DataTable from '../components/common/DataTable'
import IssueClosureDialog, { issueStatusLabels } from '../components/issue-warning/IssueClosureDialog'
import IssueRegistration from '../components/issue-warning/IssueRegistration'
import { closureError, useClosureContext } from '../components/issue-warning/closureContext'
import { issuesApi, type Issue, type IssueOwner, type IssueStats } from '../api/issues'
import { workpointsApi } from '../api/workpoints'
import { useUIContext } from '../store/UIContext'
import type { Workpoint } from '../types'

const riskLabels = { low: '低风险', medium: '一般风险', high: '较大风险', critical: '重大风险' }
const statusColors = { open: '#C0392B', dispatched: '#7C5CBF', rectifying: '#D97706', resolved: '#3D83BD', closed: '#2E7D5B', voided: '#718096' }
const emptyTodo = { scope: 'none', scope_note: '', total: 0, ids: [] as string[] }
type Todo = typeof emptyTodo
function useIssueRead<T>(scope: string, enabled: boolean, read: () => Promise<T>, isCurrent: () => boolean, failure: string) {
  const [retry, setRetry] = useState(0)
  const readScope = `${scope}:${retry}`
  const [state, setState] = useState<{ scope: string; data?: T; error: string; loading: boolean } | null>(null)
  const live = useRef(readScope)
  live.current = readScope
  useEffect(() => {
    let active = true
    if (!enabled) return
    setState({ scope: readScope, error: '', loading: true })
    void read().then(data => {
      if (active && live.current === readScope && isCurrent()) setState({ scope: readScope, data, error: '', loading: false })
    }).catch(error => {
      if (active && live.current === readScope && isCurrent()) setState({ scope: readScope, error: error?.response?.data?.message || error?.message || failure, loading: false })
    })
    return () => { active = false }
  }, [readScope, enabled, read, isCurrent, failure])
  const current = enabled && state?.scope === readScope ? state : null
  return { data: current?.data, error: current?.error || '', loading: enabled && (!current || current.loading), retry: useCallback(() => setRetry(value => value + 1), []) }
}
function overdueLabel(deadline: string | null) {
  if (!deadline) return '逾期'
  const today = new Date(); today.setHours(0, 0, 0, 0)
  const days = Math.floor((today.getTime() - new Date(`${deadline}T00:00:00`).getTime()) / 86400000)
  return days > 0 ? `逾期 ${days} 天` : '逾期'
}

export default function IssueManagePage() {
  const { key, projectId, user, isCurrent } = useClosureContext()
  const { showSnackbar } = useUIContext()
  const location = useLocation()
  const navigate = useNavigate()
  const canCreate = ['technician', 'project_manager', 'manager', 'admin'].includes(user?.role || '')
  const mobile = useMediaQuery(useTheme().breakpoints.down('sm'))
  const [statusFilter, setStatusFilter] = useState('')
  const [todoOnly, setTodoOnly] = useState(false)
  const [query, setQuery] = useState('')
  const [detail, setDetail] = useState<{ id: string; scope: string } | null>(null)
  const [createScope, setCreateScope] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [mobilePage, setMobilePage] = useState(0)
  const current = useCallback(() => isCurrent(key), [key, isCurrent])
  const readList = useCallback(async () => {
    const { data } = await issuesApi.list({ project_id: projectId, status: statusFilter || undefined })
    if (!Array.isArray(data) || data.some(issue => !issue?.id || issue.project_id !== projectId || !(issue.status in issueStatusLabels) || (statusFilter && issue.status !== statusFilter)) || new Set(data.map(issue => issue.id)).size !== data.length) throw new Error('问题列表与当前项目或筛选不一致')
    return data
  }, [projectId, statusFilter])
  const readStats = useCallback(async () => {
    const { data } = await issuesApi.stats(projectId)
    if (!data || typeof data !== 'object' || Array.isArray(data) || [...Object.keys(issueStatusLabels), 'active', 'overdue', 'total'].some(field => { const value = data[field as keyof IssueStats]; return value != null && (!Number.isInteger(value) || value < 0) })) throw new Error('整改统计格式不完整或数值无效')
    return data
  }, [projectId])
  const readTodo = useCallback(async (): Promise<Todo> => {
    let first: Awaited<ReturnType<typeof issuesApi.myTodo>>['data'] | undefined
    const ids: string[] = []
    for (let page = 1; ; page++) {
      if (!current()) throw new Error('办理项目已改变')
      const { data } = await issuesApi.myTodo({ project_id: projectId, page, page_size: 100 })
      if (!data || !['none', 'rectify', 'review'].includes(data.scope) || !Number.isInteger(data.total) || data.total < 0 || !Array.isArray(data.items) || data.items.some(item => !item || typeof item.id !== 'string' || !item.id)) throw new Error('待办队列格式无效')
      if (first && (data.total !== first.total || data.scope !== first.scope)) throw new Error('待办队列分页已变化，请重新读取')
      first ||= data
      ids.push(...data.items.map(item => item.id))
      if (new Set(ids).size !== ids.length || ids.length > data.total || (!data.items.length && ids.length < data.total)) throw new Error('待办队列分页不完整或重复，请重新读取')
      if (ids.length === data.total) return { scope: data.scope, scope_note: data.scope_note, total: data.total, ids }
    }
  }, [projectId, current])
  const readOwners = useCallback(async () => {
    const { data } = await issuesApi.owners(projectId!)
    if (!Array.isArray(data) || data.some(owner => !owner?.id || typeof owner.name !== 'string') || new Set(data.map(owner => owner.id)).size !== data.length) throw new Error('责任人简表格式无效')
    return data
  }, [projectId])
  const readWorkpoints = useCallback(async () => {
    const { data } = await workpointsApi.list(undefined, projectId)
    if (!Array.isArray(data) || data.some(wp => wp?.project_id !== projectId || !wp.id)) throw new Error('分项结果不属于当前项目')
    return data
  }, [projectId])
  const list = useIssueRead<Issue[]>(`${key}:${statusFilter}`, !!projectId, readList, current, '问题列表读取失败')
  const stat = useIssueRead<IssueStats>(key, !!projectId, readStats, current, '整改统计读取失败')
  const mine = useIssueRead<Todo>(key, !!projectId, readTodo, current, '待办队列读取失败')
  const ownerRead = useIssueRead<IssueOwner[]>(key, !!projectId && canCreate, readOwners, current, '责任姓名读取失败')
  const pointRead = useIssueRead<Workpoint[]>(key, !!projectId, readWorkpoints, current, '分项读取失败')
  const issues = list.data || [], stats = stat.data, workpoints = pointRead.data || [], todo = mine.data
  const load = useCallback(() => { list.retry(); stat.retry(); mine.retry() }, [list.retry, stat.retry, mine.retry])
  useEffect(() => {
    setDetail(null); setCreateScope(''); setBusy(false); setError(''); setTodoOnly(false); setQuery(''); setStatusFilter('')
  }, [key])
  useEffect(() => { setMobilePage(0) }, [key, statusFilter, todoOnly, query])
  useEffect(() => {
    const params = new URLSearchParams(location.search)
    const id = params.get('issue_id') || params.get('focus')
    if (id && projectId) setDetail({ id, scope: key })
  }, [key, projectId, location.search])
  const closeDetail = () => {
    setDetail(null)
    const params = new URLSearchParams(location.search)
    if (params.has('issue_id') || params.has('focus')) { params.delete('issue_id'); params.delete('focus'); navigate(`${location.pathname}${params.size ? '?' + params.toString() : ''}`, { replace: true }) }
  }
  const collect = async () => {
    if (!projectId || !isCurrent(key)) return
    setBusy(true); setError('')
    try {
      const res = await issuesApi.collectFromLogs(projectId)
      if (isCurrent(key)) { showSnackbar(`已归集 ${res.data.collected} 条日报问题`, 'success'); void load() }
    } catch (e) { if (isCurrent(key)) setError(closureError(e, '日报问题归集失败')) }
    finally { if (isCurrent(key)) setBusy(false) }
  }
  const ownerName = (issue: Issue) => !issue.owner_id ? '未指定责任人' : ownerRead.data?.find(owner => owner.id === issue.owner_id)?.name || (issue.owner_id === user?.id ? user.full_name || user.username : `已指定，姓名待核对（${issue.owner_id}）`)
  const workpointName = (issue: Issue) => workpoints.find(wp => wp.id === issue.workpoint_id)?.name || (issue.workpoint_id ? '已关联分项，名称待核对' : '未关联分项')
  const filtered = issues.filter(issue => (!todoOnly || todo?.ids.includes(issue.id)) && (!query.trim() || `${issue.title} ${ownerName(issue)} ${issue.owner_id || ''} ${issue.responsibility || ''}`.includes(query.trim())))
  const listError = list.error || (todoOnly && mine.error ? '待办范围未取得，请重读待办队列或切回全部事项' : '')
  const listLoading = list.loading || (todoOnly && mine.loading)
  const emptyText = !projectId ? '请先选择项目' : issues.length ? '当前筛选没有匹配事项' : '暂无问题，可登记问题或归集日报问题'
  const page = Math.min(mobilePage, Math.max(0, Math.ceil(filtered.length / 20) - 1))
  const columns = [
    { key: 'title', label: '问题描述', render: (issue: Issue) => <Typography variant="body2" sx={{ maxWidth: 320, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{issue.title}</Typography> },
    { key: 'risk_level', label: '风险', render: (issue: Issue) => <Chip size="small" label={riskLabels[issue.risk_level]} /> },
    { key: 'workpoint_id', label: '分项', render: workpointName },
    { key: 'owner_id', label: '责任人', render: ownerName },
    { key: 'responsibility', label: '责任单位', render: (issue: Issue) => issue.responsibility || '—' },
    { key: 'deadline', label: '期限', render: (issue: Issue) => <Typography variant="body2" color={issue.overdue ? 'error' : 'text.secondary'}>{issue.deadline || '—'}{issue.overdue ? ` · ${overdueLabel(issue.deadline)}` : ''}</Typography> },
    { key: 'status', label: '状态', render: (issue: Issue) => <Chip size="small" label={issueStatusLabels[issue.status]} sx={{ color: statusColors[issue.status], bgcolor: `${statusColors[issue.status]}12` }} /> },
  ]
  return <Box>
    {detail?.scope !== key && <ReturnToContext />}
    <PageHeader title="现场整改" subtitle="明确项目责任人，逐轮留存发现、整改和独立复查证据。" action={canCreate && <Button size="small" variant="contained" startIcon={<AddIcon />} disabled={!projectId} onClick={() => setCreateScope(key)}>登记问题</Button>} />
    {error && <Alert severity="error" sx={{ mb: 1 }}>{error}</Alert>}
    <Stack direction="row" gap={1} flexWrap="wrap" alignItems="center" sx={{ mb: 2 }}>
      <Typography variant="body2" data-testid="issue-active-count">未销项 {stats?.active ?? '—'} 项</Typography><Chip data-testid="issue-overdue-count" size="small" label={`逾期 ${stats?.overdue ?? '—'}`} color="error" variant="outlined" />
      {(mine.loading || mine.error) && <Typography variant="body2">待办范围待核对</Typography>}
      {todo && todo.scope !== 'none' && <Tooltip describeChild title={todo.scope_note}><Chip size="small" label={`${todoOnly ? '仅看' : ''}待我办 ${todo.total}`} color={todoOnly ? 'primary' : 'default'} onClick={() => setTodoOnly(value => !value)} /></Tooltip>}
      {todoOnly && (!todo || todo.scope === 'none') && <Button size="small" onClick={() => setTodoOnly(false)}>查看全部事项</Button>}
      <Button size="small" onClick={load}>刷新</Button>{canCreate && <Button size="small" onClick={collect} disabled={busy || !projectId}>归集日报问题</Button>}
    </Stack>
    {stat.error && <Alert data-testid="issue-stats-error" severity="warning" sx={{ mb: 1 }} action={<Button onClick={stat.retry}>重读统计</Button>}>整改统计读取失败，数量尚未核定：{stat.error}</Alert>}
    {mine.error && <Alert data-testid="issue-todo-error" severity="warning" sx={{ mb: 1 }} action={<Button onClick={mine.retry}>重读待办</Button>}>待办范围读取失败；全部事项仍可办理：{mine.error}</Alert>}
    {ownerRead.error && <Alert severity="warning" sx={{ mb: 1 }} action={<Button onClick={ownerRead.retry}>重读责任姓名</Button>}>责任姓名未取得，已记录责任编号保留；可先按问题、单位或编号检索。</Alert>}
    {pointRead.error && <Alert severity="warning" sx={{ mb: 1 }} action={<Button onClick={pointRead.retry}>重读分项</Button>}>分项名称未取得，已记录关联保留。</Alert>}
    {list.error && <Alert data-testid="issue-list-error" severity="error" sx={{ mb: 1 }} action={<Button onClick={list.retry}>重读问题列表</Button>}>{list.error}</Alert>}
    <Tabs value={statusFilter} onChange={(_, value) => setStatusFilter(value)} variant="scrollable" allowScrollButtonsMobile sx={{ mb: 2 }}><Tab value="" label="全部" />{Object.entries(issueStatusLabels).map(([status, label]) => <Tab key={status} value={status} label={`${label} ${stats?.[status as keyof IssueStats] ?? ''}`} />)}</Tabs>
    <TextField size="small" label="搜索问题、责任人或单位" value={query} onChange={e => setQuery(e.target.value)} sx={{ width: { xs: '100%', sm: 360 }, mb: 1.5 }} />
    <Box data-testid="issue-list" sx={{ minWidth: 0 }}>{mobile ? <>
      {listLoading ? <Typography variant="body2">问题列表读取中…</Typography> : listError ? <Typography variant="body2" color="error">{listError}</Typography> : !filtered.length ? <Typography variant="body2">{emptyText}</Typography> : <Stack spacing={1}>{filtered.slice(page * 20, (page + 1) * 20).map(issue => <Box component="section" key={issue.id} data-testid={`issue-row-${issue.id}`} sx={{ border: '1px solid', borderColor: 'divider', p: 1.25, overflowWrap: 'anywhere' }}>
        <Typography variant="subtitle2">{issue.title}</Typography>
        <Stack direction="row" gap={.5} flexWrap="wrap" sx={{ my: .75 }}><Chip size="small" label={riskLabels[issue.risk_level]} /><Chip size="small" label={issueStatusLabels[issue.status]} sx={{ color: statusColors[issue.status] }} /></Stack>
        <Typography variant="body2">责任人：{ownerName(issue)}</Typography><Typography variant="body2">责任单位：{issue.responsibility || '未填写'}</Typography>
        <Typography variant="body2">分项：{workpointName(issue)}</Typography><Typography variant="body2" color={issue.overdue ? 'error' : 'text.secondary'}>期限：{issue.deadline || '未设置'}{issue.overdue ? ` · ${overdueLabel(issue.deadline)}` : ''}</Typography>
        <Button size="small" onClick={() => setDetail({ id: issue.id, scope: key })} sx={{ mt: .5 }}>查看办理</Button>
      </Box>)}</Stack>}
      {!listLoading && !listError && filtered.length > 20 && <TablePagination component="div" count={filtered.length} page={page} rowsPerPage={20} rowsPerPageOptions={[20]} onPageChange={(_, value) => setMobilePage(value)} labelDisplayedRows={({ from, to, count }) => `${from}–${to} / 共 ${count} 项`} sx={{ '& .MuiTablePagination-toolbar': { px: 0 } }} />}
    </> : <DataTable key={`${key}:${statusFilter}:${todoOnly}:${query}`} columns={columns} rows={filtered} rowKey={issue => issue.id} loading={listLoading} error={listError}
      emptyText={emptyText} onRowClick={issue => setDetail({ id: issue.id, scope: key })} rowActions={issue => <Button size="small" onClick={() => setDetail({ id: issue.id, scope: key })}>查看办理</Button>} />}</Box>
    {detail?.scope === key && <IssueClosureDialog key={`${key}:${detail.id}`} issueId={detail.id} onClose={closeDetail} onChanged={load} workpointLabels={Object.fromEntries(workpoints.filter(wp => wp.project_id === projectId).map(wp => [wp.id, wp.name]))} />}
    {createScope === key && <IssueRegistration key={key} onClose={() => setCreateScope('')} onSaved={issue => { setCreateScope(''); setDetail({ id: issue.id, scope: key }); void load() }} />}
  </Box>
}
