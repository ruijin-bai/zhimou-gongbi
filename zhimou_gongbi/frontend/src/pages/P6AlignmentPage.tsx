/** P6：偏差阅读与基线关联分开，筛选分页不丢待保存的关联。 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Alert, Box, Button, Chip, CircularProgress, Divider, FormControl, Dialog, DialogTitle, DialogContent, DialogActions, Tabs, Tab, Accordion, AccordionSummary, AccordionDetails,
  Grid, InputAdornment, InputLabel, MenuItem, Select, Stack, Switch, Table, TableBody,
  TableCell, TableContainer, TableHead, TablePagination, TableRow, TextField, Typography,
} from '@mui/material'
import UploadFileIcon from '@mui/icons-material/UploadFile'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'
import SaveIcon from '@mui/icons-material/Save'
import SearchIcon from '@mui/icons-material/Search'
import AutorenewIcon from '@mui/icons-material/Autorenew'
import InfoOutlinedIcon from '@mui/icons-material/InfoOutlined'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { useNavigate, useSearchParams } from 'react-router-dom'
import PageHeader from '../components/common/PageHeader'
import ReturnToContext from '../components/common/ReturnToContext'
import { useAuth } from '../hooks/useAuth'
import P6NetworkPanel from '../components/p6/P6NetworkPanel'
import P6RiskPanel from '../components/p6/P6RiskPanel'
import P6TriagePanel from '../components/p6/P6TriagePanel'
import { p6Triage } from '../utils/p6Triage'
import { useProject } from '../store/ProjectContext'
import { useUIContext } from '../store/UIContext'
import { p6Api } from '../api/p6'
import type {
  P6AlignFilter, P6AlignMethod, P6ImportDetail, P6ImportItem, P6Task, P6VarianceResponse, P6VarianceStatus, P6VarianceItem,
} from '../api/p6'
import { workpointsApi } from '../api/workpoints'
import type { Workpoint } from '../types'
import WorkpointPicker from '../components/common/WorkpointPicker'
import { SectionCard, StatBlock, EmptyHint } from '../components/home/shared'
import { today, formatDate, formatDateTime } from '../utils/dateUtils'

/* ============================== 格式化与文案 ============================== */

/** null/undefined → "—"；否则千分位，保留 digits 位小数 */
const valueOrDash = (v: number | null | undefined, digits = 2): string =>
  v === null || v === undefined || Number.isNaN(v) ? '—' : v.toLocaleString('zh-CN', { maximumFractionDigits: digits })

/** 不默认币种；已知金额仅在明确币种的同口径下显示。 */
const fmtMoney = (v: number | null | undefined, currency?: string | null): string =>
  v == null || !Number.isFinite(v) ? '未取得' : `${valueOrDash(v)} · ${currency || '币种未记录'}`
const sourceName = (kind: string) => ({ real_capture: '真实现场采集', demo: '演示数据', synthetic: '合成/测试数据', legacy_unknown: '来源未知' }[kind] || `未识别来源（${kind}）`)

const fmtDate = (d: string | null | undefined): string => (d ? formatDate(d) : '—')

/** 偏差状态：落后红、正常绿、超前蓝、无数据灰（进度语义，非股价） */
const VARIANCE_META: Record<P6VarianceStatus, { label: string; color: string }> = {
  lagging: { label: '逾期未完成', color: '#C0392B' },
  on_track: { label: '到期量已完成', color: '#2E7D5B' },
  ahead: { label: '超前', color: '#1565A0' },
  no_data: { label: '依据不足', color: '#9AA5B1' },
}

/** 匹配方式徽标 */
const ALIGN_METHOD_META: Record<P6AlignMethod, { label: string; color: string }> = {
  code_exact: { label: '精确编码', color: '#1565A0' },
  name_match: { label: '名称匹配', color: '#2E7D5B' },
  manual: { label: '人工指定', color: '#E07B39' },
  none: { label: '未匹配', color: '#9AA5B1' },
}

/** 置信度 Chip（high 绿 / medium 黄 / low 红 / 未评估 灰） */
const CONF_META: Record<'high' | 'medium' | 'low', { label: string; color: string }> = {
  high: { label: '高', color: '#2E7D5B' },
  medium: { label: '中', color: '#E0A100' },
  low: { label: '低', color: '#C0392B' },
}

const STATUS_RANK: Record<P6VarianceStatus, number> = { lagging: 0, on_track: 1, ahead: 2, no_data: 3 }
const validDay = (value: string) => /^\d{4}-\d{2}-\d{2}$/.test(value) && !Number.isNaN(Date.parse(`${value}T00:00:00Z`)) && new Date(`${value}T00:00:00Z`).toISOString().slice(0, 10) === value

/* ============================== 页面 ============================== */

