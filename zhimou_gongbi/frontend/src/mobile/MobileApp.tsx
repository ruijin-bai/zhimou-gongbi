import { useCallback, useEffect, useMemo, useRef, useState, type SetStateAction } from 'react'
import {
  ApiError,
  getProjects,
  getRecentImages,
  getReportCandidates,
  getWorkpointTree,
  login,
  uploadQueued,
  type ReportCandidate,
} from './api'
import { offlineQueue } from './offlineQueue'
import {
  partitionQueue, planQueueItem, resolveUploadOutcome, storageFailureMessage,
} from './queuePolicy'
import { NODE_TYPE_LABELS } from '../types'
import MobileDailyLog, { type MobileDiaryEntry } from './MobileDailyLog'
import CaptureComposer from './CaptureComposer'
import { legacyDraft } from './legacyCapture'
import type {
  LocationData,
  Project,
  QueuedUpload,
  SiteImage,
  UserBrief,
  WorkpointLeaf,
  WorkpointNode,
} from './types'

type Tab = 'capture' | 'queue' | 'recent' | 'daily'

interface SelectedFile {
  id: string
  file: File
  previewUrl: string
}

interface CaptureDraft {
  files: SelectedFile[]
  captureTime: string
  remark: string
  location: LocationData | null
  workpointId: string
  selectedPath: string[]
}

interface InstallPromptEvent extends Event {
  prompt: () => Promise<void>
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>
}

const TOKEN_KEY = 'zhimou:mobile:token'
const USER_KEY = 'zhimou:mobile:user'
const PROJECT_KEY = 'zhimou:mobile:project'
const PROJECT_CACHE_KEY = 'zhimou:mobile:projects-cache'

function readJson<T>(key: string, fallback: T): T {
  try {
    return JSON.parse(localStorage.getItem(key) || '') as T
  } catch {
    return fallback
  }
}

function localDateTimeValue(date = new Date()) {
  const shifted = new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
  return shifted.toISOString().slice(0, 16)
}

function isoFromLocal(value: string) {
  return value ? new Date(value).toISOString() : ''
}

function flattenLeaves(nodes: WorkpointNode[], parents: string[] = []): WorkpointLeaf[] {
  return nodes.flatMap((node) => {
    const path = [...parents, node.name]
    const children = node.children || []
    if (children.length) return flattenLeaves(children, path)
    if (node.status !== 'active') return []
    return [{ id: node.id, name: node.name, code: node.code, path: path.join(' / ') }]
  })
}

function getLevelLabel(options: WorkpointNode[], index: number) {
  const prefix = ['①', '②', '③', '④', '⑤', '⑥'][index] || `第${index + 1}级`
  const isLeafLevel = options.length > 0 && options.every((item) => !(item.children || []).length)
  if (isLeafLevel) return `${prefix} 填报分项`
  const nodeTypes = [...new Set(options.map((item) => item.node_type))]
  if (nodeTypes.length === 1 && nodeTypes[0] === 'unit' && options.every((item) => /bridge/i.test(item.name))) {
    return `${prefix} 桥梁工程`
  }
  return nodeTypes.length === 1 ? `${prefix} ${NODE_TYPE_LABELS[nodeTypes[0]]}` : `${prefix} 清单层级`
}

function getItemCode(item: WorkpointNode) {
  const parts = item.code?.split('-ITEM-')
  return (parts && parts[parts.length - 1]) || item.code || '未编码'
}

