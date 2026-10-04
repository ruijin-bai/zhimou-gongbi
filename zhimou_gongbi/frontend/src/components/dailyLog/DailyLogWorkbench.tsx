/** 日报工作区：施工文档、证据对照和当前办理。 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Accordion, AccordionDetails, AccordionSummary, Alert, Autocomplete, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent,
  DialogTitle, Grid, IconButton, Menu, MenuItem, Pagination, Paper, Stack, TextField, Tooltip, Typography,
} from '@mui/material'
import SaveIcon from '@mui/icons-material/Save'
import SendIcon from '@mui/icons-material/Send'
import AddPhotoAlternateIcon from '@mui/icons-material/AddPhotoAlternate'
import PhotoLibraryIcon from '@mui/icons-material/PhotoLibrary'
import AutoAwesomeIcon from '@mui/icons-material/AutoAwesome'
import RestoreIcon from '@mui/icons-material/Restore'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'
import HistoryIcon from '@mui/icons-material/History'
import CheckCircleOutlineIcon from '@mui/icons-material/CheckCircleOutline'
import ContentCopyIcon from '@mui/icons-material/ContentCopy'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import MoreHorizIcon from '@mui/icons-material/MoreHoriz'
import PageHeader from '../common/PageHeader'
import { useNavigate, useLocation } from 'react-router-dom'
import { dailyLogsApi } from '../../api/dailyLogs'
import { imagesApi, getImageApiUrl, getImageObjectUrl } from '../../api/images'
import AuthImage from '../image/AuthImage'
import { recognitionApi } from '../../api/recognition'
import { factLedgerApi, type ConstructionTask } from '../../api/factLedger'
import { projectsApi } from '../../api/projects'
import { vocabularyApi } from '../../api/vocabulary'
import { useAuth } from '../../hooks/useAuth'
import { useProject } from '../../store/ProjectContext'
import { useUIContext } from '../../store/UIContext'
import { formatYuan } from '../../utils/formatMoney'
import {
  clearDraft, evaluateDraft, saveDraft, type DailyLogDraft,
} from '../../utils/dailyLogDraft'
import type { DailyLog, DailyLogDetail, SiteImage } from '../../types'
import EvidenceReviewPanel from './EvidenceReviewPanel'
import { isContextReturnPath, withReturnContext } from '../../utils/returnContext'

/* ------------------------------------------------------------------ */
/* 字段定义                                                            */
/* ------------------------------------------------------------------ */

/** AI 识别能覆盖的字段（与后端 ai_draft_snapshot 的 key 一致） */
const AI_FIELDS = [
  'construction_part', 'process', 'personnel', 'machinery',
  'materials', 'completion', 'issues',
] as const

interface FieldDef {
  key: string
  label: string
  rows: number
  /** AI 会写的字段才有"原稿对照" */
  ai: boolean
  hint?: string
  /**
   * 人每次都要动的手 —— 只有这类字段默认展开。
   * 其余栏目默认折叠成一行摘要（AI 已填的标「点开确认」，空的标「点开填写」），
   * 折叠不影响提交，只是不占视线：填报页从「9 个框扑面而来」变成「先填今天的数」。
   */
  primary?: boolean
}

const FIELDS: FieldDef[] = [
  { key: 'weather', label: '天气', rows: 1, ai: false },
  { key: 'construction_part', label: '施工部位', rows: 1, ai: true },
  { key: 'crew', label: '施工班组', rows: 1, ai: false },
  { key: 'process', label: '工序内容', rows: 3, ai: true, hint: '干了什么，是日报的主体' },
  { key: 'personnel', label: '人员投入', rows: 2, ai: true },
  { key: 'machinery', label: '机械投入', rows: 2, ai: true },
  { key: 'materials', label: '材料使用', rows: 2, ai: true },
  { key: 'completion', label: '完成情况', rows: 2, ai: true, primary: true },
  { key: 'issues', label: '现场问题', rows: 2, ai: true, hint: '没有问题可填无' },
  { key: 'next_day_plan', label: '次日计划', rows: 2, ai: false },
]

interface StructuredDef {
  key: string
  label: string
  unit?: string
  money?: boolean
  hint?: string
}

const STRUCTURED: StructuredDef[] = [
  { key: 'personnel_count', label: '现场人数', unit: '人' },
  { key: 'machinery_count', label: '机械台数', unit: '台' },
  { key: 'quantity_done', label: '完成工程量' },
  { key: 'completion_percent', label: '完成度', unit: '%' },
  { key: 'daily_output_value', label: '当日产值', money: true, hint: '有单价时按 工程量 × 单价 自动计算' },
]

const STATUS_LABEL: Record<string, string> = {
  draft: '草稿 · 待提交', pending_review: '待复核', submitted: '已批准', returned: '已退回 · 待修改',
}
const STATUS_COLOR: Record<string, string> = {
  draft: '#5A6675', pending_review: '#1565A0', submitted: '#2E7D5B', returned: '#C0392B',
}

const errText = (e: unknown, fallback: string): string => {
  const anyE = e as { response?: { data?: { message?: string } }; message?: string }
  return anyE?.response?.data?.message || anyE?.message || fallback
}

const shortDate = (iso: string | null | undefined): string => {
  if (!iso) return '—'
  const m = iso.match(/(\d{4})-(\d{2})-(\d{2})/)
  return m ? `${m[1]}-${m[2]}-${m[3]}` : iso
}

/* ------------------------------------------------------------------ */
/* 组件                                                                */
/* ------------------------------------------------------------------ */

interface Props {
  log: DailyLogDetail
  onSaved?: () => void
  onStatusChange?: (updated?: DailyLog) => void | Promise<void>
}