const P6AlignmentPage: React.FC = () => {
  const { currentProject, projectKey } = useProject()
  const { showSnackbar, setUnsavedChanges, requestNavigation } = useUIContext()
  const projectId = currentProject?.id
  const { user, token } = useAuth()
  const identityScope = `${user?.id || ''}:${user?.role || ''}:${token || ''}:${projectId || ''}:${projectKey}`
  const liveIdentity = useRef(identityScope)
  liveIdentity.current = identityScope
  const canManage = user?.role === 'admin' || user?.role === 'manager'
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const requestedImportId = searchParams.get('import_id') || ''
  const requestedRiskTaskId = searchParams.get('risk_task_id') || ''
  const [requestedMissing, setRequestedMissing] = useState(false)
  const chooseImport = (id: string | null) => {
    setCurrentId(id)
    const params = new URLSearchParams(searchParams)
    if (id) params.set('import_id', id); else params.delete('import_id')
    params.delete('risk_task_id')
    setSearchParams(params, { replace: true })
  }
  const [view, setView] = useState('risk')
  const [selectedRecord, setSelected] = useState<P6VarianceItem | null>(null)
  const [selectedScope, setSelectedScope] = useState('')
  const [networkTaskId, setNetworkTaskId] = useState<string | null>(null)
  const [showNetwork, setShowNetwork] = useState(false)

  const [imports, setImports] = useState<P6ImportItem[]>([])
  const [current, setCurrent] = useState<P6ImportDetail | null>(null)
  const [currentId, setCurrentId] = useState<string | null>(null)
  const [importsIdentity, setImportsIdentity] = useState('')
  const [tasksScope, setTasksScope] = useState('')

  const [tasks, setTasks] = useState<P6Task[]>([])
  const [variance, setVariance] = useState<P6VarianceResponse | null>(null)

  const [metaLoading, setMetaLoading] = useState(true)
  const [metaError, setMetaError] = useState(false)
  const [varianceError, setVarianceError] = useState(false)
  const [tasksLoading, setTasksLoading] = useState(false)
  const [tasksError, setTasksError] = useState(false)
  const [varianceLoading, setVarianceLoading] = useState(false)
  const [workpoints, setWorkpoints] = useState<Workpoint[]>([])

  const [searchInput, setSearchInput] = useState('')
  const [taskPage, setTaskPage] = useState(0)
  const [variancePage, setVariancePage] = useState(0)
  const [varianceQuery, setVarianceQuery] = useState('')
  const [varianceFilter, setVarianceFilter] = useState('all')
  const [alignFilter, setAlignFilter] = useState<P6AlignFilter>('all')

  const [draftWp, setDraftWp] = useState<Record<string, string | null>>({})
  const [draftExcluded, setDraftExcluded] = useState<Record<string, boolean>>({})

  const [uploading, setUploading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [alignFailed, setAlignFailed] = useState<Array<{ task_id: string; reason: string }> | null>(null)

  const [asOf, setAsOf] = useState<string>(() => searchParams.get('as_of') || today())
  const [factCutoff, setFactCutoff] = useState(() => searchParams.get('fact_cutoff') || '')
  const [nonce, setNonce] = useState(0)
  const [riskActionBusy, setRiskActionBusy] = useState(false)
  const currentReadScope = `${identityScope}:${currentId || ''}:${asOf}:${factCutoff}:${nonce}`
  const selected = selectedScope === currentReadScope ? selectedRecord : null
  const currentRiskTasks = tasksScope === currentReadScope ? tasks : []
  const fixedRiskTask = requestedRiskTaskId ? currentRiskTasks.find(task => task.id === requestedRiskTaskId) : null
  const triage = p6Triage(currentRiskTasks, variance, { projectId: projectId || '', importId: currentId || '', asOf, factCutoff })
  const defaultRiskTaskId = triage.preferredTaskId
  const riskTaskId = requestedRiskTaskId ? fixedRiskTask?.id : defaultRiskTaskId
  const validAsOf = validDay(asOf)
  const validCutoff = !factCutoff || (validDay(factCutoff.slice(0, 10)) && /^\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?)?$/.test(factCutoff) && !Number.isNaN(Date.parse(factCutoff)))
  const changeCutoff = (field: 'as_of' | 'fact_cutoff', value: string) => {
    if (field === 'as_of') setAsOf(value); else setFactCutoff(value)
    const params = new URLSearchParams(searchParams)
    if (value) params.set(field, value); else params.delete(field)
    setSearchParams(params, { replace: true })
  }
  const focusRisk = (id: string) => {
    if (riskActionBusy || !currentRiskTasks.some(task => task.id === id)) return
    const params = new URLSearchParams(searchParams)
    if (currentId) params.set('import_id', currentId)
    params.set('risk_task_id', id); params.set('as_of', asOf)
    if (factCutoff) params.set('fact_cutoff', factCutoff)
    setSearchParams(params, { replace: true }); setSelected(null); setShowNetwork(false); setView('risk')
  }
  useEffect(() => {
    const fixedAsOf = searchParams.get('as_of')
    const fixedCutoff = searchParams.get('fact_cutoff')
    if (fixedAsOf != null) setAsOf(fixedAsOf)
    if (fixedCutoff != null) setFactCutoff(fixedCutoff)
    if (searchParams.get('risk_task_id')) setView('risk')
  }, [searchParams])

  const fileRef = useRef<HTMLInputElement>(null)
  const importRequest = useRef(0)
  const activeProject = useRef(projectId)
  activeProject.current = projectId
  const busyRef = useRef(false)

  /* ---------- 派生：草稿态 ---------- */
  const effWp = useCallback((t: P6Task): string => {
    const v = draftWp[t.task_id]
    if (v === undefined) return t.workpoint_id || ''
    return v || ''
  }, [draftWp])

  const effExcluded = useCallback((t: P6Task): boolean => {
    const v = draftExcluded[t.task_id]
    return v === undefined ? t.excluded : v
  }, [draftExcluded])

  const isDirty = useCallback((t: P6Task): boolean => {
    const w = draftWp[t.task_id]
    const e = draftExcluded[t.task_id]
    if (w !== undefined && w !== (t.workpoint_id || '')) return true
    if (e !== undefined && e !== t.excluded) return true
    return false
  }, [draftWp, draftExcluded])

  const effMethod = useCallback((t: P6Task): P6AlignMethod => {
    if (isDirty(t) && draftWp[t.task_id] !== undefined && (draftWp[t.task_id] || '') !== (t.workpoint_id || '')) return 'manual'
    return t.align_method
  }, [draftWp, isDirty])

  const dirtyCount = useMemo(() => tasks.filter(isDirty).length, [tasks, isDirty])

  const sortedItems = useMemo(() => {
    const list = variance?.items || []
    return [...list].sort((a, b) => {
      const r = STATUS_RANK[a.status] - STATUS_RANK[b.status]
      if (r !== 0) return r
      return (b.schedule_gap_days ?? -Infinity) - (a.schedule_gap_days ?? -Infinity)
    })
  }, [variance])

  const taskMatches = useMemo(() => tasks.filter(task => {
    const matched = !!effWp(task)
    const query = searchInput.trim().toLowerCase()
    return (alignFilter === 'all' || (alignFilter === 'yes' ? matched : !matched)) && (!query || `${task.task_code} ${task.task_name} ${task.wbs_path}`.toLowerCase().includes(query))
  }), [tasks, effWp, alignFilter, searchInput])
  const varianceMatches = useMemo(() => sortedItems.filter(item => (varianceFilter === 'all' || item.status === varianceFilter) && `${item.task_code} ${item.task_name} ${item.workpoint_name || ''}`.toLowerCase().includes(varianceQuery.trim().toLowerCase())), [sortedItems, varianceFilter, varianceQuery])
  const currentTaskPage = Math.min(taskPage, Math.max(0, Math.ceil(taskMatches.length / 25) - 1))
  const currentVariancePage = Math.min(variancePage, Math.max(0, Math.ceil(varianceMatches.length / 25) - 1))
  const operating = saving || uploading || deleting || riskActionBusy
  useEffect(() => {
    setUnsavedChanges(dirtyCount > 0 || operating, undefined, { blocked: operating, message: operating ? '基线操作正在处理中，请完成后离开。' : `有 ${dirtyCount} 项分项关联尚未保存，离开后将丢失。请保存关联或明确放弃。` })
    const guard = (event: BeforeUnloadEvent) => { if (dirtyCount > 0 || operating) { event.preventDefault(); event.returnValue = '' } }
    window.addEventListener('beforeunload', guard)
    return () => { setUnsavedChanges(false); window.removeEventListener('beforeunload', guard) }
  }, [dirtyCount, operating, setUnsavedChanges])
  useEffect(() => { setDraftWp({}); setDraftExcluded({}); setTaskPage(0); setVariancePage(0); setSelected(null); setShowNetwork(false); setNetworkTaskId(null); setRiskActionBusy(false) }, [currentId, identityScope])

  /* ---------- 加载：导入列表 ---------- */
  const loadImports = useCallback(async (preferredId?: string) => {
    if (!projectId) {
      setImports([])
      setCurrentId(null)
      setMetaLoading(false)
      setImportsIdentity(identityScope)
      return
    }
    const request = ++importRequest.current
    setMetaLoading(true); setMetaError(false); setRequestedMissing(false)
    try {
      const res = await p6Api.listImports(projectId)
      if (activeProject.current !== projectId || liveIdentity.current !== identityScope || localStorage.getItem('token') !== token || request !== importRequest.current) return
      const list = res.data || []
      setImports(list)
      const fixedId = preferredId ?? requestedImportId
      if (fixedId) {
        const found = list.some(item => item.id === fixedId)
        setCurrentId(found ? fixedId : null); setRequestedMissing(!found)
      } else {
        setCurrentId((prev) => (prev && list.some((i) => i.id === prev) ? prev : (list[0]?.id ?? null)))
      }
    } catch {
      if (activeProject.current === projectId && liveIdentity.current === identityScope && localStorage.getItem('token') === token && request === importRequest.current) { setImports([]); setCurrentId(null); setMetaError(true) }
    } finally {
      if (activeProject.current === projectId && liveIdentity.current === identityScope && localStorage.getItem('token') === token && request === importRequest.current) { setMetaLoading(false); setImportsIdentity(identityScope) }
    }
  }, [projectId, requestedImportId, identityScope, token])

  /* ---------- 加载：分项（供 Picker 使用） ---------- */
  useEffect(() => {
    if (!projectId) {
      setWorkpoints([])
      return
    }
    let alive = true
    setWorkpoints([])
    workpointsApi.list(undefined, projectId)
      .then((res) => { if (alive && liveIdentity.current === identityScope && localStorage.getItem('token') === token) setWorkpoints(res.data || []) })
      .catch(() => { if (alive && liveIdentity.current === identityScope) setWorkpoints([]) })
    return () => { alive = false }
  }, [projectId, identityScope, token])

  /* ---------- 主加载：当前导入详情 + 作业 + 偏差（任一依赖变化即重载） ---------- */
  useEffect(() => {
    if (!currentId || !projectId || importsIdentity !== identityScope) {
      setCurrent(null)
      setTasks([])
      setVariance(null)
      return
    }
    let alive = true
    setSelected(null); setCurrent(null); setTasks([]); setTasksScope(''); setVariance(null); setVarianceError(false)
    setTasksLoading(true)
    setVarianceLoading(true)
    setTasksError(false)
    Promise.allSettled([
      p6Api.getImport(currentId, projectId).then(r => { if (alive && liveIdentity.current === identityScope && localStorage.getItem('token') === token) setCurrent(r.data || null) }).catch(() => { if (alive && liveIdentity.current === identityScope) setCurrent(null) }),
      p6Api.listTasks({ project_id: projectId, import_id: currentId, aligned: 'all' })
        .then(r => { if (alive && liveIdentity.current === identityScope && localStorage.getItem('token') === token) { setTasks(r.data?.items || []); setTasksScope(currentReadScope) } }).catch(() => { if (alive && liveIdentity.current === identityScope) { setTasks([]); setTasksError(true) } }),
      p6Api.getVariance({ project_id: projectId, import_id: currentId, as_of: asOf, fact_cutoff: factCutoff || undefined })
        .then(r => { if (alive && liveIdentity.current === identityScope && localStorage.getItem('token') === token) setVariance(r.data || null) }).catch(() => { if (alive && liveIdentity.current === identityScope) { setVariance(null); setVarianceError(true) } }),
    ]).finally(() => { if (alive) { setTasksLoading(false); setVarianceLoading(false) } })
    return () => { alive = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentId, projectId, asOf, factCutoff, nonce, identityScope, token, importsIdentity, currentReadScope])

  useEffect(() => { loadImports() }, [loadImports])

  /* ---------- 导入 XER ---------- */
  const onFile = async (file: File) => {
    if (!projectId || !canManage || busyRef.current) return
    busyRef.current = true
    setUploading(true)
    try {
      const res = await p6Api.createImport(file, projectId)
      const d = res.data
      if (d?.id) chooseImport(d.id)
      showSnackbar(d?.replaced_import_id ? '已复用同源计划版本，已有映射保持' : '计划导入成功', 'success')
      await loadImports(d?.id)
      setNonce((n) => n + 1)
    } catch (err: any) {
      showSnackbar(err?.message || '导入失败，请检查 .xer 文件格式或后端服务', 'error')
    } finally {
      busyRef.current = false; setUploading(false)
    }
  }

  /* ---------- 删除当前导入 ---------- */
  const onDelete = async () => {
    if (!currentId || !canManage || busyRef.current) return
    busyRef.current = true
    setDeleting(true)
    try {
      await p6Api.deleteImport(currentId)
      setConfirmDelete(false)
      showSnackbar('已删除当前计划', 'success')
      chooseImport(null)
      await loadImports('')
      setNonce((n) => n + 1)
    } catch (err: any) {
      showSnackbar(err?.message || '删除失败', 'error')
    } finally {
      busyRef.current = false; setDeleting(false)
    }
  }

  /* ---------- 批量保存对齐 ---------- */
  const onSave = async () => {
    if (!currentId || !canManage || busyRef.current) return
    const items = tasks
      .filter(isDirty)
      .map((t) => ({
        task_id: t.id,
        workpoint_id: effWp(t) || null,
        excluded: effExcluded(t),
      }))
    if (!items.length) return
    busyRef.current = true
    setSaving(true)
    setAlignFailed(null)
    try {
      const res = await p6Api.saveAlignments(items)
      const data = res.data
      const failed = data?.failed || []
      showSnackbar(
        `已保存 ${data?.updated ?? items.length} 条对齐${failed.length ? `，${failed.length} 条失败` : ''}`,
        failed.length ? 'warning' : 'success',
      )
      setAlignFailed(failed.length ? failed : null)
      const failedIds = new Set(failed.map(item => tasks.find(t => t.id === item.task_id)?.task_id || item.task_id))
      setDraftWp(previous => Object.fromEntries(Object.entries(previous).filter(([id]) => failedIds.has(id))))
      setDraftExcluded(previous => Object.fromEntries(Object.entries(previous).filter(([id]) => failedIds.has(id))))
      await loadImports()
      setNonce((n) => n + 1)
    } catch (err: any) {
      showSnackbar(err?.message || '保存失败，请稍后重试', 'error')
    } finally {
      busyRef.current = false; setSaving(false)
    }
  }

  /* ---------- 渲染 ---------- */
  const alignedTotal = current?.aligned_total ?? current?.aligned_count ?? 0
  const taskTotal = current?.task_total ?? current?.task_count ?? 0
  const excludedTotal = current?.excluded_total ?? 0

  const alignActions = (
    <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap justifyContent="flex-end">
      {imports.length > 0 && (
        <FormControl size="small" sx={{ minWidth: 220 }}>
          <InputLabel id="p6-import-version-label">查看基线版本</InputLabel>
          <Select
            labelId="p6-import-version-label"
            label="查看基线版本"
            value={currentId ?? ''}
            disabled={operating} onChange={e => requestNavigation(() => chooseImport(e.target.value || null))}
          >
            {imports.map((imp) => (
              <MenuItem key={imp.id} value={imp.id}>
                {imp.file_name}{imp.id === currentId ? '（当前查看）' : ''}
              </MenuItem>
            ))}
          </Select>
        </FormControl>
      )}
      <Button
        variant="contained"
        size="small"
        startIcon={uploading ? <CircularProgress size={14} color="inherit" /> : <UploadFileIcon />}
        onClick={() => requestNavigation(() => fileRef.current?.click())}
        sx={{ display: canManage ? undefined : 'none' }}
        disabled={!canManage || operating || !projectId}
      >
        {uploading ? '导入中…' : '导入 .xer'}
      </Button>
      {current && canManage && (
        <Button
          variant="outlined"
          size="small"
          color="error"
          startIcon={<DeleteOutlineIcon />}
          onClick={() => setConfirmDelete(true)}
          disabled={operating}
        >
          删除当前计划
        </Button>
      )}
      {currentId && <Button size="small" variant="outlined" onClick={() => { setNetworkTaskId(null); setShowNetwork(true) }}>版本关系与日历出处</Button>}
    </Stack>
  )

  if (importsIdentity !== identityScope) return <Box><PageHeader title="P6 关键节点研判" /><Stack direction="row" spacing={1} alignItems="center" sx={{ py: 3 }}><CircularProgress size={18} /><Typography variant="body2">读取当前账号与项目的计划版本…</Typography></Stack></Box>
  return (
    <Box sx={{ minWidth: 0 }}>
      <input
        ref={fileRef}
        type="file"
        accept=".xer"
        hidden
        onChange={(e) => {
          const f = e.target.files?.[0]
          if (f) void onFile(f)
          e.target.value = ''
        }}
      />

      <PageHeader title="P6 关键节点研判" subtitle="从当前异常追到依赖节点，核对固定依据，再落实经理下一步。" breadcrumbs={[{ label: '周计划兑现', href: '/project-control/plan' }, { label: 'P6 关键节点研判' }]} />
      <ReturnToContext disabled={operating} />
      <Tabs value={view} onChange={(_, next) => { if (!operating) setView(next) }} variant="scrollable" allowScrollButtonsMobile sx={{ mb: 2, borderBottom: '1px solid #E2E8F0' }}>
        <Tab disabled={operating} value="risk" label="关键节点研判" /><Tab disabled={operating} value="variance" label="进度核对" /><Tab disabled={operating} value="baseline" label={`计划版本与分项参考${dirtyCount ? ` · ${dirtyCount} 项待保存` : ''}`} />
      </Tabs>
      {view === 'risk' && <SectionCard title="关键节点研判" hint="固定计划与事实截点，先看异常和依赖范围；工作日历与计划曲线未核定时不推算延期。" sx={{ mb: 2 }}>
        <Stack direction={{ xs: 'column', md: 'row' }} gap={1.5} sx={{ mb: 2 }}>
          <TextField select size="small" fullWidth label="研判计划版本" SelectProps={{ inputProps: { 'aria-label': '研判计划版本' } }} value={currentId && imports.some(item => item.id === currentId) ? currentId : ''} disabled={operating || metaLoading} onChange={e => requestNavigation(() => chooseImport(e.target.value))} sx={{ flex: { xs: 'none', md: '1 1 240px' }, minWidth: 0 }}>
            <MenuItem value="">明确选择计划版本</MenuItem>{imports.map(item => <MenuItem key={item.id} value={item.id}>{item.file_name} · {formatDateTime(item.imported_at)}</MenuItem>)}
          </TextField>
          <TextField select size="small" fullWidth label="研判作业" SelectProps={{ inputProps: { 'aria-label': '研判作业' } }} value={riskTaskId || ''} disabled={operating || tasksLoading || !currentRiskTasks.length} onChange={e => focusRisk(e.target.value)} sx={{ flex: { xs: 'none', md: '1 1 260px' }, minWidth: 0 }}>
            <MenuItem value="">明确选择当前批次作业</MenuItem>{currentRiskTasks.map(task => <MenuItem key={task.id} value={task.id}>{task.task_code} · {task.task_name || '作业名称待核'}</MenuItem>)}
          </TextField>
        </Stack>
        <Stack direction={{ xs: 'column', sm: 'row' }} gap={1} sx={{ mb: 2 }}>
          <TextField size="small" type="date" label="研判施工截至" value={asOf} disabled={operating} onChange={e => changeCutoff('as_of', e.target.value)} InputLabelProps={{ shrink: true }} />
          <TextField size="small" type={factCutoff.length > 10 ? 'text' : 'date'} label="研判已知事实截至（UTC）" value={factCutoff} disabled={operating} onChange={e => changeCutoff('fact_cutoff', e.target.value)} InputLabelProps={{ shrink: true }} helperText={factCutoff.length > 10 ? '保留预警的精确 UTC 截点' : '留空按本次读取时刻'} sx={{ flex: { sm: '1 1 280px' } }} />
          <Button size="small" variant="outlined" disabled={!currentId || operating} onClick={() => setNonce(value => value + 1)}>刷新研判</Button>
        </Stack>
        {validAsOf && validCutoff && !requestedMissing && currentId && !tasksError && !tasksLoading && !varianceLoading && tasksScope === currentReadScope && <P6TriagePanel key={currentReadScope} rows={triage.rows} warning={varianceError ? '进度核对读取失败；清单不显示已确认的风险分类，请重试读取。' : triage.warning} selectedId={riskTaskId} disabled={operating} onSelect={focusRisk} />}
        {!validAsOf || !validCutoff ? <Alert severity="warning">固定研判截点格式无效，请核对来源链接或明确修改日期；未改用今日或其他时间。</Alert> : requestedMissing ? <Alert severity="warning">指定计划版本不可用，未猜配其他版本。</Alert> : !currentId ? <EmptyHint text="请先明确选定计划版本" hint="已有施工实绩仍保留在任务账本。" /> : tasksError ? <Alert severity="error" action={<Button color="inherit" onClick={() => setNonce(value => value + 1)}>重试作业</Button>}>当前批次作业读取失败，不能猜配风险对象。</Alert> : tasksLoading || tasksScope !== currentReadScope ? <Stack direction="row" spacing={1} alignItems="center" sx={{ py: 2 }}><CircularProgress size={18} /><Typography variant="body2">核对当前批次作业…</Typography></Stack> : requestedRiskTaskId && !fixedRiskTask ? <Alert severity="warning">指定研判作业不存在或不属于此计划版本，未改用其他作业。请核对预警来源或明确选择作业。</Alert> : riskTaskId && projectId && currentId ? <P6RiskPanel projectId={projectId} importId={currentId} taskId={riskTaskId} asOf={asOf} factCutoff={factCutoff || undefined} fileName={current?.file_name} refreshKey={nonce} onTaskChange={focusRisk} onBusyChange={setRiskActionBusy} /> : <EmptyHint text="当前版本未取得可研判作业" hint="请回查计划作业来源，不能据此认定没有风险。" />}
      </SectionCard>}
      {view === 'variance' && <PaperSummary current={current} aligned={alignedTotal} total={taskTotal} onConfigure={() => setView('baseline')} />}
      {metaError && <Alert severity="error" sx={{ mb: 2 }} action={<Button color="inherit" size="small" onClick={() => void loadImports()}>重试计划列表</Button>}>计划版本列表读取失败，不能当作尚未导入。</Alert>}
      {requestedMissing && <Alert severity="warning" sx={{ mb: 2 }} action={<Button color="inherit" size="small" onClick={() => setView('baseline')}>选择其他版本</Button>}>指定计划版本不存在或不属于当前项目，未改用最新版本。请核对来源链接或明确选择其他版本。</Alert>}
      {view === 'baseline' && <>
      {/* ① 顶部：当前导入信息 */}
      <SectionCard title="当前选用基线" hint="核对和出处读取均固定使用此计划版本；有关联记录的版本不能删除" action={alignActions} sx={{ mb: 2 }}>
        {metaLoading ? (
          <Box sx={{ py: 4, display: 'flex', justifyContent: 'center' }}><CircularProgress size={22} /></Box>
        ) : !current ? (
          <EmptyHint
            text={imports.length > 0 ? "尚未选择查看基线：可从右上「查看基线版本」选择一份，或重新导入 .xer" : "尚未导入 P6 计划，请先导入 .xer 文件"}
            hint="支持 Primavera P6 导出的 XER 格式（文本型计划交换文件）"
            action={!projectId ? <Typography variant="caption" sx={{ color: '#9AA5B1' }}>请先在顶部切换/选择项目</Typography> : undefined}
          />
        ) : (
          <Grid container spacing={2} alignItems="stretch">
            <Grid item xs={12} md={5}>
              <Typography sx={{ fontWeight: 700, color: '#1F2933', fontSize: 14 }} title={current.file_name}>{current.file_name}</Typography>
              <Typography variant="caption" sx={{ color: '#5A6675' }}>P6 项目：{current.xer_project_name || '—'}</Typography>
              <Typography variant="caption" sx={{ display: 'block', color: '#9AA5B1', mt: 0.25 }}>
                导入时间：{formatDateTime(current.imported_at)}
                {current.imported_by_name ? ` · ${current.imported_by_name}` : ''}
              </Typography>
            </Grid>
            <Grid item xs={4} md={2}><StatBlock label="作业总数" value={taskTotal} color="#1565A0" muteWhenZero={false} /></Grid>
            <Grid item xs={4} md={2}><StatBlock label="参考关联" value={alignedTotal} color="#2E7D5B" muteWhenZero={false} /></Grid>
            <Grid item xs={4} md={2}><StatBlock label="已排除" value={excludedTotal} color="#9AA5B1" muteWhenZero={false} /></Grid>
            <Grid item xs={12} md={1}>
              <Box sx={{ display: 'flex', alignItems: 'center', height: '100%' }}>
                <ProgressBarSafe done={alignedTotal} total={taskTotal} />
              </Box>
            </Grid>
          </Grid>
        )}
      </SectionCard>

      {/* ② 中段：作业对齐 */}
      <SectionCard
        title="分项参考关联"
        hint="仅帮助定位施工部位，不据此分配任务实绩。正式核对须在计量任务中确认 P6 作业及比例。"
        flush
        sx={{ mb: 2 }}
        action={(
          <Button
            variant="contained"
            size="small"
            startIcon={saving ? <CircularProgress size={14} color="inherit" /> : <SaveIcon />}
            onClick={onSave}
            disabled={!canManage || operating || dirtyCount === 0 || !currentId}
          >
            {saving ? '保存中…' : `保存对齐${dirtyCount ? `（${dirtyCount}）` : ''}`}
          </Button>
        )}
      >
        <Box sx={{ px: 2.5, py: 1.5, display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center' }}>
          <TextField
            size="small"
            placeholder="搜索作业编码 / 名称"
            value={searchInput}
            onChange={e => { setSearchInput(e.target.value); setTaskPage(0) }}
            sx={{ minWidth: 240, flex: '1 1 240px' }}
            InputProps={{ startAdornment: (<InputAdornment position="start"><SearchIcon fontSize="small" sx={{ color: '#9AA5B1', mr: 0.5 }} /></InputAdornment>) }}
          />
          <FormControl size="small" sx={{ minWidth: 170 }}>
            <InputLabel id="p6-reference-filter-label">对齐状态</InputLabel>
            <Select labelId="p6-reference-filter-label" label="对齐状态" value={alignFilter} onChange={e => { setAlignFilter(e.target.value as P6AlignFilter); setTaskPage(0) }}>
              <MenuItem value="all">全部作业</MenuItem>
              <MenuItem value="no">只看未匹配</MenuItem>
              <MenuItem value="yes">只看已匹配</MenuItem>
            </Select>
          </FormControl>
          <Typography variant="caption" sx={{ color: '#9AA5B1', ml: 'auto' }}>
            {tasksLoading ? '加载中…' : `共 ${tasks.length} 条`}
          </Typography>
        </Box>
        {alignFailed && alignFailed.length > 0 && (
          <Box sx={{ px: 2.5, pb: 1.5 }}>
            <Alert severity="warning">
              {alignFailed.length} 条保存失败：
              {alignFailed.map((f) => {
                const code = tasks.find((t) => t.id === f.task_id)?.task_code
                return <Box component="span" key={f.task_id} sx={{ display: 'block' }}>{code || f.task_id}：{f.reason}</Box>
              })}
            </Alert>
          </Box>
        )}
        <TableContainer sx={{ maxHeight: 600 }}>
          <Table stickyHeader size="small" sx={{ minWidth: 1180 }}>
            <TableHead>
              <TableRow sx={{ bgcolor: '#F4F6F9' }}>
                <HeadCell>作业编码</HeadCell>
                <HeadCell>作业名称</HeadCell>
                <HeadCell>WBS 路径</HeadCell>
                <HeadCell>计划起止</HeadCell>
                <HeadCell align="right">计划量</HeadCell>
                <HeadCell>匹配分项</HeadCell>
                <HeadCell>匹配方式</HeadCell>
                <HeadCell>置信度</HeadCell>
                <HeadCell align="center">排除</HeadCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {tasksLoading ? (
                <TableRow><TableCell colSpan={9} align="center" sx={{ py: 5, color: '#5A6675' }}><CircularProgress size={20} /></TableCell></TableRow>
              ) : tasksError ? (
                <TableRow><TableCell colSpan={9} align="center" sx={{ py: 5, color: '#5A6675' }}>作业列表加载失败，请重试</TableCell></TableRow>
              ) : taskMatches.length === 0 ? (
                <TableRow><TableCell colSpan={9} align="center" sx={{ py: 5, color: '#5A6675' }}>
                  暂无作业{tasksError ? '' : '（当前筛选条件下没有匹配项）'}
                </TableCell></TableRow>
              ) : taskMatches.slice(currentTaskPage * 25, (currentTaskPage + 1) * 25).map((t) => {
                const dirty = isDirty(t)
                const method = effMethod(t)
                const conf = method === 'manual' ? null : t.align_confidence
                const mm = ALIGN_METHOD_META[method]
                return (
                  <TableRow key={t.id} hover sx={dirty ? { bgcolor: '#FFF8F0' } : undefined}>
                    <TableCell sx={{ whiteSpace: 'nowrap', color: '#44515F' }}>{t.task_code || '—'}</TableCell>
                    <TableCell sx={{ minWidth: 180 }}>
                      <Typography variant="body2" sx={{ fontWeight: 600, color: '#1F2933' }}>{t.task_name}</Typography>
                       <Button size="small" disabled={operating} onClick={() => focusRisk(t.id)}>研判关键节点</Button><Button size="small" onClick={() => { setNetworkTaskId(t.id); setShowNetwork(true) }}>关系与日历</Button>
                      <Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>作业原行：{t.source_status === 'captured' ? '已保存' : t.source_status === 'legacy_unknown' ? '未保存' : '待核验'}</Typography>
                      {t.phys_complete_pct !== null && t.phys_complete_pct !== undefined && (
                        <Typography variant="caption" sx={{ color: '#9AA5B1' }}>P6 完成 {t.phys_complete_pct.toFixed(1)}%</Typography>
                      )}
                    </TableCell>
                    <TableCell sx={{ color: '#5A6675', maxWidth: 200 }}><Typography variant="caption" noWrap title={t.wbs_path}>{t.wbs_path || '—'}</Typography></TableCell>
                    <TableCell sx={{ whiteSpace: 'nowrap', color: '#5A6675' }}>
                      {fmtDate(t.planned_start)}{t.planned_start && t.planned_end ? ' ~' : ''}{fmtDate(t.planned_end)}
                    </TableCell>
                    <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>
                      {valueOrDash(t.planned_quantity, 2)}
                      {t.quantity_unit && <Typography component="span" variant="caption" sx={{ color: '#9AA5B1', ml: 0.5 }}>{t.quantity_unit}</Typography>}
                    </TableCell>
                    <TableCell sx={{ minWidth: 260 }}>
                      <WorkpointPicker
                        workpoints={workpoints}
                        value={effWp(t)}
                        onChange={(id) => setDraftWp((prev) => ({ ...prev, [t.task_id]: id || null }))}
                        label="匹配分项"
                        allowEmpty
                        disabled={!canManage || operating || !workpoints.length}
                        helperText={!workpoints.length ? '分项加载中…' : undefined}
                      />
                    </TableCell>
                    <TableCell><Chip size="small" label={mm.label} sx={{ bgcolor: `${mm.color}18`, color: mm.color, fontWeight: 700 }} /></TableCell>
                    <TableCell>
                      {conf ? (
                        <Chip size="small" label={CONF_META[conf].label} sx={{ bgcolor: `${CONF_META[conf].color}18`, color: CONF_META[conf].color, fontWeight: 700 }} />
                      ) : (
                        <Typography variant="caption" sx={{ color: '#9AA5B1' }}>未评估</Typography>
                      )}
                    </TableCell>
                    <TableCell align="center">
                      <Switch
                        size="small"
                        disabled={!canManage || operating}
                        checked={effExcluded(t)}
                        onChange={(e) => setDraftExcluded((prev) => ({ ...prev, [t.task_id]: e.target.checked }))}
                        color="warning"
                      />
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        </TableContainer>
        <TablePagination component="div" count={taskMatches.length} page={currentTaskPage} rowsPerPage={25} rowsPerPageOptions={[]} onPageChange={(_, next) => setTaskPage(next)} labelDisplayedRows={({from,to,count}) => `${from}–${to} / ${count} 项作业`} />
      </SectionCard>

      </>}
      {view === 'variance' && <>
      {/* ③ 下段：计划 vs 实际 */}
      <SectionCard
        title="偏差清单"
        hint="实际量仅来自已确认任务映射与已发布账本；日期线性比例只是参考，不代替 P6 计划曲线。"
        flush
        sx={{ mb: 2 }}
        action={(
          <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" justifyContent="flex-end">
            <TextField
              size="small"
              type="date"
              label="施工发生截止日"
              value={asOf}
              disabled={operating}
               onChange={(e) => changeCutoff('as_of', e.target.value)}
              InputLabelProps={{ shrink: true }}
            />
            <TextField size="small" type={factCutoff.length > 10 ? 'text' : 'date'} label="已知事实截止日（UTC）" value={factCutoff} disabled={operating} onChange={e => changeCutoff('fact_cutoff', e.target.value)} InputLabelProps={{ shrink: true }} />
            <Button
              size="small"
              variant="outlined"
              startIcon={<AutorenewIcon />}
              onClick={() => setNonce((n) => n + 1)}
              disabled={!currentId || operating}
            >
              刷新
            </Button>
          </Stack>
        )}
      >
        {varianceLoading ? (
          <Box sx={{ py: 5, display: 'flex', justifyContent: 'center' }}><CircularProgress size={22} /></Box>
        ) : varianceError ? (
          <Alert severity="error" sx={{ m: 2 }} action={<Button color="inherit" onClick={() => setNonce(v => v + 1)}>重试进度核对</Button>}>进度核对读取失败，不能当作没有施工实绩。</Alert>
        ) : !variance ? (
          <EmptyHint text="尚未取得计划核对资料" hint="先选定计划版本；已有施工事实仍保留在任务账本。" />
        ) : variance.basis !== 'actual_entries' ? (
          <Alert severity="warning" sx={{ m: 2 }}>未取得计量任务账本口径，旧分项统计不能代替正式实绩；请更新服务后重试。</Alert>
        ) : (
          <>
            <Box sx={{ px: 2.5, pb: 2 }}>
              <Grid container spacing={1.5}>
                <Grid item xs={6} md={3}><StatBlock label="计划作业" value={variance.summary.task_total} muteWhenZero={false} /></Grid>
                <Grid item xs={6} md={3}><StatBlock label="已确认任务映射" value={variance.summary.aligned_total} color="#1565A0" muteWhenZero={false} /></Grid>
                <Grid item xs={6} md={3}><StatBlock label="逾期未完成" value={variance.summary.lagging_count} color="#C0392B" muteWhenZero={false} /></Grid>
                <Grid item xs={6} md={3}><StatBlock label="依据不足" value={variance.summary.no_data_count} color="#9AA5B1" muteWhenZero={false} /></Grid>
              </Grid>
              <Typography variant="caption" color="text.secondary">只有到期且同口径任务量可核验时才判断完成情况；过程曲线偏差和完工预测暂不判定。</Typography>
              {!!variance.summary.amounts?.length && <Box component="ul" aria-label="P6 实际金额分组" sx={{ pl: 2.5, mb: 0 }}>{variance.summary.amounts.map((group, i) => <Typography component="li" variant="body2" key={i}>{group.currency || '币种未记录'} · {sourceName(group.source_kind)} · {valueOrDash(Number(group.amount))}</Typography>)}</Box>}
              {!!variance.approved_logs_without_ledger?.length && <Alert severity="warning" sx={{ mt: 1 }}>{variance.approved_logs_without_ledger.length} 份历史批准日报尚未归入任务账本；不代表没有施工。<Button size="small" onClick={() => navigate('/project-control/ledger')}>回查任务台账</Button></Alert>}
            </Box>
            <Stack direction="row" spacing={1.5} sx={{ px: 2.5, pb: 2, flexWrap: 'wrap', rowGap: 1 }}>
              <TextField label="查找作业或分项" size="small" value={varianceQuery} onChange={e => { setVarianceQuery(e.target.value); setVariancePage(0) }} sx={{ minWidth: 200, flex: 1 }} />
              <TextField select label="偏差状态" size="small" value={varianceFilter} onChange={e => { setVarianceFilter(e.target.value); setVariancePage(0) }} sx={{ minWidth: 150 }}><MenuItem value="all">全部状态</MenuItem>{Object.entries(VARIANCE_META).map(([value, meta]) => <MenuItem key={value} value={value}>{meta.label}</MenuItem>)}</TextField>
            </Stack>
            <Divider />
            <TableContainer sx={{ maxHeight: 600 }}>
              <Table stickyHeader size="small" sx={{ minWidth: 820 }}>
                <TableHead><TableRow sx={{ bgcolor: '#F4F6F9' }}>
                  <HeadCell>计划作业 / 分项</HeadCell><HeadCell align="right">任务目标 → 已入账量</HeadCell><HeadCell>计划截止 / 预测依据</HeadCell><HeadCell>状态</HeadCell><HeadCell>下一步</HeadCell>
                </TableRow></TableHead>
                <TableBody>
                  {varianceMatches.length === 0 ? <TableRow><TableCell colSpan={5} align="center" sx={{ py: 5 }}>没有符合筛选条件的作业</TableCell></TableRow> : varianceMatches.slice(currentVariancePage * 25, (currentVariancePage + 1) * 25).map((item) => {
                    const meta = VARIANCE_META[item.status]
                    return <TableRow key={item.task_id} hover>
                      <TableCell><Typography variant="body2" fontWeight={600}>{item.task_name}</Typography><Typography variant="caption" color="text.secondary">{item.task_code} · {item.workpoint_name || '未关联分项'}</Typography></TableCell>
                      <TableCell align="right"><Typography variant="body2">{valueOrDash(item.planned_quantity)} → <strong>{valueOrDash(item.actual_quantity)}</strong>{unit(item.quantity_unit)}</Typography><Typography variant="caption" color="text.secondary">量差 {valueOrDash(item.quantity_gap)}{unit(item.quantity_unit)}</Typography></TableCell>
                      <TableCell><Typography variant="body2">计划完成 {fmtDate(item.planned_finish)}</Typography><Typography variant="caption" color="text.secondary">无排程依据，暂不预测完工</Typography></TableCell>
                      <TableCell><Chip size="small" label={meta.label} sx={{ color: meta.color, bgcolor: `${meta.color}12` }} /></TableCell>
                       <TableCell><Button size="small" onClick={() => { setSelectedScope(currentReadScope); setSelected(item) }}>核对详情</Button></TableCell>
                    </TableRow>
                  })}
                </TableBody>
              </Table>
            </TableContainer>
            <TablePagination component="div" count={varianceMatches.length} page={currentVariancePage} rowsPerPage={25} rowsPerPageOptions={[]} onPageChange={(_, next) => setVariancePage(next)} labelDisplayedRows={({from,to,count}) => `${from}–${to} / ${count} 项作业`} />

            {variance.notes.length > 0 && <Accordion disableGutters elevation={0} sx={{ '&:before': { display: 'none' } }}>
              <AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="caption" color="text.secondary">计算口径与数据限制</Typography></AccordionSummary>
              <AccordionDetails><Stack spacing={1}>{variance.notes.map((note, index) => <Alert key={index} icon={<InfoOutlinedIcon fontSize="inherit" />} severity="info">{note}</Alert>)}</Stack></AccordionDetails>
            </Accordion>}
          </>
        )}
      </SectionCard>
      </>}
      <Dialog open={!!selected} onClose={() => setSelected(null)} maxWidth="md" fullWidth>
        <DialogTitle>作业偏差详情</DialogTitle>
        {selected && <DialogContent dividers>
          <Typography variant="h6">{selected.task_name}</Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>{selected.task_code} · {selected.workpoint_name || '未关联分项'} · 截至 {asOf}</Typography>
          {projectId && currentId && selected.p6_task_id && currentRiskTasks.some(task => task.id === selected.p6_task_id) && validAsOf && validCutoff && <Box sx={{ mb: 2 }}><P6RiskPanel projectId={projectId} importId={currentId} taskId={selected.p6_task_id} asOf={asOf} factCutoff={factCutoff || undefined} fileName={current?.file_name} refreshKey={nonce} onTaskChange={focusRisk} onBusyChange={setRiskActionBusy} /></Box>}
          <Grid container spacing={2}>
            {[
              ['任务目标与入账量', `目标 ${valueOrDash(selected.planned_quantity)} → 已入账 ${valueOrDash(selected.actual_quantity)} ${selected.quantity_unit || ''}`, `相对任务目标的量差 ${valueOrDash(selected.quantity_gap)} ${selected.quantity_unit || ''}`],
              ['任务完成比例', `实际 ${percentText(selected.actual_percent)}`, `日期线性位置 ${percentText(selected.planned_percent)}（参考，非计划曲线）`],
              ['计划截止', fmtDate(selected.planned_finish), '未取得完整排程依据，不推算完工或损失天数'],
              ['同口径金额', `任务目标 ${fmtMoney(selected.planned_value, selected.currency)} → 已入账 ${fmtMoney(selected.actual_value, selected.currency)}`, `金额差 ${fmtMoney(selected.value_gap, selected.currency)}（仅同币种与单一来源可核）`],
            ].map(([label, value, hint]) => <Grid item xs={12} sm={6} key={label}><Box sx={{ p: 2, border: '1px solid #E2E8F0', height: '100%' }}><Typography variant="subtitle2">{label}</Typography><Typography variant="body2" sx={{ mt: 1 }}>{value}</Typography><Typography variant="caption" color="text.secondary">{hint}</Typography></Box></Grid>)}
          </Grid>
          {selected.note && <Alert severity={selected.status === 'no_data' ? 'warning' : 'info'} sx={{ mt: 2 }}>{selected.note}</Alert>}
          {selected.actual_groups?.length ? <Box component="ul" aria-label="作业实绩来源分组" sx={{ pl: 2.5 }}>{selected.actual_groups.map((group, i) => <Typography component="li" variant="body2" key={i}>{sourceName(group.source_kind)} · {valueOrDash(Number(group.net_quantity))} {group.unit || '单位未记录'} · {group.metric_code === 'quantity' ? '工程量' : group.metric_code}</Typography>)}</Box> : null}
          {selected.amounts?.length ? <Box component="ul" aria-label="作业金额来源分组" sx={{ pl: 2.5 }}>{selected.amounts.map((group, i) => <Typography component="li" variant="body2" key={i}>{group.currency || '币种未记录'} · {sourceName(group.source_kind)} · {valueOrDash(Number(group.amount))}</Typography>)}</Box> : null}
          {!!selected.mappings?.length && <Accordion disableGutters elevation={0} sx={{ '&:before': { display: 'none' } }}><AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="caption">已确认计量任务与分配比例</Typography></AccordionSummary><AccordionDetails><Stack spacing={1}>{selected.mappings.map(mapping => <Typography variant="caption" sx={{ overflowWrap: 'anywhere' }} key={mapping.id}>任务 {mapping.work_task_id} · 映射版本 {mapping.version} · 分配 {percentText(mapping.allocation_ratio * 100)} · 确认时间 {formatDateTime(mapping.confirmed_at)}</Typography>)}</Stack></AccordionDetails></Accordion>}
          <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 2 }}>数量、来源、币种分别核对；日期线性参考值不能据此认定实际进度偏差。</Typography>
          {projectId && currentId && selected.p6_task_id ? <Box sx={{ mt: 2 }}><P6NetworkPanel projectId={projectId} importId={selected.import_id || currentId} taskId={selected.p6_task_id} /></Box> : <Alert severity="warning" sx={{ mt: 2 }}>未取得当前版本的内部作业ID，不能猜配关系出处。</Alert>}
          <Accordion disableGutters elevation={0} sx={{ mt: 1, '&:before': { display: 'none' } }}><AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="caption">计划路径与版本</Typography></AccordionSummary><AccordionDetails><Typography variant="body2" color="text.secondary">{selected.wbs_path || '未记录 WBS 路径'}<br />{current?.file_name || '未选择基线'}</Typography></AccordionDetails></Accordion>
        </DialogContent>}
        <DialogActions><Button onClick={() => setSelected(null)}>返回清单</Button>{selected?.workpoint_id && <Button variant="contained" onClick={() => navigate(`/project-control/ledger?workpoint_id=${selected.workpoint_id}&from=${encodeURIComponent('/project-control/plan/p6')}`)}>回查施工实绩</Button>}</DialogActions>
      </Dialog>

      <Dialog open={showNetwork} onClose={() => setShowNetwork(false)} maxWidth="md" fullWidth>
        <DialogTitle>计划来源核对</DialogTitle>
        <DialogContent dividers>{projectId && currentId && <P6NetworkPanel projectId={projectId} importId={currentId} taskId={networkTaskId || undefined} />}</DialogContent>
        <DialogActions><Button onClick={() => setShowNetwork(false)}>返回计划</Button></DialogActions>
      </Dialog>
      <Dialog open={confirmDelete} onClose={() => { if (!deleting) setConfirmDelete(false) }} maxWidth="sm" fullWidth>
        <DialogTitle>删除当前计划</DialogTitle>
        <DialogContent><Typography variant="body2">确认删除「{current?.file_name}」吗？仅无引用批次可删除；有关联的任务映射或风险记录时服务端会拒绝，保留原版本出处。</Typography></DialogContent>
        <DialogActions><Button disabled={deleting} onClick={() => setConfirmDelete(false)}>取消</Button><Button disabled={deleting} color="error" variant="contained" onClick={onDelete}>{deleting ? '删除中…' : '删除'}</Button></DialogActions>
      </Dialog>
    </Box>
  )
}

/* ============================== 小型渲染件 ============================== */

const HeadCell: React.FC<{ children: React.ReactNode; align?: 'left' | 'right' | 'center' }> = ({ children, align = 'left' }) => (
  <TableCell align={align} sx={{ fontWeight: 700, color: '#44515F', whiteSpace: 'nowrap', fontSize: 12.5 }}>{children}</TableCell>
)

const unit = (u: string | null | undefined) =>
  u ? <Typography component="span" variant="caption" sx={{ color: '#9AA5B1', ml: 0.5 }}>{u}</Typography> : null

/** 纯数值（可负）单元格：null → "—"；负数红、正数绿、零灰，仅用于「差」列（偏差方向语义） */
const percentText = (value: number | null | undefined) => value == null ? '—' : `${value.toFixed(1)}%`
const PaperSummary: React.FC<{ current: P6ImportDetail | null; aligned: number; total: number; onConfigure: () => void }> = ({ current, aligned, total, onConfigure }) => <Box sx={{ mb: 2, p: 1.5, border: '1px solid #E2E8F0', bgcolor: '#fff', display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap' }}><Box sx={{ flex: 1 }}><Typography variant="body2">{current ? `当前计划版本：${current.file_name}` : '尚未选择 P6 基线'}</Typography><Typography variant="caption" color="text.secondary">{current ? `${aligned}/${total} 项有分项参考关联（不分配实绩）` : '先选择计划版本；正式实绩核对需要确认计量任务映射。'}</Typography></Box><Button size="small" onClick={onConfigure}>查看基线关联</Button></Box>

const ProgressBarSafe: React.FC<{ done: number; total: number }> = ({ done, total }) => {
  const pct = total > 0 ? Math.min(100, Math.round((done / total) * 100)) : 0
  return (
    <Box sx={{ width: '100%' }}>
      <Box sx={{ width: '100%', height: 6, bgcolor: '#E8EDF2', borderRadius: 3, overflow: 'hidden' }}>
        <Box sx={{ width: `${pct}%`, height: '100%', bgcolor: pct >= 100 ? '#2E7D5B' : '#1565A0', borderRadius: 3, transition: 'width .4s ease' }} />
      </Box>
      <Typography variant="caption" sx={{ color: '#9AA5B1', mt: 0.5, display: 'block' }}>对齐率 {pct}%</Typography>
    </Box>
  )
}

export default P6AlignmentPage
