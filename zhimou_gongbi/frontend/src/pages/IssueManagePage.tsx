/** 现场问题列表；处置与证据由同一个版本控制入口办理。 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { Alert, Box, Button, Chip, Stack, Tab, Tabs, TextField, Tooltip, Typography } from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import PageHeader from '../components/common/PageHeader'
import ReturnToContext from '../components/common/ReturnToContext'
import DataTable from '../components/common/DataTable'
import IssueClosureDialog, { issueStatusLabels } from '../components/issue-warning/IssueClosureDialog'
import IssueRegistration from '../components/issue-warning/IssueRegistration'
import { closureError, useClosureContext } from '../components/issue-warning/closureContext'
import { issuesApi, type Issue, type IssueStats } from '../api/issues'
import { workpointsApi } from '../api/workpoints'
import { useUIContext } from '../store/UIContext'
import SafetyWorkbench from '../components/safety/SafetyWorkbench'
import { useProject } from '../store/ProjectContext'
import type { Workpoint } from '../types'

const riskLabels = { low: '低风险', medium: '一般风险', high: '较大风险', critical: '重大风险' }
const statusColors = { open: '#C0392B', dispatched: '#7C5CBF', rectifying: '#D97706', resolved: '#3D83BD', closed: '#2E7D5B', voided: '#718096' }
const emptyTodo = { scope: 'none', scope_note: '', total: 0, ids: [] as string[] }
function overdueLabel(deadline: string | null) {
  if (!deadline) return '逾期'
  const today = new Date(); today.setHours(0, 0, 0, 0)
  const days = Math.floor((today.getTime() - new Date(`${deadline}T00:00:00`).getTime()) / 86400000)
  return days > 0 ? `逾期 ${days} 天` : '逾期'
}

function RealIssueManagePage() {
  const { key, projectId, user, isCurrent } = useClosureContext()
  const { showSnackbar } = useUIContext()
  const location = useLocation()
  const navigate = useNavigate()
  const canCreate = ['technician', 'project_manager', 'manager', 'admin'].includes(user?.role || '')
  const [issues, setIssues] = useState<Issue[]>([])
  const [stats, setStats] = useState<IssueStats | null>(null)
  const [workpoints, setWorkpoints] = useState<Workpoint[]>([])
  const [statusFilter, setStatusFilter] = useState('')
  const [todo, setTodo] = useState(emptyTodo)
  const [todoOnly, setTodoOnly] = useState(false)
  const [query, setQuery] = useState('')
  const [detail, setDetail] = useState<{ id: string; scope: string } | null>(null)
  const [createScope, setCreateScope] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const request = useRef(0)
  const load = useCallback(async () => {
    const seq = ++request.current
    if (!projectId || !isCurrent(key)) return
    try {
      const [list, stat, mine] = await Promise.all([issuesApi.list({ project_id: projectId, status: statusFilter || undefined }), issuesApi.stats(projectId), issuesApi.myTodo({ project_id: projectId })])
      if (!isCurrent(key) || seq !== request.current) return
      setIssues(list.data || []); setStats(stat.data); setError('')
      setTodo({ scope: mine.data.scope, scope_note: mine.data.scope_note, total: mine.data.total, ids: mine.data.items.map(item => String(item.id)) })
    } catch (e) { if (isCurrent(key) && seq === request.current) setError(closureError(e, '问题列表加载失败')) }
  }, [key, projectId, statusFilter, isCurrent])
  useEffect(() => {
    setIssues([]); setStats(null); setTodo(emptyTodo); setDetail(null); setCreateScope(''); setBusy(false); setError(''); setWorkpoints([])
    let active = true
    if (projectId) workpointsApi.list(undefined, projectId).then(res => { if (active && isCurrent(key)) setWorkpoints(res.data || []) }).catch(() => { if (active && isCurrent(key)) setWorkpoints([]) })
    return () => { active = false; request.current += 1 }
  }, [key, projectId, isCurrent])
  useEffect(() => { void load() }, [load])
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
    setBusy(true)
    try {
      const res = await issuesApi.collectFromLogs(projectId)
      if (isCurrent(key)) { showSnackbar(`已归集 ${res.data.collected} 条日报问题`, 'success'); void load() }
    } catch (e) { if (isCurrent(key)) setError(closureError(e, '日报问题归集失败')) }
    finally { if (isCurrent(key)) setBusy(false) }
  }
  const columns = [
    { key: 'title', label: '问题描述', render: (issue: Issue) => <Typography variant="body2" sx={{ maxWidth: 320, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{issue.title}</Typography> },
    { key: 'risk_level', label: '风险', render: (issue: Issue) => <Chip size="small" label={riskLabels[issue.risk_level]} /> },
    { key: 'workpoint_id', label: '分项', render: (issue: Issue) => workpoints.find(wp => wp.id === issue.workpoint_id)?.name || '—' },
    { key: 'responsibility', label: '责任单位', render: (issue: Issue) => issue.responsibility || '—' },
    { key: 'deadline', label: '期限', render: (issue: Issue) => <Typography variant="body2" color={issue.overdue ? 'error' : 'text.secondary'}>{issue.deadline || '—'}{issue.overdue ? ` · ${overdueLabel(issue.deadline)}` : ''}</Typography> },
    { key: 'status', label: '状态', render: (issue: Issue) => <Chip size="small" label={issueStatusLabels[issue.status]} sx={{ color: statusColors[issue.status], bgcolor: `${statusColors[issue.status]}12` }} /> },
  ]
  return <Box>
    {detail?.scope !== key && <ReturnToContext />}
    <PageHeader title="现场整改" subtitle="明确项目责任人，逐轮留存发现、整改和独立复查证据。" action={canCreate && <Button size="small" variant="contained" startIcon={<AddIcon />} disabled={!projectId} onClick={() => setCreateScope(key)}>登记问题</Button>} />
    {error && <Alert severity="error" sx={{ mb: 1 }}>{error}</Alert>}
    <Stack direction="row" gap={1} flexWrap="wrap" alignItems="center" sx={{ mb: 2 }}>
      <Typography variant="body2">未销项 {stats?.active ?? '—'} 项</Typography><Chip size="small" label={`逾期 ${stats?.overdue ?? 0}`} color="error" variant="outlined" />
      {todo.scope !== 'none' && <Tooltip title={todo.scope_note}><Chip size="small" label={`待我办 ${todo.total}`} color={todoOnly ? 'primary' : 'default'} onClick={() => setTodoOnly(value => !value)} /></Tooltip>}
      <Button size="small" onClick={load}>刷新</Button>{canCreate && <Button size="small" onClick={collect} disabled={busy || !projectId}>归集日报问题</Button>}
    </Stack>
    <Tabs value={statusFilter} onChange={(_, value) => setStatusFilter(value)} variant="scrollable" allowScrollButtonsMobile sx={{ mb: 2 }}><Tab value="" label="全部" />{Object.entries(issueStatusLabels).map(([status, label]) => <Tab key={status} value={status} label={`${label} ${stats?.[status as keyof IssueStats] ?? ''}`} />)}</Tabs>
    <TextField size="small" label="搜索问题、责任人或单位" value={query} onChange={e => setQuery(e.target.value)} sx={{ width: { xs: '100%', sm: 360 }, mb: 1.5 }} />
    <DataTable columns={columns} rows={issues.filter(issue => (!todoOnly || todo.ids.includes(issue.id)) && (!query.trim() || `${issue.title} ${issue.owner_id || ''} ${issue.responsibility || ''}`.includes(query.trim())))} rowKey={issue => issue.id}
      emptyText="暂无问题，可登记问题或归集日报问题" onRowClick={issue => setDetail({ id: issue.id, scope: key })} rowActions={issue => <Button size="small" onClick={() => setDetail({ id: issue.id, scope: key })}>查看办理</Button>} />
    {detail?.scope === key && <IssueClosureDialog key={`${key}:${detail.id}`} issueId={detail.id} onClose={closeDetail} onChanged={load} workpointLabels={Object.fromEntries(workpoints.filter(wp => wp.project_id === projectId).map(wp => [wp.id, wp.name]))} />}
    {createScope === key && <IssueRegistration key={key} onClose={() => setCreateScope('')} onSaved={issue => { setCreateScope(''); setDetail({ id: issue.id, scope: key }); void load() }} />}
  </Box>
}

export default function IssueManagePage() {
  const [params, setParams] = useSearchParams()
  const { currentProject } = useProject()
  const { requestNavigation } = useUIContext()
  const real = params.get('mode') === 'real' || ['issue_id', 'focus'].some(k => params.has(k)) || (params.get('mode') !== 'demo' && params.size > 0)
  return real ? <><Button size="small" onClick={() => requestNavigation(() => setParams({ mode: 'demo' }))}>返回模拟研判</Button><RealIssueManagePage/></> : <SafetyWorkbench key={currentProject?.id || 'preview'} onReal={() => requestNavigation(() => setParams({ mode: 'real' }))}/>
}