const DailyLogWorkbench: React.FC<Props> = ({ log, onSaved, onStatusChange }) => {
  const { user, token, canCreateRecords, canReview } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const { currentProject, projectKey } = useProject()
  const { showSnackbar, setUnsavedChanges, requestNavigation } = useUIContext()
  const fileRef = useRef<HTMLInputElement>(null)

  /** 从「新建日报」页带过来的建议日量（不落库，未保存等于没填） */
  const routeState = (location.state as { suggestedQuantity?: number; suggestedUnit?: string } | null) || {}

  const [data, setData] = useState<Record<string, string>>({})
  const [dirty, setDirty] = useState(false)
  const [saving, setSaving] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [readiness, setReadiness] = useState<{ ready: boolean; missing: string[]; image_count: number; ledger_ready?: boolean; ledger_missing?: string[] } | null>(null)
  const [thumbs, setThumbs] = useState<Record<string, string>>({})
  const [pickerOpen, setPickerOpen] = useState(false)
  const [libraryImages, setLibraryImages] = useState<SiteImage[]>([])
  const [librarySel, setLibrarySel] = useState<string[]>([])
  const [libraryMode, setLibraryMode] = useState<'workpoint' | 'unassigned'>('workpoint')
  const [libraryPage, setLibraryPage] = useState(1)
  const [libraryTotal, setLibraryTotal] = useState(0)
  const [libraryLoading, setLibraryLoading] = useState(false)
  const [libraryError, setLibraryError] = useState('')
  const [libraryReload, setLibraryReload] = useState(0)
  const libraryRequest = useRef(0)
  const [mutationBusy, setMutationBusy] = useState(false)
  const suggestionUsed = useRef<string>()
  const initializedBaseline = useRef<string>()
  const serverData = useRef<Record<string, string>>({})
  const [recognizing, setRecognizing] = useState(false)
  const [reviewBusy, setReviewBusy] = useState(false)
  const [preview, setPreview] = useState('')
  const [versions, setVersions] = useState<{ open: boolean; items: unknown[] }>({ open: false, items: [] })
  /** 非重点栏目的展开态：默认全折叠，点了才展开（折叠不影响提交） */
  const [moreAnchor, setMoreAnchor] = useState<HTMLElement | null>(null)
  const [readinessError, setReadinessError] = useState('')
  const [tasks, setTasks] = useState<ConstructionTask[]>([])
  const [tasksLoading, setTasksLoading] = useState(false)
  const [tasksError, setTasksError] = useState('')
  const taskRequest = useRef(0)
  const dictionaryRequest = useRef(0)
  const [dictionary, setDictionary] = useState<{ crew: string[]; process: string[]; unit: string[] }>({ crew: [], process: [], unit: [] })
  const [dictionaryError, setDictionaryError] = useState('')
  const identity = JSON.stringify([user?.id, token, currentProject?.id, projectKey, log.id, log.workpoint_id])
  const identityRef = useRef(identity)
  identityRef.current = identity
  const identityEpoch = useRef({ key: identity, value: 0 })
  if (identityEpoch.current.key !== identity) identityEpoch.current = { key: identity, value: identityEpoch.current.value + 1 }
  const projectMismatch = !!log.project_id && currentProject?.id !== log.project_id
  useEffect(() => {
    setSaving(false); setSubmitting(false); setReviewBusy(false); setMutationBusy(false)
    return () => { identityEpoch.current.value += 1 }
  }, [identity])
  /**
   * 本地草稿提示。
   * `recoverable`：本地比服务器新，可以提供一键恢复；
   * `conflict`：编辑期间远端已更新（可能别人复核过），不静默覆盖，必须让人明确选择。
   */
  const [draftNotice, setDraftNotice] = useState<
    { kind: 'recoverable' | 'conflict'; draft: DailyLogDraft; changedKeys: string[] } | null
  >(null)

  const snapshot = log.ai_draft_snapshot || null
  const images = log.images || []
  /** 只有草稿/已退回状态允许编辑；其它状态一律只读 */
  const canEdit = canCreateRecords && ((log.status || 'draft') === 'draft' || log.status === 'returned')

  useEffect(() => { setPickerOpen(false); setLibrarySel([]); libraryRequest.current += 1 }, [identity])
  useEffect(() => {
    const request = ++libraryRequest.current
    setLibraryImages([]); setLibraryError(''); setLibraryTotal(0)
    if (!pickerOpen || !log.project_id || projectMismatch) { setLibraryLoading(false); return }
    setLibraryLoading(true)
    imagesApi.list({ project_id: log.project_id, page: libraryPage, page_size: 24,
      start_date: log.date, end_date: log.date,
      ...(libraryMode === 'workpoint' ? { workpoint_id: log.workpoint_id } : { unassigned: true }),
    }).then(res => {
      if (request !== libraryRequest.current || identityRef.current !== identity) return
      const bound = new Set(images.map(image => image.id))
      setLibraryImages(res.data.items.filter(image => !bound.has(image.id)))
      setLibraryTotal(res.data.total)
    }).catch(e => {
      if (request === libraryRequest.current && identityRef.current === identity) setLibraryError(errText(e, '影像库加载失败'))
    }).finally(() => {
      if (request === libraryRequest.current && identityRef.current === identity) setLibraryLoading(false)
    })
    return () => { libraryRequest.current += 1 }
  }, [pickerOpen, libraryMode, libraryPage, libraryReload, identity, log.date, images.map(image => image.id).join(',')])

  useEffect(() => {
    const token = ++taskRequest.current
    setTasks([]); setTasksError('')
    if (!log.project_id || projectMismatch) { setTasksLoading(false); return }
    setTasksLoading(true)
    factLedgerApi.listTasks({ project_id: log.project_id, workpoint_id: log.workpoint_id, include_closed: true })
      .then(res => {
        if (token !== taskRequest.current || identityRef.current !== identity) return
        setTasks((res.data.items || []).filter(task => task.project_id === log.project_id && task.workpoint_id === log.workpoint_id))
      })
      .catch(e => { if (token === taskRequest.current && identityRef.current === identity) setTasksError(errText(e, '施工任务加载失败')) })
      .finally(() => { if (token === taskRequest.current && identityRef.current === identity) setTasksLoading(false) })
    return () => { taskRequest.current += 1 }
  }, [identity, log.project_id, log.workpoint_id, projectMismatch])

  useEffect(() => {
    const token = ++dictionaryRequest.current
    setDictionary({ crew: [], process: [], unit: [] }); setDictionaryError('')
    if (!log.project_id || projectMismatch) return
    Promise.allSettled([projectsApi.getDictionaries(log.project_id), vocabularyApi.units()]).then(([words, units]) => {
      if (token !== dictionaryRequest.current || identityRef.current !== identity) return
      const strings = (value: unknown) => Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string' && !!item.trim()) : []
      const source = words.status === 'fulfilled' ? words.value.data : undefined
      const knownUnits = units.status === 'fulfilled' ? strings(units.value.data.units) : []
      setDictionary({ crew: strings(source?.crew), process: strings(source?.process), unit: [...new Set([...strings(source?.unit), ...knownUnits])] })
      if (words.status === 'rejected' || units.status === 'rejected') setDictionaryError('部分填写候选暂时无法加载，可继续自由填写并人工保存；已填内容保留。')
    })
    return () => { dictionaryRequest.current += 1 }
  }, [identity, log.project_id, projectMismatch])

  /* ---------------- 表单初值 ---------------- */
  useEffect(() => {
    // StrictMode replays setup. Initialize each server/editability baseline once,
    // so replay cannot erase unsaved suggested quantity or consume it twice.
    const baseline = `${log.id}:${log.updated_at || ""}:${canEdit}`
    if (initializedBaseline.current === baseline) return
    initializedBaseline.current = baseline
    const initial: Record<string, string> = {}
    FIELDS.forEach((f) => {
      const raw = (log as unknown as Record<string, unknown>)[f.key]
      initial[f.key] = raw === null || raw === undefined ? '' : String(raw)
    })
    STRUCTURED.forEach(f => {
      const raw = (log as unknown as Record<string, unknown>)[f.key]
      initial[f.key] = raw === null || raw === undefined ? '' : String(raw)
    })
    initial.quantity_unit = log.quantity_unit || ''
    initial.work_task_id = log.work_task_id || ''
    serverData.current = { ...initial }
    if (!canEdit) { setData(initial); setDraftNotice(null); setDirty(false); return }
    const verdict = evaluateDraft(log.id, log.updated_at || '', initial)
    let suggested = false
    if (suggestionUsed.current !== log.id && initial.quantity_done === '' && routeState.suggestedQuantity != null) {
      initial.quantity_done = String(routeState.suggestedQuantity)
      if (!initial.quantity_unit) initial.quantity_unit = routeState.suggestedUnit || ''
      suggested = true
    }
    suggestionUsed.current = log.id
    setData(initial)
    setDirty(suggested)
    if (verdict.kind === 'recoverable' || verdict.kind === 'conflict') {
      setDraftNotice({ kind: verdict.kind, draft: verdict.draft, changedKeys: verdict.changedKeys })
    } else { setDraftNotice(null); if (verdict.kind === 'stale') clearDraft(log.id) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [log.id, log.updated_at, canEdit])

  /**
   * 本地草稿自动留底（防丢）。
   * 覆盖两个真实事故：① 正文写了一半去补影像，补图后详情刷新把表单重置；
   * ② 未保存时刷新/离页/断网。草稿只在"有改动且可编辑"时写，服务器详情变化不写入。
   */
  useEffect(() => {
    if (!canEdit || !dirty) return
    const timer = setTimeout(() => { saveDraft(log.id, log.updated_at || '', data) }, 600)
    return () => clearTimeout(timer)
    // canEdit 依赖 status，这里以 log.status 触发即可
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, dirty, log.id, log.updated_at, log.status])

  /** 有未保存改动时离页/刷新给出浏览器原生确认 */
  useEffect(() => {
    if (!dirty && !saving && !submitting && !recognizing && !mutationBusy && !reviewBusy) return
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault()
      e.returnValue = ''
    }
    window.addEventListener('beforeunload', onBeforeUnload)
    return () => window.removeEventListener('beforeunload', onBeforeUnload)
  }, [dirty, saving, submitting, recognizing, mutationBusy, reviewBusy])

  /* ---------------- 提交前检查 ---------------- */
  const loadReadiness = useCallback(() => {
    setReadinessError('')
    dailyLogsApi.getReadiness(log.id)
      .then((res) => setReadiness(res.data))
      .catch(() => { setReadiness(null); setReadinessError('暂时无法检查，请重试') })
  }, [log.id])

  useEffect(() => { loadReadiness() }, [loadReadiness])

  /* ---------------- 影像缩略图（鉴权图换 Blob URL） ---------------- */
  const imagesKey = images.map((i) => i.id).join(',')
  useEffect(() => {
    if (!images.length) { setThumbs({}); return }
    let alive = true
    const created: string[] = []
    Promise.all(images.map(async (img) => {
      try {
        const url = await getImageObjectUrl(getImageApiUrl(img.id, 'thumbnail'))
        created.push(url)
        return [img.id, url] as const
      } catch { return null }
    })).then((rows) => {
      if (!alive) return
      const map: Record<string, string> = {}
      rows.forEach((r) => { if (r) map[r[0]] = r[1] })
      setThumbs(map)
    })
    return () => { alive = false; created.forEach((u) => URL.revokeObjectURL(u)) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [imagesKey])

  /* ---------------- 字段状态（口径与看板同源：strip 后比较） ---------------- */
  const fieldState = useMemo(() => {
    const map: Record<string, { hasAi: boolean; modified: boolean; original: string }> = {}
    AI_FIELDS.forEach((key) => {
      const original = ((snapshot?.[key] as string) || '').trim()
      const current = (data[key] || '').trim()
      map[key] = { hasAi: !!original, modified: !!original && current !== original, original }
    })
    return map
  }, [snapshot, data])

  const aiStats = useMemo(() => {
    const keys = AI_FIELDS.filter((k) => fieldState[k]?.hasAi)
    const modified = keys.filter((k) => fieldState[k].modified)
    return { total: keys.length, modified: modified.length }
  }, [fieldState])

  const aiDraftedFieldCount = useMemo(
    () => FIELDS.filter((f) => f.ai && fieldState[f.key]?.hasAi).length,
    [fieldState],
  )

  /* ---------------- 保存 / 提交 ---------------- */
  const patchPayload = () => {
    const num = (v: string) => (v.trim() === '' ? null : Number(v))
    return {
      work_task_id: data.work_task_id || null,
      weather: data.weather || null,
      construction_part: data.construction_part || null,
      crew: data.crew || null,
      process: data.process || null,
      personnel: data.personnel || null,
      machinery: data.machinery || null,
      materials: data.materials || null,
      completion: data.completion || null,
      issues: data.issues || null,
      next_day_plan: data.next_day_plan || null,
      personnel_count: num(data.personnel_count),
      machinery_count: num(data.machinery_count),
      quantity_done: num(data.quantity_done),
      quantity_unit: data.quantity_unit || null,
      completion_percent: num(data.completion_percent),
      daily_output_value: num(data.daily_output_value),
    }
  }

  const handleSave = async (): Promise<boolean> => {
    if (!canEdit || saving || reviewBusy || draftNotice || projectMismatch) return false
    if (data.work_task_id && (tasksLoading || tasksError || !selectedTask || selectedTask.status !== 'open')) {
      showSnackbar('所选施工任务尚未核实或已失效，请重新选择后保存', 'warning'); return false
    }
    const operationIdentity = identity
    const operationEpoch = identityEpoch.current.value
    const operationUrl = window.location.href
    setSaving(true)
    try {
      await dailyLogsApi.update(log.id, patchPayload())
      if (identityRef.current !== operationIdentity || identityEpoch.current.value !== operationEpoch || window.location.href !== operationUrl) return false
      setDirty(false)
      // 已落库：本地草稿完成使命，立刻清掉，避免下次打开误提示"有未保存内容"
      clearDraft(log.id)
      setDraftNotice(null)
      showSnackbar('已保存', 'success')
      loadReadiness()
      await onSaved?.()
      return true
    } catch (e) {
      if (identityRef.current !== operationIdentity || identityEpoch.current.value !== operationEpoch || window.location.href !== operationUrl) return false
      showSnackbar(errText(e, '保存失败'), 'error')
      return false
    } finally {
      if (identityRef.current === operationIdentity && identityEpoch.current.value === operationEpoch) setSaving(false)
    }
  }

  const handleSubmit = async () => {
    if (!canEdit || editBusy || draftNotice) return
    if (data.work_task_id && (tasksLoading || tasksError || !selectedTask || selectedTask.status !== 'open')) {
      showSnackbar('所选施工任务尚未核实或已失效，请重新选择后提交', 'warning'); return
    }
    if (data.quantity_done?.trim() && !data.work_task_id) {
      showSnackbar('填写工程量前请明确选择施工任务；无任务记录不进入任务统计', 'warning'); return
    }
    const operationIdentity = identity
    const operationEpoch = identityEpoch.current.value
    const operationUrl = window.location.href
    setSubmitting(true)
    try {
      // 状态流转不携带表单内容；有改动必须先保存成功，避免"已提交但内容没入库"
      if (dirty && !(await handleSave())) return
      if (identityRef.current !== operationIdentity || identityEpoch.current.value !== operationEpoch || window.location.href !== operationUrl) return
      const submitted = await dailyLogsApi.submit(log.id)
      if (identityRef.current !== operationIdentity || identityEpoch.current.value !== operationEpoch || window.location.href !== operationUrl) return
      // 已提交：本地草稿不再需要
      clearDraft(log.id)
      setDraftNotice(null)
      showSnackbar('已提交复核', 'success')
      await onStatusChange?.(submitted.data)
      if (identityRef.current !== operationIdentity || identityEpoch.current.value !== operationEpoch || window.location.href !== operationUrl) return
      if (!isContextReturnPath(new URLSearchParams(location.search).get('from') || '')) navigate('/dashboard')
    } catch (e) {
      if (identityRef.current !== operationIdentity || identityEpoch.current.value !== operationEpoch || window.location.href !== operationUrl) return
      showSnackbar(errText(e, '提交失败'), 'error')
      loadReadiness()
    } finally {
      if (identityRef.current === operationIdentity && identityEpoch.current.value === operationEpoch) setSubmitting(false)
    }
  }

  const editBusy = saving || submitting || recognizing || mutationBusy || reviewBusy || projectMismatch
  const selectedTask = tasks.find(task => task.id === data.work_task_id)
  const invalidTask = !!data.work_task_id && !tasksLoading && !tasksError && (!selectedTask || selectedTask.status !== 'open')
  useEffect(() => {
    setUnsavedChanges(dirty || editBusy, !editBusy && dirty ? handleSave : undefined, editBusy ? { blocked: true, message: '当前记录正在保存或处理影像，请等待完成再离开。' } : undefined)
    return () => setUnsavedChanges(false)
  }, [dirty, editBusy, data, setUnsavedChanges, log.id])

  /** 复制上一条同分项日报的常用字段（每天填的内容高度相似，从零填没必要） */
  const handleCopyPrevious = async () => {
    if (editBusy) return
    setMutationBusy(true)
    try {
      if (dirty && !(await handleSave())) return
      const res = await dailyLogsApi.copyFromPrevious(log.id)
      const copied = res.data?.copied_fields || []
      if (copied.length === 0) {
        showSnackbar('这个分项还没有可参照的历史日报', 'info')
        return
      }
      showSnackbar(`已复制 ${copied.length} 个栏目：${copied.join('、')}`, 'success')
      await onSaved?.()
    } catch (e) {
      showSnackbar(errText(e, '复制失败'), 'error')
    } finally { setMutationBusy(false) }
  }

  /* ---------------- 影像操作 ---------------- */
  const reloadImages = async () => { await onSaved?.() }

  const handleUpload = async (files: FileList | null) => {
    if (!files || files.length === 0) return
    if (editBusy) return
    setMutationBusy(true)
    try {
      if (dirty && !(await handleSave())) return
      const res = await imagesApi.upload(
        Array.from(files), log.workpoint_id, undefined, 'upload', currentProject?.id || undefined,
      )
      const created = (res.data as unknown as { items?: { id: string }[] } | { id: string }[] | undefined)
      const ids = Array.isArray(created) ? created.map((i) => i.id) : (created?.items || []).map((i) => i.id)
      if (ids.length === 0) {
        showSnackbar('上传成功但未拿到影像 ID，请刷新后手动绑定', 'warning')
        return
      }
      await dailyLogsApi.bindImages(log.id, ids)
      showSnackbar(`已上传并绑定 ${ids.length} 张现场影像`, 'success')
      await reloadImages()
    } catch (e) {
      showSnackbar(errText(e, '上传失败'), 'error')
    } finally {
      setMutationBusy(false)
      if (fileRef.current) fileRef.current.value = ''
    }
  }

  const openPicker = async () => {
    if (editBusy || draftNotice) return
    setLibraryMode('workpoint'); setLibraryPage(1); setLibraryImages([]); setLibraryError('')
    setPickerOpen(true)
    setLibrarySel([])
  }

  const handleFillRecognition = async () => {
    if (!canEdit || editBusy || draftNotice || !images.length) return
    const operationIdentity = identity
    const operationEpoch = identityEpoch.current.value
    const isCurrent = () => identityRef.current === operationIdentity && identityEpoch.current.value === operationEpoch
    setMutationBusy(true)
    try {
      let version = log.version
      if (dirty) {
        if (!(await handleSave()) || !isCurrent()) return
        version = (await dailyLogsApi.getDetail(log.id)).data.version
      }
      if (!isCurrent()) return
      const res = await dailyLogsApi.fillFromRecognition(log.id, version)
      if (!isCurrent()) return
      showSnackbar(res.data.filled_fields.length ? `已补充 ${res.data.filled_fields.length} 个空白栏目，请人工核对` : '没有可补充的空白栏目；已有内容保留', 'info')
      await onSaved?.()
    } catch (e) { if (isCurrent()) showSnackbar(errText(e, '补充识别内容失败'), 'error') }
    finally { if (isCurrent()) setMutationBusy(false) }
  }

  const confirmPick = async () => {
    if (librarySel.length === 0) return
    if (editBusy) return
    const operationIdentity = identity
    const operationEpoch = identityEpoch.current.value
    const isCurrent = () => identityRef.current === operationIdentity && identityEpoch.current.value === operationEpoch
    setMutationBusy(true)
    try {
      if (dirty && !(await handleSave())) return
      if (!isCurrent()) return
      await dailyLogsApi.bindImages(log.id, librarySel)
      if (!isCurrent()) return
      showSnackbar(`已绑定 ${librarySel.length} 张影像`, 'success')
      setPickerOpen(false)
      await reloadImages()
    } catch (e) {
      if (isCurrent()) showSnackbar(errText(e, '绑定失败'), 'error')
    } finally { if (isCurrent()) setMutationBusy(false) }
  }

  const handleUnbind = async (imageId: string) => {
    if (editBusy) return
    setMutationBusy(true)
    try {
      if (dirty && !(await handleSave())) return
      await dailyLogsApi.unbindImage(log.id, imageId)
      showSnackbar('已解绑', 'success')
      await reloadImages()
    } catch (e) {
      showSnackbar(errText(e, '解绑失败'), 'error')
    } finally { setMutationBusy(false) }
  }

  /** 批量识别：把还没识别的影像送去做 AI 识别 */
  const handleRecognize = async () => {
    // RecognitionStatus 只有 pending / recognized / failed：
    // pending 是没识别过，failed 是失败可重试，两者都需要送识别；recognized 跳过。
    const pending = images.filter((i) => i.recognition_status !== 'recognized')
    const targets = (pending.length ? pending : images).map((i) => i.id)
    if (targets.length === 0) return
    if (editBusy) return
    setRecognizing(true)
    try {
      if (dirty && !(await handleSave())) return
      await recognitionApi.recognizeBatch(targets)
      showSnackbar(`已提交 ${targets.length} 张影像识别，完成后刷新查看`, 'success')
      await reloadImages()
    } catch (e) {
      showSnackbar(errText(e, '识别失败（可能是 AI 服务不可用）'), 'error')
    } finally {
      setRecognizing(false)
    }
  }

  const unrecognizedCount = images.filter((i) => i.recognition_status !== 'recognized').length

  /* ---------------- 渲染 ---------------- */
  const status = log.status || 'draft'
  const missing = readiness?.missing || []

  const renderField = (field: FieldDef) => {
    const st = fieldState[field.key]
    return <Box key={field.key} sx={{ minWidth: 0 }}>
      <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 0.75 }}>
        <Typography sx={{ fontSize: 13, fontWeight: 600 }}>{field.label}</Typography>
        {st?.hasAi && <Chip size="small" label={st.modified ? '已修改 AI 建议' : 'AI 建议 · 请核对'} variant="outlined" sx={{ height: 20, fontSize: 10.5 }} />}
      </Stack>
      {canEdit && field.key === 'crew' ? <Autocomplete freeSolo options={dictionary.crew} value={data.crew || ''} inputValue={data.crew || ''} disabled={editBusy || !!draftNotice}
        onChange={(_, value) => { setData(d => ({ ...d, crew: value || '' })); setDirty(true) }}
        onInputChange={(_, value, reason) => { if (reason === 'input' || reason === 'clear') { setData(d => ({ ...d, crew: value })); setDirty(true) } }}
        renderInput={params => <TextField {...params} label="施工班组" placeholder="自由填写或选择项目候选" />} /> : canEdit ? <TextField disabled={editBusy || !!draftNotice} fullWidth multiline={field.rows > 1} minRows={field.rows} maxRows={7}
        inputProps={{ 'aria-label': field.label }} value={data[field.key] || ''}
        onChange={e => { setData(d => ({ ...d, [field.key]: e.target.value })); setDirty(true) }}
        placeholder={`填写${field.label}`} />
        : <Typography sx={{ fontSize: 14, lineHeight: 1.9, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', color: data[field.key] ? 'text.primary' : 'text.secondary' }}>{data[field.key] || '未记录'}</Typography>}
      {canEdit && field.key === 'process' && dictionary.process.length > 0 && <TextField select fullWidth size="small" label="项目工序候选（选择后替换正文）" value="" disabled={editBusy || !!draftNotice} sx={{ mt: 1 }}
        onChange={e => { setData(d => ({ ...d, process: e.target.value })); setDirty(true) }}>
        <MenuItem value="">正文仍可自由填写</MenuItem>{dictionary.process.map(value => <MenuItem key={value} value={value}>{value}</MenuItem>)}
      </TextField>}
    </Box>
  }
  const mainFields = FIELDS.filter(f => ['construction_part', 'crew', 'process', 'completion', 'issues', 'next_day_plan'].includes(f.key))
  const extraFields = FIELDS.filter(f => !mainFields.includes(f))
  return (
    <Box data-testid="daily-workbench">
      <PageHeader title={canEdit ? '填写施工日报' : '施工日报详情'} subtitle={`${shortDate(log.date)} · ${log.workpoint_name || log.construction_part || '尚未填写施工部位'}`}
        action={<Stack direction="row" spacing={1} alignItems="center">
          <Chip label={STATUS_LABEL[status]} size="small" sx={{ color: STATUS_COLOR[status], bgcolor: STATUS_COLOR[status] + '12' }} />
          <IconButton aria-label="记录操作" onClick={e => setMoreAnchor(e.currentTarget)}><MoreHorizIcon /></IconButton>
        </Stack>} />
      <Menu anchorEl={moreAnchor} open={!!moreAnchor} onClose={() => setMoreAnchor(null)}>
        <MenuItem disabled={editBusy || dirty || !!draftNotice || projectMismatch} onClick={() => {
          setMoreAnchor(null)
          navigate(`/project-control/ledger?${new URLSearchParams({ view: 'effects', purpose: 'daily_log', from: `/daily-logs/${log.id}`, work_task_id: data.work_task_id || '' })}`)
        }}>记录本次使用效果</MenuItem>
        <MenuItem onClick={async () => { setMoreAnchor(null); try { const res = await dailyLogsApi.getVersions(log.id); setVersions({ open: true, items: res.data || [] }) } catch { showSnackbar('版本记录取不到，请重试', 'error') } }}><HistoryIcon fontSize="small" sx={{ mr: 1 }} />历史版本</MenuItem>
        {canEdit && <MenuItem disabled={editBusy || !!draftNotice} onClick={() => { setMoreAnchor(null); void handleCopyPrevious() }}><ContentCopyIcon fontSize="small" sx={{ mr: 1 }} />复制上一条常用内容</MenuItem>}
      </Menu>
      {draftNotice && <Alert severity={draftNotice.kind === 'conflict' ? 'warning' : 'info'} sx={{ mb: 2 }} action={<Stack direction="row" spacing={1}>
        {draftNotice.kind === 'recoverable' && <Button onClick={() => { setData({ ...serverData.current, ...draftNotice.draft.values }); setDirty(true); setDraftNotice(null) }}>恢复</Button>}
        <Button onClick={() => { clearDraft(log.id); setData({ ...serverData.current }); setDirty(false); setDraftNotice(null) }}>{draftNotice.kind === 'conflict' ? '丢弃本地，载入服务器版本' : '丢弃草稿'}</Button>
      </Stack>}>
        {draftNotice.kind === 'conflict' ? '服务器内容已更新，请先处理本地草稿冲突。' : '有上次未保存的内容，可以恢复后继续填写。'}
        <Typography variant="caption" display="block">涉及：{draftNotice.changedKeys.join('、') || '—'}</Typography>
      </Alert>}
      {status === 'returned' && <Alert severity="warning" sx={{ mb: 2 }}><b>请按退回意见修改：</b>{log.last_return?.reason || '修改后重新提交'}<Typography variant="caption" display="block">{log.last_return?.operator_name || '复核人'} {log.last_return?.returned_at?.slice(0, 16).replace('T', ' ')}</Typography></Alert>}
      {status === 'pending_review' && <Alert severity="info" sx={{ mb: 2 }}>
        <Box>已提交复核，等待有权限的人员独立核对。当前记录尚未成为批准实绩；如需修改，请由复核人员退回。</Box>
        {canReview && <Button sx={{ mt: 0.75 }} disabled={editBusy} onClick={() => requestNavigation(() => navigate(withReturnContext(`/review?focus=${log.id}`, `${location.pathname}${location.search}`)))}>进入证据复核</Button>}
      </Alert>}
      {projectMismatch && <Alert severity="warning" sx={{ mb: 2 }}>当前项目与日报项目不一致，已暂停编辑，请返回该日报所属项目。</Alert>}
      {dictionaryError && <Alert severity="info" sx={{ mb: 2 }}>{dictionaryError}</Alert>}
      <EvidenceReviewPanel logId={log.id} version={log.version} sourceKey={`${log.updated_at}:${log.status}:${log.work_task_id}:${imagesKey}`}
        dirty={dirty || !!draftNotice} disabled={editBusy} canApply={canEdit && !projectMismatch}
        onBusyChange={setReviewBusy} onApplySuggestion={text => {
          if (!canEdit || editBusy || dirty || draftNotice || projectMismatch || localStorage.getItem('token') !== token) return
          setData(current => ({ ...current, next_day_plan: [current.next_day_plan?.trim(), text].filter(Boolean).join('\n') }))
          setDirty(true); showSnackbar('补证建议已加入待确认草稿，请核对后保存；尚未提交或批准', 'info')
        }} />

      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', lg: 'minmax(0, 1fr) 320px' }, gap: 2, alignItems: 'start' }}>
        <Paper variant="outlined" component="article" sx={{ p: { xs: 2, md: 3 }, minWidth: 0 }}>
          <Typography component="h2" sx={{ fontSize: 18, fontWeight: 700, mb: 0.5 }}>{log.construction_part || log.workpoint_name || '当日施工记录'}</Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2.5 }}>{canEdit ? '先选择施工任务，再核对完成数量与施工内容。AI 建议需由你核实。' : '以下为已保存的施工内容与数量，影像可在右侧对照。'}</Typography>
          <Stack spacing={1} sx={{ mb: 2.5 }}>
            {canEdit ? <TextField select label="本次施工任务" SelectProps={{ inputProps: { 'aria-label': '本次施工任务' } }} value={data.work_task_id || ''} disabled={editBusy || !!draftNotice || tasksLoading || !!tasksError}
              onChange={e => { setData(d => ({ ...d, work_task_id: e.target.value })); setDirty(true) }} helperText="任务只决定事实归属，选择后不会改写已填的数量、单位或产值。">
              <MenuItem value="">未关联施工任务</MenuItem>
              {data.work_task_id && !tasks.some(task => task.id === data.work_task_id) && <MenuItem value={data.work_task_id} disabled>原绑定任务未找到，请核对</MenuItem>}
              {tasks.map(task => <MenuItem key={task.id} value={task.id} disabled={task.status !== 'open'}>{task.process_name || task.process_code} · {task.process_code}{task.status !== 'open' ? '（已关闭）' : ''}</MenuItem>)}
            </TextField> : <Typography variant="body2">施工任务：{selectedTask?.process_name || selectedTask?.process_code || (log.work_task_id ? '绑定任务资料未取得' : '未关联')}</Typography>}
            {tasksLoading && <Typography variant="caption" color="text.secondary">正在核对本工点施工任务…</Typography>}
            {tasksError && <Alert severity="warning">{tasksError}；当前不改动任务绑定。</Alert>}
            {invalidTask && <Alert severity="warning">原施工任务已关闭或不属于当前工点，请明确重新选择，数量和单位保留供核对。</Alert>}
            {!data.work_task_id && <Alert severity="info">此记录未关联施工任务，不进入任务实绩统计。旧记录或仅状态记录可保留；量值记录请明确选择任务。</Alert>}
            {selectedTask && <Box>
              <Typography variant="body2">P6：{selectedTask.plans?.map(plan => `${plan.task_code} · ${plan.task_name}（${Math.round(plan.allocation_ratio * 10000) / 100}%）`).join('；') || '未关联计划作业'}</Typography>
              <Typography variant="body2" color="text.secondary">任务单位 {selectedTask.unit || '未配置'} · 目标 {selectedTask.target_quantity == null ? '未知' : `${selectedTask.target_quantity} ${selectedTask.unit || ''}`}</Typography>
              <Typography variant="body2" color="text.secondary">计价：{selectedTask.unit_price == null || !selectedTask.currency || !selectedTask.price_basis ? '缺完整价格依据' : `${selectedTask.unit_price} ${selectedTask.currency}/${selectedTask.unit || '未配置单位'} · ${selectedTask.price_basis}`}</Typography>
            </Box>}
            {log.ai_observation_refs?.length ? <Typography variant="caption" color="text.secondary">已固定 {log.ai_observation_refs.length} 份 AI 观察来源；提交时记录你核对后的事实，批准后才进入实绩。</Typography> : null}
          </Stack>
          <Box sx={{ pb: 2.5, mb: 2.5, borderBottom: '1px solid #E2E8F0' }}>
            <Typography component="h3" sx={{ fontSize: 13, fontWeight: 700, mb: 1.5 }}>完成数量与投入</Typography>
            <Grid container spacing={2}>
              {STRUCTURED.map(f => <Grid item xs={6} md={4} key={f.key}>
                {canEdit ? <TextField disabled={editBusy || !!draftNotice} fullWidth type="number" label={f.label} value={data[f.key] ?? ''}
                  onChange={e => { setData(d => ({ ...d, [f.key]: e.target.value })); setDirty(true) }}
                  InputProps={{ endAdornment: f.unit ? <Typography variant="caption">{f.unit}</Typography> : undefined }} />
                  : <Box><Typography variant="caption" color="text.secondary">{f.label}</Typography><Typography sx={{ fontSize: 19, fontWeight: 600, fontVariantNumeric: 'tabular-nums', mt: 0.5 }}>{data[f.key] === '' || data[f.key] == null ? '未记录' : f.money ? formatYuan(Number(data[f.key])) : `${data[f.key]} ${f.key === 'quantity_done' ? data.quantity_unit || '' : f.unit || ''}`}</Typography></Box>}
              </Grid>)}
              {canEdit && <Grid item xs={6} md={4}><Autocomplete freeSolo options={dictionary.unit} value={data.quantity_unit || ''} inputValue={data.quantity_unit || ''} disabled={editBusy || !!draftNotice}
                onChange={(_, value) => { setData(d => ({ ...d, quantity_unit: value || '' })); setDirty(true) }}
                onInputChange={(_, value, reason) => { if (reason === 'input' || reason === 'clear') { setData(d => ({ ...d, quantity_unit: value })); setDirty(true) } }}
                renderInput={params => <TextField {...params} label="工程量单位" />} /></Grid>}
            </Grid>
          </Box>
          <Stack spacing={2.5}>{mainFields.map(renderField)}</Stack>
          <Accordion defaultExpanded={!canEdit} disableGutters elevation={0} sx={{ mt: 2.5, borderTop: '1px solid #E2E8F0', '&:before': { display: 'none' } }}>
            <AccordionSummary expandIcon={<ExpandMoreIcon />} sx={{ px: 0 }}><Typography sx={{ fontSize: 13, fontWeight: 600 }}>天气与资源使用</Typography></AccordionSummary>
            <AccordionDetails sx={{ px: 0 }}><Stack spacing={2}>{extraFields.map(renderField)}</Stack></AccordionDetails>
          </Accordion>
          {aiDraftedFieldCount > 0 && <Accordion disableGutters elevation={0} sx={{ borderTop: '1px solid #E2E8F0', '&:before': { display: 'none' } }}>
            <AccordionSummary expandIcon={<ExpandMoreIcon />} sx={{ px: 0 }}><Typography sx={{ fontSize: 13 }}>AI 原稿对照 · {aiStats.modified}/{aiStats.total} 项已修改</Typography></AccordionSummary>
            <AccordionDetails sx={{ px: 0 }}><Stack spacing={2}>{FIELDS.filter(f => fieldState[f.key]?.hasAi).map(f => <Box key={f.key}>
              <Typography variant="caption" color="text.secondary">{f.label} · AI 原稿</Typography><Typography sx={{ whiteSpace: 'pre-wrap', lineHeight: 1.8, mt: 0.5 }}>{fieldState[f.key].original}</Typography>
              {canEdit && fieldState[f.key].modified && <Button disabled={editBusy || !!draftNotice} startIcon={<RestoreIcon />} size="small" onClick={() => { setData(d => ({ ...d, [f.key]: fieldState[f.key].original })); setDirty(true) }}>恢复本栏目原稿</Button>}
            </Box>)}</Stack></AccordionDetails>
          </Accordion>}
        </Paper>

        <Stack spacing={2} sx={{ minWidth: 0, position: { lg: 'sticky' }, top: 80 }}>
          <Paper variant="outlined" sx={{ p: 2 }}>
            <Typography component="h2" sx={{ fontSize: 15, fontWeight: 700, mb: 1.5 }}>现场影像 <Typography component="span" color="text.secondary">{images.length} 张</Typography></Typography>
            {!images.length ? <Typography variant="body2" color="text.secondary" sx={{ py: 2 }}>尚未绑定影像。请补充能说明当日施工的照片。</Typography>
              : <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 1 }}>{images.map(img => <Box key={img.id} sx={{ position: 'relative', aspectRatio: '4/3', bgcolor: '#EEF2F6', borderRadius: 1, overflow: 'hidden' }}>
                {thumbs[img.id] ? <Box component="img" src={thumbs[img.id]} alt={img.original_filename || '现场影像'} onClick={() => setPreview(thumbs[img.id])} sx={{ width: '100%', height: '100%', objectFit: 'cover', cursor: 'zoom-in' }} /> : <Box sx={{ height: '100%', display: 'grid', placeItems: 'center' }}><Typography variant="caption" color="text.secondary">影像加载中</Typography></Box>}
                {canEdit && <Tooltip title="解除绑定"><IconButton aria-label="解除影像绑定" size="small" disabled={editBusy || !!draftNotice} onClick={() => handleUnbind(img.id)} sx={{ position: 'absolute', top: 3, right: 3, bgcolor: 'rgba(0,0,0,.45)', color: '#fff' }}><DeleteOutlineIcon fontSize="small" /></IconButton></Tooltip>}
              </Box>)}</Box>}
            {canEdit && <>
              <Stack spacing={1} sx={{ mt: 1.5 }}><Button variant="outlined" startIcon={<AddPhotoAlternateIcon />} disabled={editBusy || !!draftNotice} onClick={() => fileRef.current?.click()}>上传照片</Button><Button size="small" startIcon={<PhotoLibraryIcon />} disabled={editBusy || !!draftNotice} onClick={openPicker}>从影像库选</Button></Stack>
              <input ref={fileRef} type="file" accept="image/*" multiple hidden onChange={e => handleUpload(e.target.files)} />
              {images.length > 0 && <Button fullWidth size="small" startIcon={recognizing ? <CircularProgress size={14} /> : <AutoAwesomeIcon />} disabled={editBusy || !!draftNotice} onClick={handleRecognize} sx={{ mt: 1 }}>{recognizing ? '识别处理中…' : unrecognizedCount ? `识别 ${unrecognizedCount} 张待识别影像` : '重新识别影像'}</Button>}
              {images.some(image => image.recognition_status === 'recognized') && <Button fullWidth size="small" disabled={editBusy || !!draftNotice} onClick={handleFillRecognition}>用识别内容补充空白栏目</Button>}
            </>}
          </Paper>
          {canEdit && <Paper variant="outlined" sx={{ p: 2 }}><Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 1 }}><Typography component="h2" sx={{ fontSize: 15, fontWeight: 700 }}>提交检查</Typography><Button size="small" onClick={loadReadiness}>重新检查</Button></Stack>
            {readinessError ? <Alert severity="warning">{readinessError}</Alert> : !readiness ? <Typography variant="body2" color="text.secondary">正在检查已保存内容…</Typography> : readiness.ready ? <Stack direction="row" spacing={1} alignItems="center"><CheckCircleOutlineIcon color="success" fontSize="small" /><Typography variant="body2">已保存内容齐备，可以提交复核</Typography></Stack> : <Stack spacing={0.75}>{missing.map(item => <Typography variant="body2" key={item} color="warning.dark">· {item}</Typography>)}</Stack>}
            {readiness?.ledger_ready === false && <Alert severity="warning" sx={{ mt: 1 }}>任务统计尚有缺项：{readiness.ledger_missing?.join('；') || '请核对施工任务与计量配置'}。此提示独立于提交复核的内容检查，批准入账时由服务端核查。</Alert>}
            {dirty && <Typography variant="caption" display="block" color="text.secondary" sx={{ mt: 1 }}>表单有未保存修改，提交时会先保存，再由服务端检查。</Typography>}
          </Paper>}
          {status === 'submitted' && <Paper variant="outlined" sx={{ p: 2 }}><Typography component="h2" sx={{ fontSize: 15, fontWeight: 700, mb: 1 }}>审批记录</Typography><Stack spacing={1}><Typography variant="body2">审批人：{log.approved_by_name || '历史记录未提供'}</Typography><Typography variant="body2">审批时间：{log.approved_at?.slice(0, 16).replace('T', ' ') || '历史记录未提供'}</Typography><Typography variant="body2">产值发布：{log.output_value_published_at ? '已发布' : '未发布'}</Typography>{log.archive_signature && <Typography variant="body2">归档版本：rev{log.archive_signature.revision}</Typography>}</Stack><Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1.5 }}>内容已冻结。日报批准不代表业主计量认证。</Typography></Paper>}
        </Stack>
      </Box>
      {canEdit && <Paper variant="outlined" sx={{ position: 'sticky', bottom: 12, mt: 2, p: 1.5, display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', zIndex: 2 }}>
        <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>{dirty ? '有未保存的修改' : '内容已保存'}{log.status === 'returned' ? ' · 修改完成后重新提交' : ' · 提交后由复核人核对'}</Typography>
        <Button variant="outlined" startIcon={<SaveIcon />} disabled={editBusy || !!draftNotice} onClick={handleSave}>{saving ? '保存中…' : '保存草稿'}</Button>
        <Button variant="contained" startIcon={<SendIcon />} disabled={editBusy || !!draftNotice} onClick={handleSubmit}>{submitting ? '提交中…' : '提交复核'}</Button>
      </Paper>}

      {/* ============ 影像库选择对话框 ============ */}
      <Dialog open={pickerOpen} onClose={() => setPickerOpen(false)} maxWidth="md" fullWidth>
        <DialogTitle sx={{ fontSize: 16, fontWeight: 700 }}>
          从影像库选择
        </DialogTitle>
        <DialogContent>
          <Typography sx={{ fontSize: 12.5, color: '#5A6675', mb: 1.5 }}>
            施工日期 {log.date}。选择本分项照片，或尚未指定分项的照片；已绑定的照片不重复列出。
          </Typography>
          <TextField select fullWidth size="small" label="影像范围" value={libraryMode} disabled={editBusy} sx={{ mb: 1.5 }} onChange={e => {
            libraryRequest.current += 1; setLibraryMode(e.target.value as typeof libraryMode); setLibraryPage(1); setLibrarySel([]); setLibraryImages([])
          }}><MenuItem value="workpoint">本施工分项</MenuItem><MenuItem value="unassigned">未指定分项</MenuItem></TextField>
          {libraryError ? <Alert severity="error" action={<Button onClick={() => setLibraryReload(value => value + 1)}>重试</Button>}>{libraryError}</Alert>
          : libraryLoading ? <Box sx={{ py: 4, textAlign: 'center' }}><CircularProgress size={24} /><Typography variant="body2">正在查询影像…</Typography></Box>
          : libraryImages.length === 0 ? (
            <Typography sx={{ fontSize: 13, color: '#9AA5B1', py: 4, textAlign: 'center' }}>
              {libraryMode === 'workpoint' ? '本页没有可绑定的当日本分项影像，可切换到“未指定分项”查询。' : '本页没有可绑定的当日未指定分项影像。'}
            </Typography>
          ) : (
            <Box sx={{ display: 'grid', gap: 1, gridTemplateColumns: 'repeat(auto-fill, minmax(120px, 1fr))' }}>
              {libraryImages.map((img) => {
                const sel = librarySel.includes(img.id)
                return (
                  <Box
                    key={img.id}
                    component="button" type="button" aria-label={`选择影像 ${img.original_filename || img.id}`} aria-pressed={sel} disabled={editBusy}
                    onClick={() => setLibrarySel((s) => sel ? s.filter((x) => x !== img.id) : [...s, img.id])}
                    sx={{
                      position: 'relative', pt: '75%', borderRadius: 1.5, overflow: 'hidden',
                      cursor: 'pointer', border: '2px solid', borderColor: sel ? '#1565A0' : '#E2E8F0',
                      bgcolor: '#EEF2F6',
                    }}
                  >
                    {/* 缩略图必须走 AuthImage（Blob + 鉴权头）：裸 URL 会被 401 拦成破图 */}
                    <AuthImage
                      imageId={img.id}
                      kind="thumbnail"
                      alt={img.original_filename || '现场影像'}
                      style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover' }}
                    />
                    {sel && (
                      <Box sx={{ position: 'absolute', inset: 0, bgcolor: 'rgba(21,101,160,0.35)', display: 'grid', placeItems: 'center' }}>
                        <CheckCircleOutlineIcon sx={{ color: '#fff' }} />
                      </Box>
                    )}
                  </Box>
                )
              })}
            </Box>
          )}
          {!libraryLoading && !libraryError && libraryTotal > 24 && <Pagination sx={{ mt: 2 }} count={Math.ceil(libraryTotal / 24)} page={libraryPage} disabled={editBusy} onChange={(_, value) => { libraryRequest.current += 1; setLibraryPage(value); setLibrarySel([]); setLibraryImages([]) }} />}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setPickerOpen(false)}>取消</Button>
          <Button variant="contained" disabled={librarySel.length === 0 || libraryLoading || !!libraryError || editBusy || !!draftNotice} onClick={confirmPick}>
            绑定 {librarySel.length > 0 ? `${librarySel.length} 张` : ''}
          </Button>
        </DialogActions>
      </Dialog>

      {/* ============ 历史版本 ============ */}
      <Dialog open={versions.open} onClose={() => setVersions({ open: false, items: [] })} maxWidth="sm" fullWidth>
        <DialogTitle sx={{ fontSize: 16, fontWeight: 700 }}>历史版本</DialogTitle>
        <DialogContent dividers>
          {versions.items.length === 0 ? (
            <Typography sx={{ fontSize: 13, color: '#9AA5B1' }}>暂无历史版本</Typography>
          ) : (
            <Stack spacing={1}>
              {versions.items.map((v, i) => {
                const item = v as { version?: number; created_at?: string; change_note?: string }
                return (
                  <Box key={i} sx={{ p: 1.25, borderRadius: 1.5, bgcolor: '#F8FAFC', border: '1px solid #EDF1F5' }}>
                    <Typography sx={{ fontSize: 12.5, fontWeight: 600, color: '#1F2933' }}>
                      v{item.version ?? i + 1}
                      <Typography component="span" sx={{ fontSize: 11.5, color: '#7B8794', ml: 1 }}>
                        {item.created_at ? String(item.created_at).slice(0, 16).replace('T', ' ') : ''}
                      </Typography>
                    </Typography>
                    {item.change_note && (
                      <Typography sx={{ fontSize: 11.5, color: '#5A6675', mt: 0.25 }}>
                        {item.change_note}
                      </Typography>
                    )}
                  </Box>
                )
              })}
            </Stack>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setVersions({ open: false, items: [] })}>关闭</Button>
        </DialogActions>
      </Dialog>

      {/* ============ 影像大图 ============ */}
      <Dialog open={!!preview} onClose={() => setPreview('')} maxWidth="lg">
        {preview && (
          <Box component="img" src={preview} alt="现场影像" sx={{ display: 'block', maxWidth: '88vw', maxHeight: '86vh' }} />
        )}
      </Dialog>

    </Box>
  )
}

export default DailyLogWorkbench
