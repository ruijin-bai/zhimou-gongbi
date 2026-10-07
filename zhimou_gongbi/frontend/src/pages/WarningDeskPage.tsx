/** 预警列表保留各计划口径，关联后由现场整改统一办理。 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Alert, Box, Button, Checkbox, Chip, CircularProgress, FormControlLabel, Pagination, Paper, Stack, Tab, Tabs, Typography } from '@mui/material'
import { useLocation, useNavigate } from 'react-router-dom'
import RefreshIcon from '@mui/icons-material/Refresh'
import RuleIcon from '@mui/icons-material/Rule'
import { warningsApi, type WarningItem, type WarningCounts } from '../api/warnings'
import { useUIContext } from '../store/UIContext'
import PageHeader from '../components/common/PageHeader'
import ReturnToContext from '../components/common/ReturnToContext'
import WarningClosureDialog from '../components/issue-warning/WarningClosureDialog'
import NotificationDeliveryPanel from '../components/issue-warning/NotificationDeliveryPanel'
import { closureError, useClosureContext } from '../components/issue-warning/closureContext'
import { canManageWarnings, sortWarnings, summarizeCounts } from '../utils/warningDesk'
import { WARNING_SEVERITY_COLORS, WARNING_SEVERITY_LABELS } from '../utils/constants'

export default function WarningDeskPage() {
  const { key, projectId } = useClosureContext()
  const location = useLocation()
  const requestedProject = new URLSearchParams(location.search).get('project_id')
  if (requestedProject && requestedProject !== projectId) return <Box><ReturnToContext/><Alert severity="warning">来源预警属于另一项目，请先切回对应项目；未读取或扫描当前项目的替代预警。</Alert></Box>
  return <WarningDeskContent key={key}/>
}

function WarningDeskContent() {
  const { key, projectId, user, isCurrent } = useClosureContext()
  const { showSnackbar } = useUIContext()
  const location = useLocation()
  const navigate = useNavigate()
  const [status, setStatus] = useState('open')
  const [selected, setSelected] = useState<{ id: string; scope: string } | null>(null)
  const [page, setPage] = useState(1)
  const [total, setTotal] = useState(0)
  const [items, setItems] = useState<WarningItem[]>([])
  const [counts, setCounts] = useState<WarningCounts>()
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [onlyEvidenceInsufficient, setOnlyEvidenceInsufficient] = useState(false)
  const [deliveryRefresh, setDeliveryRefresh] = useState(0)
  const request = useRef(0)
  const canManage = canManageWarnings(user?.role)
  const load = useCallback(async () => {
    const seq = ++request.current
    if (!projectId || !isCurrent(key)) { setLoading(false); return }
    setLoading(true); setError('')
    setDeliveryRefresh(value => value + 1)
    try {
      const res = await warningsApi.list({ project_id: projectId, status, page, page_size: 20, evidence_sufficient: onlyEvidenceInsufficient ? false : undefined })
      if (!isCurrent(key) || seq !== request.current) return
      setItems(res.data.items || []); setTotal(res.data.total); setCounts(res.data.counts)
    } catch (e) { if (isCurrent(key) && seq === request.current) { setError(closureError(e, '预警列表加载失败')); setItems([]) } }
    finally { if (isCurrent(key) && seq === request.current) setLoading(false) }
  }, [key, projectId, status, page, onlyEvidenceInsufficient, isCurrent])
  useEffect(() => {
    setItems([]); setSelected(null); setCounts(undefined); setTotal(0); setError(''); setBusy(false)
    return () => { request.current += 1 }
  }, [key])
  useEffect(() => { void load() }, [load])
  useEffect(() => {
    const params = new URLSearchParams(location.search)
    const id = params.get('warning_id') || params.get('focus')
    if (id && projectId) setSelected({ id, scope: key })
  }, [key, projectId, location.search])
  const closeDetail = () => {
    setSelected(null)
    const params = new URLSearchParams(location.search)
    if (params.has('warning_id') || params.has('focus')) { params.delete('warning_id'); params.delete('focus'); navigate(`${location.pathname}${params.size ? '?' + params.toString() : ''}`, { replace: true }) }
  }
  const scan = async () => {
    if (!projectId || !isCurrent(key)) return
    setBusy(true)
    try { const res = await warningsApi.scan({ project_id: projectId }); if (isCurrent(key)) { showSnackbar(`扫描完成：新增 ${res.data.created} 条、更新 ${res.data.updated} 条`, 'success'); void load() } }
    catch (e) { if (isCurrent(key)) setError(closureError(e, '扫描失败')) }
    finally { if (isCurrent(key)) setBusy(false) }
  }
  const visible = useMemo(() => sortWarnings(items.filter(item => !onlyEvidenceInsufficient || !item.evidence_sufficient)), [items, onlyEvidenceInsufficient])
  const summary = summarizeCounts(counts as unknown as Record<string, number> | undefined)
  return <Box>
    {selected?.scope !== key && <ReturnToContext />}
    <PageHeader title="预警处置" subtitle="区分工程滞后与证据缺口，逐轮跟进、独立复查。" action={canManage && <Button size="small" variant="contained" startIcon={<RuleIcon />} onClick={scan} disabled={busy || !projectId}>{busy ? '扫描中…' : '扫描计划偏差'}</Button>} />
    <Paper variant="outlined" sx={{ p: 1.5, mb: 2 }}><Stack direction="row" gap={1.5} flexWrap="wrap" alignItems="center"><Typography variant="body2" color="text.secondary">{summary.text}</Typography><FormControlLabel control={<Checkbox size="small" checked={onlyEvidenceInsufficient} onChange={(_, checked) => { setOnlyEvidenceInsufficient(checked); setPage(1) }} />} label={`只看证据不足（${summary.evidenceInsufficient}）`} /><Button size="small" startIcon={<RefreshIcon />} onClick={load} disabled={loading}>刷新</Button></Stack>{!canManage && <Typography variant="caption">当前角色可查看与登记整改；预警独立办理需要管理层权限。</Typography>}{canManage && <NotificationDeliveryPanel refreshKey={deliveryRefresh} />}</Paper>
    <Tabs value={status} onChange={(_, value) => { setStatus(value); setPage(1) }} variant="scrollable" scrollButtons="auto" sx={{ mb: 2 }}>{([['open', '待确认'], ['acknowledged', '待处置'], ['in_progress', '处置中'], ['pending_review', '待复查'], ['closed', '已闭环'], ['dismissed', '已判误报']] as const).map(([value, label]) => <Tab key={value} value={value} label={`${label} (${counts?.[value] ?? 0})`} />)}</Tabs>
    {error && <Alert severity="error" action={<Button size="small" onClick={load}>重试</Button>}>{error}</Alert>}{loading && <Box sx={{ p: 4, textAlign: 'center' }}><CircularProgress size={22} /></Box>}
    {!loading && !error && visible.length === 0 && <Paper variant="outlined" sx={{ p: 3, color: 'text.secondary' }}>当前状态没有预警，可切换其他状态查看。</Paper>}
    {!loading && <Stack spacing={1}>{visible.map(warning => <Paper key={warning.id} variant="outlined" sx={{ p: 1.75 }}><Stack direction={{ xs: 'column', sm: 'row' }} alignItems={{ xs: 'stretch', sm: 'center' }} gap={2}><Box sx={{ flex: 1, minWidth: 0 }}><Stack direction="row" gap={1} flexWrap="wrap" sx={{ mb: 0.75 }}><Chip size="small" label={WARNING_SEVERITY_LABELS[warning.severity]} sx={{ color: WARNING_SEVERITY_COLORS[warning.severity] }} /><Chip size="small" label={warning.evidence_label} color={warning.evidence_sufficient ? 'default' : 'warning'} variant="outlined" />{warning.linked_issue_id && <Chip size="small" label="整改事项统一办理" variant="outlined" />}</Stack><Typography variant="subtitle2">{warning.title}</Typography><Typography variant="caption" color="text.secondary">责任：{warning.owner_name || '未指派'} · 期限：{warning.due_date?.slice(0, 10) || '未设定'}</Typography></Box><Button variant="outlined" size="small" onClick={() => setSelected({ id: warning.id, scope: key })} sx={{ alignSelf: { xs: 'flex-start', sm: 'center' } }}>查看办理</Button></Stack></Paper>)}</Stack>}
    <Stack direction={{ xs: 'column', sm: 'row' }} gap={1} justifyContent="space-between" sx={{ mt: 2 }}><Typography variant="caption">当前筛选共 {total} 项</Typography><Pagination count={Math.max(1, Math.ceil(total / 20))} page={page} onChange={(_, next) => setPage(next)} size="small" /></Stack>
    {selected?.scope === key && <WarningClosureDialog key={`${key}:${selected.id}`} warningId={selected.id} onClose={closeDetail} onChanged={load} />}
  </Box>
}