function makeId() {
  return typeof crypto.randomUUID === 'function'
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}`
}

function formatTime(value?: string | null) {
  if (!value) return '时间未记录'
  return new Intl.DateTimeFormat('zh-CN', {
    month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false,
  }).format(new Date(value))
}

function recognitionLabel(status: string) {
  if (status === 'recognized') return '已识别'
  if (status === 'failed') return '识别失败'
  return '待识别'
}

function LoginScreen({ onLogin }: { onLogin: (token: string, user: UserBrief) => void }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!username.trim() || !password) return
    setSubmitting(true)
    setError('')
    try {
      const result = await login(username.trim(), password)
      onLogin(result.access_token, result.user)
    } catch (err) {
      setError(err instanceof Error ? err.message : '登录失败')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="login-page">
      <section className="login-panel">
        <div className="brand-mark">智眸·工笔</div>
        <h1>现场采集端</h1>
        <p>使用平台账号登录。采集数据与网页端影像库实时共用。</p>
        <form onSubmit={submit}>
          <label>
            账号
            <input value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="username" inputMode="text" />
          </label>
          <label>
            密码
            <input value={password} onChange={(event) => setPassword(event.target.value)} type="password" autoComplete="current-password" />
          </label>
          {error && <div className="message error">{error}</div>}
          <button className="primary-button" type="submit" disabled={submitting || !username.trim() || !password}>
            {submitting ? '正在登录…' : '登录并进入采集'}
          </button>
        </form>
        <div className="login-note">服务器：当前网页同源 /api/v1</div>
      </section>
    </main>
  )
}

function MobileApp() {
  const [token, setToken] = useState(() => localStorage.getItem(TOKEN_KEY) || '')
  const [user, setUser] = useState<UserBrief | null>(() => readJson<UserBrief | null>(USER_KEY, null))
  const canCapture = !!user && ['technician', 'project_manager', 'manager', 'admin'].includes(user.role)
  const [projects, setProjects] = useState<Project[]>(() => readJson<Project[]>(PROJECT_CACHE_KEY, []))
  const [projectId, setProjectId] = useState(() => localStorage.getItem(PROJECT_KEY) || '')
  const [workpoints, setWorkpoints] = useState<WorkpointNode[]>([])
  const [pickerOpen, setPickerOpen] = useState(false)
  // 表单从首次选图起按采集账号和项目隔离；切换不改归属、不丢原照片。
  const draftScope = JSON.stringify([user?.id || '', projectId])
  const [captureDrafts, setCaptureDrafts] = useState<Record<string, CaptureDraft>>({})
  const emptyDraft = useMemo<CaptureDraft>(() => ({
    files: [], captureTime: localDateTimeValue(), remark: '', location: null,
    workpointId: '', selectedPath: [],
  }), [draftScope])
  const { files, captureTime, remark, location, workpointId, selectedPath } = captureDrafts[draftScope] || emptyDraft
  const setDraftField = <K extends keyof CaptureDraft,>(key: K, action: SetStateAction<CaptureDraft[K]>) => {
    setCaptureDrafts(current => {
      const draft = current[draftScope] || emptyDraft
      const value = typeof action === 'function'
        ? (action as (previous: CaptureDraft[K]) => CaptureDraft[K])(draft[key]) : action
      return { ...current, [draftScope]: { ...draft, [key]: value } }
    })
  }
  const setFiles = (action: SetStateAction<SelectedFile[]>) => setDraftField('files', action)
  const setCaptureTime = (action: SetStateAction<string>) => setDraftField('captureTime', action)
  const setRemark = (action: SetStateAction<string>) => setDraftField('remark', action)
  const setLocation = (action: SetStateAction<LocationData | null>) => setDraftField('location', action)
  const setWorkpointId = (action: SetStateAction<string>) => setDraftField('workpointId', action)
  const setSelectedPath = (action: SetStateAction<string[]>) => setDraftField('selectedPath', action)
  const [locating, setLocating] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [queue, setQueue] = useState<QueuedUpload[]>([])
  const [syncing, setSyncing] = useState(false)
  const [recent, setRecent] = useState<SiteImage[]>([])
  const [handoffs, setHandoffs] = useState<{ id: string; ownerId: string; projectId: string; workpointId: string; workpointPath: string; ids: string[]; date: string }[]>([])
  const [tab, setTab] = useState<Tab>('daily')
  const [legacyDiary, setLegacyDiary] = useState<'auto' | 'legacy' | 'quick'>('auto')
  const [diaryEntry, setDiaryEntry] = useState<(MobileDiaryEntry & { ownerId: string; projectId: string; key: string }) | null>(null)
  const [online, setOnline] = useState(navigator.onLine)
  const [message, setMessage] = useState<{ type: 'success' | 'error' | 'info'; text: string } | null>(null)
  const [loadingWorkspace, setLoadingWorkspace] = useState(false)
  const [installPrompt, setInstallPrompt] = useState<InstallPromptEvent | null>(null)
  const cameraInput = useRef<HTMLInputElement>(null)
  const galleryInput = useRef<HTMLInputElement>(null)
  const latestDrafts = useRef(captureDrafts)
  const captureBusy = useRef(false)
  const sessionScope = JSON.stringify([token, user?.id || '', projectId])
  const currentSessionScope = useRef(sessionScope)
  currentSessionScope.current = sessionScope
  const recentRequest = useRef(0)

  useEffect(() => { if (user && !canCapture && tab === 'capture') setTab('recent') }, [user, canCapture, tab])
  const hasUnsavedFiles = Object.values(captureDrafts).some(draft => draft.files.length > 0)
  useEffect(() => {
    if (!hasUnsavedFiles && !uploading && !syncing) return
    const guard = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = '' }
    window.addEventListener('beforeunload', guard)
    return () => window.removeEventListener('beforeunload', guard)
  }, [hasUnsavedFiles, uploading, syncing])

  const currentProject = projects.find((item) => item.id === projectId) || null
  const existingLegacyLog = user ? legacyDraft(user.id, projectId, key => localStorage.getItem(key))?.item.logId : null
  const matchingDiary = diaryEntry && diaryEntry.ownerId === user?.id && diaryEntry.projectId === projectId ? diaryEntry : null
  const showLegacyDiary = legacyDiary === 'legacy' || (legacyDiary === 'auto' && !!existingLegacyLog)
  const leaves = useMemo(() => flattenLeaves(workpoints), [workpoints])
  const selectedWorkpoint = leaves.find((item) => item.id === workpointId) || null
  const selectionLevels = useMemo(() => {
    const roots = workpoints.filter((item) => (item.children || []).length > 0)
    const levels: WorkpointNode[][] = [roots]
    selectedPath.forEach((id, index) => {
      const current = levels[index]?.find((item) => item.id === id)
      const children = current?.children || []
      if (children.length) levels.push(children)
    })
    return levels
  }, [selectedPath, workpoints])

  const showMessage = (type: 'success' | 'error' | 'info', text: string) => {
    setMessage({ type, text })
    window.setTimeout(() => setMessage((current) => current?.text === text ? null : current), 4500)
  }

  const logout = useCallback(() => {
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(USER_KEY)
    setToken('')
    setUser(null)
    setHandoffs([])
    setDiaryEntry(null)
  }, [])

  const refreshQueue = useCallback(async () => {
    try {
      const items = await offlineQueue.list()
      setQueue(items.sort((a, b) => a.createdAt.localeCompare(b.createdAt)))
    } catch (err) {
      showMessage('error', err instanceof Error ? err.message : '读取待传队列失败')
    }
  }, [])

  const refreshRecent = useCallback(async () => {
    if (!token || !projectId || !user || !online) return
    const scope = JSON.stringify([token, user.id, projectId])
    const request = ++recentRequest.current
    try {
      const items = await getRecentImages(token, projectId, user.id)
      if (scope === currentSessionScope.current && request === recentRequest.current) {
        setRecent(items)
        try { localStorage.setItem(`zhimou:mobile:uploaded:${user.id}:${projectId}`, JSON.stringify(items)) } catch { /* 联网列表仍可用；不影响影像入库事实。 */ }
      }
    } catch (err) {
      if (scope !== currentSessionScope.current || request !== recentRequest.current) return
      if (err instanceof ApiError && err.status === 401) logout()
    }
  }, [logout, online, projectId, token, user])

  useEffect(() => {
    const setOn = () => setOnline(true)
    const setOff = () => setOnline(false)
    const captureInstall = (event: Event) => {
      event.preventDefault()
      setInstallPrompt(event as InstallPromptEvent)
    }
    window.addEventListener('online', setOn)
    window.addEventListener('offline', setOff)
    window.addEventListener('beforeinstallprompt', captureInstall)
    refreshQueue()
    return () => {
      window.removeEventListener('online', setOn)
      window.removeEventListener('offline', setOff)
      window.removeEventListener('beforeinstallprompt', captureInstall)
    }
  }, [refreshQueue])

  useEffect(() => {
    latestDrafts.current = captureDrafts
  }, [captureDrafts])

  useEffect(() => () => {
    const urls = new Set(Object.values(latestDrafts.current).flatMap(draft => draft.files.map(item => item.previewUrl)))
    urls.forEach(url => URL.revokeObjectURL(url))
  }, [])

  useEffect(() => {
    if (!token) return
    let cancelled = false
    setLoadingWorkspace(true)
    getProjects(token)
      .then((items) => {
        if (cancelled) return
        setProjects(items)
        localStorage.setItem(PROJECT_CACHE_KEY, JSON.stringify(items))
        const chosen = items.some((item) => item.id === projectId) ? projectId : items[0]?.id || ''
        setProjectId(chosen)
      })
      .catch((err) => {
        if (cancelled) return
        if (err instanceof ApiError && err.status === 401) logout()
        else if (!projects.length) showMessage('error', err instanceof Error ? err.message : '项目加载失败')
      })
      .finally(() => { if (!cancelled) setLoadingWorkspace(false) })
    return () => { cancelled = true }
  }, [token]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!token || !projectId) return
    let cancelled = false
    localStorage.setItem(PROJECT_KEY, projectId)
    const cacheKey = `zhimou:mobile:workpoints:${projectId}`
    const cached = readJson<WorkpointNode[]>(cacheKey, [])
    setWorkpoints(cached)
    getWorkpointTree(token, projectId)
      .then((items) => {
        if (cancelled) return
        setWorkpoints(items)
        localStorage.setItem(cacheKey, JSON.stringify(items))
      })
      .catch((err) => {
        if (cancelled) return
        if (err instanceof ApiError && err.status === 401) logout()
        else if (!cached.length) showMessage('error', err instanceof Error ? err.message : '分项加载失败')
      })
    return () => { cancelled = true }
  }, [logout, projectId, token])

  // 阶段 1C：今日候选分项 —— 上传时「确认」而不是「检索」；候选只是省事入口，失败静默降级
  const [candidates, setCandidates] = useState<ReportCandidate[]>([])
  useEffect(() => {
    if (!token || !projectId) { setCandidates([]); return }
    const now = new Date()
    const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
    let cancelled = false
    getReportCandidates(token, projectId, today)
      .then((items) => { if (!cancelled) setCandidates(items) })
      .catch(() => { if (!cancelled) setCandidates([]) })
    return () => { cancelled = true }
  }, [token, projectId])

  /** 候选一键定位：沿分项树还原层级路径，逐级选择器同步展开 */
  const pickCandidate = (id: string) => {
    const chain: string[] = []
    const walk = (nodes: WorkpointNode[], parents: string[]): boolean => {
      for (const node of nodes) {
        if (node.id === id) { chain.push(...parents, node.id); return true }
        if ((node.children || []).length && walk(node.children, [...parents, node.id])) return true
      }
      return false
    }
    walk(workpoints, [])
    setWorkpointId(id)
    setSelectedPath(chain)
    setPickerOpen(false)
  }

  useEffect(() => {
    setRecent(user ? readJson<SiteImage[]>(`zhimou:mobile:uploaded:${user.id}:${projectId}`, []) : [])
    refreshRecent()
  }, [refreshRecent, user?.id, projectId])

  const openDiary = (entry: MobileDiaryEntry) => {
    if (!user || uploading || syncing) return
    setDiaryEntry({ ...entry, ownerId: user.id, projectId, key: makeId() }); setLegacyDiary('quick'); setTab('daily')
  }

  const handleLogin = (nextToken: string, nextUser: UserBrief) => {
    localStorage.setItem(TOKEN_KEY, nextToken)
    localStorage.setItem(USER_KEY, JSON.stringify(nextUser))
    setToken(nextToken)
    setUser(nextUser)
  }

  const selectAtLevel = (levelIndex: number, nodeId: string) => {
    if (captureBusy.current || uploading || syncing) return
    const options = selectionLevels[levelIndex] || []
    const selected = options.find((item) => item.id === nodeId) || null
    const nextPath = selected
      ? [...selectedPath.slice(0, levelIndex), selected.id]
      : selectedPath.slice(0, levelIndex)
    setSelectedPath(nextPath)
    setWorkpointId(selected && !(selected.children || []).length ? selected.id : '')
  }

  const addFiles = (incoming: FileList | null) => {
    if (!incoming || captureBusy.current || uploading || syncing || loadingWorkspace) return
    const accepted: SelectedFile[] = []
    let rejection = ''
    Array.from(incoming).forEach((file) => {
      if (!file.type.startsWith('image/') && !file.type.startsWith('video/')) {
        rejection = '仅支持照片和短视频'
        return
      }
      if (file.size > 50 * 1024 * 1024) {
        rejection = `${file.name} 超过 50MB`
        return
      }
      accepted.push({ id: makeId(), file, previewUrl: URL.createObjectURL(file) })
    })
    setFiles((current) => {
      const combined = [...current, ...accepted]
      combined.slice(30).forEach(item => URL.revokeObjectURL(item.previewUrl))
      return combined.slice(0, 30)
    })
    if (rejection) showMessage('error', rejection)
  }

  const removeFile = (id: string) => {
    if (captureBusy.current || uploading || syncing) return
    setFiles((current) => {
      const target = current.find((item) => item.id === id)
      if (target) URL.revokeObjectURL(target.previewUrl)
      return current.filter((item) => item.id !== id)
    })
  }

  const clearForm = () => {
    files.forEach((item) => URL.revokeObjectURL(item.previewUrl))
    setFiles([])
    setRemark('')
    setLocation(null)
    setCaptureTime(localDateTimeValue())
  }

  const locate = () => {
    if (!navigator.geolocation) {
      showMessage('error', '当前设备不支持定位')
      return
    }
    setLocating(true)
    navigator.geolocation.getCurrentPosition(
      (position) => {
        setLocation({
          latitude: position.coords.latitude,
          longitude: position.coords.longitude,
          accuracy: Number.isFinite(position.coords.accuracy) ? position.coords.accuracy : null,
        })
        setLocating(false)
        showMessage('success', '现场位置已记录')
      },
      (error) => {
        setLocating(false)
        showMessage('error', error.code === 1 ? '定位权限未开启' : '暂时无法获取位置')
      },
      { enableHighAccuracy: true, timeout: 12_000, maximumAge: 60_000 },
    )
  }

  const makeQueueItem = (): QueuedUpload => {
    // clientRecordId 在这里生成一次：本次采集任务的身份，重试时必须复用同一个值，
    // 否则"结果未知后重传"会变成两条不同的上传任务 → 库里出现重复影像。
    const clientRecordId = makeId()
    return {
      id: clientRecordId,
      createdAt: new Date().toISOString(),
      // 归属：采集账号与项目随记录固化，续传时据此判断能不能用当前账号上传
      ownerId: user?.id || '',
      ownerName: user?.full_name || user?.username || '',
      projectId,
      projectName: currentProject?.name || '未命名项目',
      workpointId,
      workpointPath: selectedWorkpoint?.path || '',
      clientRecordId,
      captureTime: isoFromLocal(captureTime),
      reportDate: captureTime.slice(0, 10),
      remark,
      location,
      files: files.map(({ file }) => ({
        blob: file,
        name: file.name,
        type: file.type,
        size: file.size,
        lastModified: file.lastModified,
      })),
      status: 'pending',
    }
  }

  const saveOffline = async (item: QueuedUpload, reason: string) => {
    try {
      await offlineQueue.put(item)
    } catch (err) {
      // 本机写失败必须如实告知：静默失败会让技术员以为照片已经安全了
      showMessage('error', storageFailureMessage(err))
      return
    }
    await refreshQueue()
    clearForm()
    setTab('queue')
    showMessage('info', reason)
  }

  const rememberUploaded = (item: QueuedUpload, uploaded: SiteImage[]) => {
    // 施工日期来自现场表单；不截取 UTC 时间戳，以免午夜采集归到前一天。
    const batch = { id: item.id, ownerId: item.ownerId, projectId: item.projectId, workpointId: item.workpointId, workpointPath: item.workpointPath, ids: uploaded.map(image => image.id), date: item.reportDate || '' }
    setHandoffs(current => [...current.filter(existing => existing.id !== batch.id), batch])
  }

  const submitCapture = async () => {
    if (!canCapture) return
    if (!user || !projectId || !workpointId || !files.length || uploading || syncing || captureBusy.current || loadingWorkspace) return
    const item = makeQueueItem()
    captureBusy.current = true
    setUploading(true)
    try {
      if (!online) {
        await saveOffline(item, '当前离线，影像已保存到本机待传队列')
        return
      }
      // 发请求前保存稳定记录，部分成功、未知回包或刷新后仍能按同键续传。
      try {
        await offlineQueue.put(item)
      } catch (err) {
        showMessage('error', storageFailureMessage(err))
        return
      }
      clearForm()
      await refreshQueue()
      const plan = planQueueItem(item, { userId: user.id, projectId })
      const uploaded = await uploadQueued(token, item, plan.idempotencyKeys)
      const outcome = resolveUploadOutcome(item.files.length, uploaded.length)
      if (!outcome.remove) throw new ApiError(outcome.warning || '服务端未确认全部文件', 0)
      await offlineQueue.removeOwned(item.id, { ownerId: item.ownerId, projectId: item.projectId })
      rememberUploaded(item, uploaded)
      await refreshQueue()
      showMessage('success', `${item.files.length} 个现场文件已进入影像库`)
      refreshRecent()
    } catch (err) {
      setTab('queue')
      if (err instanceof ApiError && [0, 408, 502, 503, 504].includes(err.status)) {
        showMessage('info', '服务器结果未完全确认，影像已保留在本机待传队列，可按原记录续传')
      } else if (err instanceof ApiError && err.status === 401) {
        logout()
      } else {
        await offlineQueue.put({ ...item, status: 'failed', error: err instanceof Error ? err.message : '上传失败' })
        await refreshQueue()
        showMessage('error', err instanceof Error ? err.message : '上传失败')
      }
    } finally {
      captureBusy.current = false
      setUploading(false)
    }
  }

  const syncQueue = useCallback(async () => {
    if (!canCapture) return
    if (!token || !online || syncing || uploading || !user) return
    setSyncing(true)
    let successCount = 0
    try {
      const items = await offlineQueue.list()
      // 只续传"当前账号 + 当前项目"的采集；其余按原因展示，绝不替别人上传
      const { syncable, blocked } = partitionQueue(items, { userId: user.id, projectId })
      for (const { item, plan } of syncable.sort((a, b) => a.item.createdAt.localeCompare(b.item.createdAt))) {
        try {
          const uploaded = await uploadQueued(token, item, plan.idempotencyKeys)
          // 只有服务端确实确认了同样数量的文件才算同步成功
          const outcome = resolveUploadOutcome(item.files.length, uploaded.length)
          if (outcome.remove) {
            await offlineQueue.removeOwned(item.id, { ownerId: item.ownerId, projectId: item.projectId })
            rememberUploaded(item, uploaded)
            successCount += 1
          } else {
            await offlineQueue.put({ ...item, status: 'failed', error: outcome.warning || '服务端未确认全部文件' })
            showMessage('error', outcome.warning || '服务端未确认全部文件，本条已保留待续传')
          }
        } catch (err) {
          if (err instanceof ApiError && err.status === 401) {
            logout()
            break
          }
          const networkFailure = err instanceof ApiError && [0, 408, 502, 503, 504].includes(err.status)
          if (!networkFailure) {
            await offlineQueue.put({ ...item, status: 'failed', error: err instanceof Error ? err.message : '上传失败' })
          }
          if (networkFailure) break
        }
      }
      if (blocked.length) {
        const reasons = blocked.map((entry) => entry.plan.reason)
        showMessage(
          'info',
          `有 ${blocked.length} 条待传数据需要你确认归属或切换项目后才能续传（${reasons[0] === 'legacy-unassigned' ? '含历史未归属记录' : reasons[0] === 'other-account' ? '属于其它账号' : reasons[0] === 'project-mismatch' ? '属于其它项目' : '本机文件已丢失'}）`,
        )
      }
      await refreshQueue()
    } catch (err) {
      showMessage('error', err instanceof Error ? err.message : '续传队列处理失败')
    } finally {
      setSyncing(false)
    }
    if (successCount) {
      showMessage('success', `已续传 ${successCount} 批现场影像`)
      refreshRecent()
    }
  }, [logout, online, projectId, refreshQueue, refreshRecent, syncing, token, uploading, user])

  /** 历史未归属记录的显式处理：只有用户明确认领才写入归属，系统不猜 */
  const claimQueueItem = async (id: string) => {
    if (!user || !canCapture) return
    try {
      await offlineQueue.assignOwner(id, { id: user.id, name: user.full_name || user.username }, projectId)
      await refreshQueue()
      showMessage('success', '已把这条待传数据归到当前账号，可继续续传')
    } catch (err) {
      showMessage('error', err instanceof Error ? err.message : '归属设置失败')
    }
  }

  useEffect(() => {
    if (canCapture && online && queue.length && token) syncQueue()
  }, [canCapture, online, queue.length, token]) // eslint-disable-line react-hooks/exhaustive-deps

  const deleteQueueItem = async (id: string) => {
    if (!user || !canCapture || syncing || uploading) return
    try {
      await offlineQueue.removeOwned(id, { ownerId: user.id, projectId })
      showMessage('info', '已移除该批本机待传数据')
    } catch (err) {
      showMessage('error', err instanceof Error ? err.message : '移除失败')
    }
    await refreshQueue()
  }

  const install = async () => {
    if (!installPrompt) return
    await installPrompt.prompt()
    await installPrompt.userChoice
    setInstallPrompt(null)
  }

  if (!token || !user) return <LoginScreen onLogin={handleLogin} />

  return (
    <div className="mobile-app">
      <header className="app-header">
        <div>
          <div className="app-name">智眸·工笔</div>
          <div className="app-mode">现场采集端</div>
        </div>
        <div className={`network-state ${online ? 'online' : 'offline'}`}>{online ? '在线' : '离线'}</div>
      </header>

      <div className="context-bar">
        <label>
          当前项目
          <select aria-label="当前项目" value={projectId} onChange={(event) => setProjectId(event.target.value)} disabled={loadingWorkspace || uploading || syncing}>
            {!projects.length && <option value="">暂无可用项目</option>}
            {projects.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}
          </select>
        </label>
        <button className="text-button" onClick={logout} disabled={uploading || syncing}>{user.full_name || user.username} · 退出</button>
      </div>

      {installPrompt && (
        <button className="install-bar" onClick={install}>安装到手机桌面，获得更稳定的采集体验</button>
      )}

      {message && <div className={`toast ${message.type}`}>{message.text}</div>}

      <main className="app-content">
        {handoffs.some(batch => batch.ownerId === user.id && batch.projectId === projectId) && <section className="handoff-section" aria-label="已上传待填日报">
          <div className="page-title"><div><h2>已上传，待填写日报</h2><p>上传保存了影像；在手机填写并提交日报后，才会进入复核。</p></div></div>
          {handoffs.filter(batch => batch.ownerId === user.id && batch.projectId === projectId).map(batch => <article className="handoff-row" key={batch.id}>
            <div className="handoff-title"><b>{batch.workpointPath || '本批现场影像'}</b><span>{batch.ids.length} 个文件</span></div>
            <div className="handoff-action"><label>本次日报日期<input type="date" disabled={uploading || syncing} value={batch.date} onChange={event => setHandoffs(current => current.map(item => item.id === batch.id ? { ...item, date: event.target.value } : item))} /></label>
            {batch.date ? <button className="secondary-button" disabled={uploading || syncing} onClick={() => openDiary({ workpointId: batch.workpointId, date: batch.date, imageIds: batch.ids })}>手机填写本批日报</button> : <p>请补选施工日期</p>}</div>
          </article>)}
        </section>}

        {canCapture && tab === 'capture' && (
          <div className="capture-page">
            <section className="form-section">
              <div className="section-heading"><span>1</span><div><h2>确定施工部位</h2><p>选择本批影像所属的填报分项</p></div></div>
              {candidates.filter((item) => !item.filled_today).length > 0 && (
                <div className="candidate-chips" aria-label="今日待填分项候选">
                  <span className="candidate-chips-label">今日待填（点选即定位）</span>
                  <div className="candidate-chips-row">
                    {candidates.filter((item) => !item.filled_today).slice(0, 8).map((item) => (
                      <button
                        key={item.workpoint_id}
                        type="button"
                        className={`candidate-chip ${workpointId === item.workpoint_id ? 'selected' : ''}`}
                        onClick={() => pickCandidate(item.workpoint_id)}
                        disabled={uploading || syncing || loadingWorkspace}
                      >
                        {item.name || item.code || '未命名分项'}
                        <small>{item.source_label}</small>
                      </button>
                    ))}
                  </div>
                </div>
              )}
              <button className={`field-button ${selectedWorkpoint ? 'selected' : ''}`} onClick={() => setPickerOpen(true)} disabled={!projectId || uploading || syncing || loadingWorkspace}>
                <span>{selectedWorkpoint ? selectedWorkpoint.path : '选择分项'}</span>
                <b>{selectedWorkpoint ? '已定位' : leaves.length ? '逐级选择' : '未加载'}</b>
              </button>
              <label>
                采集时间
                <input type="datetime-local" value={captureTime} disabled={uploading || syncing} onChange={(event) => { if (!captureBusy.current) setCaptureTime(event.target.value) }} />
              </label>
            </section>

            <section className="form-section">
              <div className="section-heading"><span>2</span><div><h2>拍摄现场证据</h2><p>拍清施工部位、关键工序与完成情况</p></div></div>
              <div className="capture-actions">
                <button className="primary-button" onClick={() => cameraInput.current?.click()} disabled={uploading || syncing || loadingWorkspace}>打开相机</button>
                <button className="secondary-button" onClick={() => galleryInput.current?.click()} disabled={uploading || syncing || loadingWorkspace}>从相册选择</button>
              </div>
              <input ref={cameraInput} className="hidden-input" type="file" accept="image/*" capture="environment" disabled={uploading || syncing || loadingWorkspace} onChange={(event) => { addFiles(event.target.files); event.target.value = '' }} />
              <input ref={galleryInput} className="hidden-input" type="file" accept="image/*,video/mp4,video/quicktime" multiple disabled={uploading || syncing || loadingWorkspace} onChange={(event) => { addFiles(event.target.files); event.target.value = '' }} />
              {!files.length ? (
                <div className="empty-file-box">尚未选择现场文件</div>
              ) : (
                <div className="preview-grid">
                  {files.map((entry, index) => (
                    <div className="preview-item" key={entry.id}>
                      {entry.file.type.startsWith('image/')
                        ? <img src={entry.previewUrl} alt={`待上传 ${index + 1}`} />
                        : <video src={entry.previewUrl} muted />}
                      <div className="preview-meta"><span>{index + 1}</span><button onClick={() => removeFile(entry.id)} disabled={uploading || syncing}>移除</button></div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <details className="form-section capture-supplement">
              <summary>补充现场备注与位置</summary>
              <label>
                现场备注
                <textarea value={remark} maxLength={2000} disabled={uploading || syncing} onChange={(event) => { if (!captureBusy.current) setRemark(event.target.value) }} placeholder="施工内容、关键工序、异常情况等（选填）" rows={3} />
              </label>
              <div className="location-row">
                <button className="secondary-button" onClick={locate} disabled={locating || uploading || syncing}>{locating ? '定位中…' : location ? '重新定位' : '记录 GPS 位置'}</button>
                <span>{location ? `${location.latitude.toFixed(5)}, ${location.longitude.toFixed(5)}${location.accuracy ? `（±${Math.round(location.accuracy)}m）` : ''}` : '未记录位置'}</span>
              </div>
            </details>

            <div className="submit-dock">
              <div><b>{files.length}</b> 个文件<span>{online ? '在线上传' : '离线暂存'}</span></div>
              <button className="primary-button" onClick={submitCapture} disabled={uploading || syncing || loadingWorkspace || !workpointId || !files.length}>
                {uploading ? '保存处理中…' : online ? '提交到影像库' : '保存到待传队列'}
              </button>
            </div>
          </div>
        )}

        {tab === 'queue' && (
          <section className="list-page">
            <div className="page-title"><div><h2>待上传</h2><p>影像文件保存在本机浏览器中</p></div>{canCapture && <button className="primary-button compact" onClick={syncQueue} disabled={!online || syncing || !queue.length}>{syncing ? '续传中…' : '全部续传'}</button>}</div>
            {!queue.length ? <div className="empty-state">没有待上传的现场数据</div> : queue.map((item) => {
              // 每条都按"当前账号 + 当前项目"判定一次：能不能用现在的身份上传
              const plan = planQueueItem(item, { userId: user?.id || null, projectId })
              return (
                <article className="queue-card" key={item.id}>
                  <div className="queue-card-head">
                    <b>{item.files.length} 个文件</b>
                    <span className={item.status}>
                      {!plan.canSync
                        ? (plan.reason === 'legacy-unassigned' ? '待确认归属'
                          : plan.reason === 'other-account' ? '其它账号'
                            : plan.reason === 'project-mismatch' ? '其它项目' : '文件已丢失')
                        : item.status === 'failed' ? '需处理' : '等待上传'}
                    </span>
                  </div>
                  <p>{item.workpointPath}</p>
                  <div className="meta-line">
                    采集账号：{item.ownerName || (item.ownerId ? item.ownerId.slice(0, 8) : '未记录')} · {formatTime(item.captureTime)} · {item.location ? '有定位' : '无定位'}
                  </div>
                  {item.error && <div className="inline-error">{item.error}</div>}
                  {!plan.canSync && plan.message && <div className="inline-error">{plan.message}</div>}
                  {canCapture && <div className="queue-actions">
                    {plan.reason === 'legacy-unassigned' && item.projectId === projectId && (
                      <button onClick={() => claimQueueItem(item.id)}>归属到当前账号</button>
                    )}
                    <button onClick={() => deleteQueueItem(item.id)} disabled={item.ownerId !== user.id || item.projectId !== projectId || syncing || uploading}>移除本机数据</button>
                  </div>}
                </article>
              )
            })}
          </section>
        )}

        {tab === 'recent' && (
          <section className="list-page">
            <div className="page-title"><div><h2>上传记录</h2><p>当前项目最近 20 条记录；识别结果仍需人工核对</p></div><button className="secondary-button compact" onClick={refreshRecent} disabled={!online}>刷新</button></div>
            {!recent.length ? <div className="empty-state">暂无上传记录，或当前处于离线状态</div> : recent.map((image) => (
              <article className="recent-row" key={image.id}>
                <div className="file-type">{(image.original_filename?.split('.').pop() || '文件').toUpperCase()}</div>
                <div className="recent-main"><b>{image.original_filename || '现场影像'}</b><span>{image.capture_time ? `拍摄 ${formatTime(image.capture_time)}` : `拍摄时间未知 · 上传 ${formatTime(image.created_at)}`} · {image.file_size || '大小未知'}</span></div>
                <span className={`recognition ${image.recognition_status}`}>{recognitionLabel(image.recognition_status)}</span>
                <button className="text-button" disabled={uploading || syncing} onClick={() => openDiary({ workpointId: image.workpoint_id || '', date: (image.capture_time || image.created_at).slice(0, 10), imageIds: [image.id] })}>{canCapture ? '填写日报' : '查看日报'}</button>
              </article>
            ))}
          </section>
        )}
        {tab === 'daily' && <>
          {canCapture && currentProject && !showLegacyDiary && <CaptureComposer key={`${user.id}:${projectId}:${token}:${matchingDiary?.key || ''}`} token={token} user={user} project={currentProject} online={online} initial={matchingDiary || undefined} />}
          {(!canCapture || showLegacyDiary) && <MobileDailyLog key={`${user.id}:${projectId}:${matchingDiary?.key || 'default'}`} token={token} user={user} projectId={projectId} online={online} workpoints={leaves} images={recent}
            initial={matchingDiary || undefined} />}
          {canCapture && <button className="text-button" onClick={() => { setDiaryEntry(null); setLegacyDiary(showLegacyDiary ? 'quick' : 'legacy') }}>{showLegacyDiary ? '现场简填' : '打开已有日报与旧草稿'}</button>}
        </>}
      </main>

      <nav className="bottom-nav mobile-diary-nav" aria-label="采集端导航">
        {canCapture && <button className={tab === 'capture' ? 'active' : ''} onClick={() => setTab('capture')}><span>采集</span><small>拍照上传</small></button>}
        <button className={tab === 'queue' ? 'active' : ''} onClick={() => setTab('queue')}><span>待上传{queue.length ? ` ${queue.length}` : ''}</span><small>弱网续传</small></button>
        <button className={tab === 'recent' ? 'active' : ''} onClick={() => setTab('recent')}><span>已上传</span><small>查看记录</small></button>
        <button className={tab === 'daily' ? 'active' : ''} onClick={() => setTab('daily')}><span>简填</span><small>填报与状态</small></button>
      </nav>

      {pickerOpen && (
        <div className="picker-layer" role="dialog" aria-modal="true" aria-label="选择分项">
          <div className="picker-panel">
            <div className="picker-header"><div><h2>选择分项</h2><p>与网页端一致，按清单树逐级定位</p></div><button onClick={() => setPickerOpen(false)}>关闭</button></div>
            <div className="cascade-picker">
              {!selectionLevels[0]?.length && <div className="empty-state">当前项目没有可选清单树</div>}
              {selectionLevels.map((options, levelIndex) => {
                const selectedId = selectedPath[levelIndex] || ''
                const isLeafLevel = options.length > 0 && options.every((item) => !(item.children || []).length)
                return (
                  <label key={`${levelIndex}-${selectedPath[levelIndex - 1] || 'root'}`}>
                    <span>{getLevelLabel(options, levelIndex)}</span>
                    <select value={selectedId} onChange={(event) => selectAtLevel(levelIndex, event.target.value)} autoFocus={levelIndex === 0}>
                      <option value="">{isLeafLevel ? '输入名称或编码前请展开选择' : '请选择'}</option>
                      {options.map((item) => (
                        <option key={item.id} value={item.id}>
                          {isLeafLevel ? `${getItemCode(item)} · ${item.name}` : item.name}
                        </option>
                      ))}
                    </select>
                  </label>
                )
              })}
              <div className={`cascade-result ${selectedWorkpoint ? 'ready' : ''}`}>
                <b>{selectedWorkpoint ? '已定位到最终填报分项' : '请继续选择，直至最终填报分项'}</b>
                <span>{selectedWorkpoint?.path || '桥梁会继续显示上部结构、下部结构等层级'}</span>
              </div>
            </div>
            <div className="picker-confirm">
              <button className="primary-button" disabled={!workpointId} onClick={() => setPickerOpen(false)}>确认选择</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

export default MobileApp
