import MobileSceneRecords from './MobileSceneRecords'
import {useMobileMembership} from './useMobileMembership'
import MobileMessageCenter from './MobileMessageCenter'
import {useMobileHistory} from './useMobileHistory'
import {getMobileMessages,getMobileDailyLog} from './api'
import { diaryCaptureLocalTime } from './diaryCaptureTime'
import MobileUploadSettings, {useUploadPolicy} from './MobileUploadSettings'
import MobileQueuePage from './MobileQueuePage'
import MobileDrafts, {type DraftCard} from './MobileDrafts'
import MobileUploadRecordsLive from './MobileUploadRecordsLive'
import MobileHelpPage from './MobileHelpPage'
import MobileNotificationSettings from './MobileNotificationSettings'
import MobileDevicePermissions from './MobileDevicePermissions'
import MobileProjectTeam from './MobileProjectTeam'
import MobileHandlingRecordsLive from './MobileHandlingRecordsLive'
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState, type SetStateAction } from 'react'
import {
  ApiError,
  getProjects,
  getRecentImages,
  getReportCandidates,
  getWorkpointTree,
  login,
  logoutMobile,
  uploadQueued,
  type ReportCandidate,
} from './api'
import { MobileHeader, MobileBottomNav, MobilePageTitle, MobileSheet } from './MobileWorkbench'
import MobileCircle from './MobileCircle'
import MobileProfilePage from './MobileProfilePage'
import MobileRealHome from './MobileRealHome'
import MobileIssueWorkbench, { ProtectedMobileImage } from './MobileIssueWorkbench'
import { VoiceInput } from './VoiceInput'
import MobileCapturePage, {type CaptureSource} from './MobileCapturePage'
import {useCapturePersistence} from './capturePersistence'
import { offlineQueue } from './offlineQueue'
import {
  partitionQueue, planQueueItem, resolveUploadOutcome, storageFailureMessage,
} from './queuePolicy'
import { NODE_TYPE_LABELS } from '../types'
import MobileDailyLog, { type MobileDiaryEntry } from './MobileDailyLog'
import type {
  LocationData,
  Project,
  QueuedUpload,
  SiteImage,
  UserBrief,
  WorkpointLeaf,
  WorkpointNode,
} from './types'

type Tab = 'scene' | 'messages' | 'drafts' | 'circle' | 'home' | 'issues' | 'profile' | 'capture' | 'queue' | 'recent' | 'daily' | 'records' | 'team' | 'device' | 'notification-settings' | 'upload-settings' | 'help'

interface SelectedFile {
  id: string
  file: File
  previewUrl: string
}

interface CaptureDraft {
  source?: CaptureSource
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

function LoginScreen({ onLogin, notice }: { onLogin: (token: string, user: UserBrief) => void;notice?:string }) {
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
        {notice&&<p role="status">{notice}</p>}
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
  const [logoutBusy,setLogoutBusy]=useState(false),[logoutNotice,setLogoutNotice]=useState('')
  const [token, setToken] = useState(() => localStorage.getItem(TOKEN_KEY) || '')
  const [user, setUser] = useState<UserBrief | null>(() => readJson<UserBrief | null>(USER_KEY, null))
  const uploadPolicy=useUploadPolicy(user?.id||'signed-out')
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
  const captureSource = captureDrafts[draftScope]?.source
  const setCaptureSource = (source: CaptureSource | undefined) => setDraftField('source', source)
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
  const [sceneEntry,setSceneEntry]=useState<'photo'|'voice'|'upload'|'manual'|'list'>('manual'),[sceneBusy,setSceneBusy]=useState(false)
  const [tab, setTab] = useState<Tab>('home')
  const membership = useMobileMembership(token, projectId, tab==='profile'||tab==='team')
  const [businessBusy, setBusinessBusy] = useState(false)
  const [issueId, setIssueId] = useState<string | null>(null)
  const [captureIssueId, setCaptureIssueId] = useState<string | null>(null)
  const [captureResult, setCaptureResult] = useState<{source?:CaptureSource;images:SiteImage[]} | null>(null)
  const [revision, setRevision] = useState(0)
  const [circleMine,setCircleMine]=useState(false)
  const [queueKnown,setQueueKnown]=useState(false)
  const [recentKnown,setRecentKnown]=useState(false)
  const [recentTotal,setRecentTotal]=useState<number|null>(null)
  const [sheet, setSheet] = useState<'reminders' | 'voice' | null>(null)
  const [previewId, setPreviewId] = useState<string | null>(null)
  const [diaryEntry, setDiaryEntry] = useState<(MobileDiaryEntry & { ownerId: string; projectId: string; key: string }) | null>(null)
  const [online, setOnline] = useState(navigator.onLine)
  const [message, setMessage] = useState<{ type: 'success' | 'error' | 'info'; text: string } | null>(null)
  const [loadingWorkspace, setLoadingWorkspace] = useState(false)
  const [installPrompt, setInstallPrompt] = useState<InstallPromptEvent | null>(null)
  const [captureMode,setCaptureMode]=useState<'photo'|'upload'|'manual'>('photo')
  const cameraInput = useRef<HTMLInputElement>(null)
  const galleryInput = useRef<HTMLInputElement>(null)
  const latestDrafts = useRef(captureDrafts)
  const captureBusy = useRef(false)
  const sessionScope = JSON.stringify([token, user?.id || '', projectId])
  const currentSessionScope = useRef(sessionScope)
  currentSessionScope.current = sessionScope
  const recentRequest = useRef(0)
  const persistence = useCapturePersistence(draftScope,captureDrafts[draftScope] || emptyDraft,restored => {setCaptureDrafts(current => ({...current,[draftScope]:restored}));setCaptureIssueId(restored.source?.kind==='issue'?restored.source.id||null:null)},!!user,true)


  useEffect(() => { if (user && !canCapture && tab === 'capture') setTab('recent') }, [user, canCapture, tab])
  const hasUnsavedFiles = Object.values(captureDrafts).some(draft => draft.files.length > 0)
  useMobileHistory(`formal:${user?.id||'signed-out'}:${projectId}`,{tab,issueId,diaryEntry},entry=>{
    setTab(entry?.tab||'home');setIssueId(entry?.issueId||null);setDiaryEntry(entry?.diaryEntry||null)
  },()=>sceneBusy||uploading||syncing||businessBusy||logoutBusy||((files.length>0||!!remark.trim())&&!persistence.saved))
  useEffect(() => {
    if (!hasUnsavedFiles && !uploading && !syncing) return
    const guard = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = '' }
    window.addEventListener('beforeunload', guard)
    return () => window.removeEventListener('beforeunload', guard)
  }, [hasUnsavedFiles, uploading, syncing])

  const currentProject = projects.find((item) => item.id === projectId) || null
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
    setIssueId(null)
    setCaptureIssueId(null)
    setSheet(null)
    setPreviewId(null)
    setTab('home')
  }, [])

  const userLogout = async () => {
    if(logoutBusy)return
    if(!online){setLogoutNotice('当前离线，仅退出本机；服务器会话未确认注销。本机草稿和待上传资料仍保留。');logout();return}
    setLogoutBusy(true)
    try {await logoutMobile(token);setLogoutNotice('服务器会话已注销，本机草稿和待上传资料仍保留。');logout()}
    catch(err){if(err instanceof ApiError&&err.status===401){setLogoutNotice('登录已失效，本机资料仍保留。');logout()}else showMessage('error','服务器注销未确认，请重试；当前登录和本机资料仍保留。')}
    finally{setLogoutBusy(false)}
  }

  const refreshQueue = useCallback(async () => {
    try {
      const items = await offlineQueue.list()
      setQueueKnown(true)
      setQueue(items.sort((a, b) => a.createdAt.localeCompare(b.createdAt)))
    } catch (err) {
      setQueueKnown(false)
      showMessage('error', err instanceof Error ? err.message : '读取待传队列失败')
    }
  }, [])

  const refreshRecent = useCallback(async () => {
    if (!token || !projectId || !user || !online) return
    const scope = JSON.stringify([token, user.id, projectId])
    const request = ++recentRequest.current
    try {
      const page = await getRecentImages(token, projectId, user.id)
      const items=page.items
      if (scope === currentSessionScope.current && request === recentRequest.current) {
        setRecentKnown(true)
        setRecentTotal(typeof page.total==='number'&&Number.isFinite(page.total)&&page.total>=0?page.total:null)
        setRecent(items)
        try { localStorage.setItem(`zhimou:mobile:uploaded:${user.id}:${projectId}`, JSON.stringify(items)) } catch { /* 联网列表仍可用；不影响影像入库事实。 */ }
      }
    } catch (err) {
      if (scope !== currentSessionScope.current || request !== recentRequest.current) return
      setRecentKnown(false);setRecentTotal(null)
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
    setRecentKnown(false);setRecentTotal(null)
    setRecent(user ? readJson<SiteImage[]>(`zhimou:mobile:uploaded:${user.id}:${projectId}`, []) : [])
    refreshRecent()
  }, [refreshRecent, user?.id, projectId])

  const [messageUnread,setMessageUnread]=useState<number|null>(null)
  useEffect(()=>{let alive=true;setMessageUnread(null);if(token&&user&&projectId&&online)getMobileMessages(token,projectId).then(d=>{if(alive&&Number.isInteger(d.unread))setMessageUnread(d.unread)}).catch(()=>{});return()=>{alive=false}},[token,user?.id,projectId,online,tab])
  const openDiary = (entry: MobileDiaryEntry) => {
    if (!user || uploading || syncing) return
    setDiaryEntry({ ...entry, ownerId: user.id, projectId, key: makeId() }); setTab('daily')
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

  const clearForm = async () => {
    files.forEach(item => URL.revokeObjectURL(item.previewUrl))
    const cleared={...(captureDrafts[draftScope]||emptyDraft),files:[],remark:'',location:null,captureTime:localDateTimeValue()}
    setCaptureDrafts(current=>({...current,[draftScope]:cleared}))
    try {await persistence.flush(cleared)} catch {showMessage('error','影像已保存在待传队列，本机旧草稿清理失败。请先检查队列，避免重复采集。')}
  }

  const locate = () => {
    if (!window.isSecureContext || !navigator.geolocation) {
      showMessage('error', '当前环境不支持定位，请手动核对施工部位；定位需 HTTPS 或本机入口。')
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
        showMessage('error', error.code === 1 ? '定位权限未开启，可在浏览器设置恢复；也可手动核对施工部位继续采集。' : error.code === 3 ? '定位超时，请重试或手动核对施工部位。' : '暂时无法获取位置，请手动核对施工部位。')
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
    await clearForm()
    setTab('queue')
    showMessage('info', reason)
  }

  const rememberUploaded = (item: QueuedUpload, uploaded: SiteImage[]) => {
    // 施工日期来自现场表单；不截取 UTC 时间戳，以免午夜采集归到前一天。
    const batch = { id: item.id, ownerId: item.ownerId, projectId: item.projectId, workpointId: item.workpointId, workpointPath: item.workpointPath, ids: uploaded.map(image => image.id), date: item.reportDate || '' }
    setHandoffs(current => [...current.filter(existing => existing.id !== batch.id), batch])
    setRecent(current => [...uploaded, ...current.filter(existing => !uploaded.some(image => image.id === existing.id))].slice(0, 20))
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
      await clearForm()
      await refreshQueue()
      const plan = planQueueItem(item, { userId: user.id, projectId })
      const uploaded = await uploadQueued(token, item, plan.idempotencyKeys, confirmedFiles => offlineQueue.put({...item,confirmedFiles:[...confirmedFiles]}))
      const outcome = resolveUploadOutcome(item.files.length, uploaded.length)
      if (!outcome.remove) throw new ApiError(outcome.warning || '服务端未确认全部文件', 0)
      await offlineQueue.removeOwned(item.id, { ownerId: item.ownerId, projectId: item.projectId })
      rememberUploaded(item, uploaded)
      setCaptureResult({source:captureSource,images:uploaded})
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
        await offlineQueue.put({ ...((await offlineQueue.list()).find(entry=>entry.id===item.id)||item), status: 'failed', error: err instanceof Error ? err.message : '上传失败' })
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
          const uploaded = await uploadQueued(token, item, plan.idempotencyKeys, confirmedFiles => offlineQueue.put({...item,confirmedFiles:[...confirmedFiles]}))
          // 只有服务端确实确认了同样数量的文件才算同步成功
          const outcome = resolveUploadOutcome(item.files.length, uploaded.length)
          if (outcome.remove) {
            await offlineQueue.removeOwned(item.id, { ownerId: item.ownerId, projectId: item.projectId })
            rememberUploaded(item, uploaded)
            successCount += 1
          } else {
            await offlineQueue.put({ ...((await offlineQueue.list()).find(entry=>entry.id===item.id)||item), status: 'failed', error: outcome.warning || '服务端未确认全部文件' })
            showMessage('error', outcome.warning || '服务端未确认全部文件，本条已保留待续传')
          }
        } catch (err) {
          if (err instanceof ApiError && err.status === 401) {
            logout()
            break
          }
          const networkFailure = err instanceof ApiError && [0, 408, 502, 503, 504].includes(err.status)
          if (!networkFailure) {
            await offlineQueue.put({ ...((await offlineQueue.list()).find(entry=>entry.id===item.id)||item), status: 'failed', error: err instanceof Error ? err.message : '上传失败' })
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
    if (uploadPolicy.ready && uploadPolicy.auto && canCapture && online && queue.length && token) syncQueue()
  }, [uploadPolicy.ready,uploadPolicy.auto,canCapture, online, queue.length, token]) // eslint-disable-line react-hooks/exhaustive-deps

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

  if (!token || !user) return <LoginScreen notice={logoutNotice} onLogin={handleLogin} />

let localDraftReadFailed=false
  const getDraftCards = ():DraftCard[] => {
    if(!user)return []
    const rows:DraftCard[]=[]
    if(files.length||remark.trim())rows.push({id:'capture',kind:'现场采集',title:captureSource?.title||'现场采集记录',part:selectedWorkpoint?.path||'施工部位未选择',status:`${files.length}张照片 · ${persistence.saved?'尚未上传':'保存待确认'}`,image:files[0]?<img src={files[0].previewUrl} alt="采集草稿缩略图"/>:undefined,onOpen:()=>setTab('capture'),onDelete:canCapture?async()=>{if(uploading||syncing)throw new Error('正在处理');const cleared={...(captureDrafts[draftScope]||emptyDraft),files:[],remark:''};await persistence.flush(cleared);setCaptureDrafts(current=>({...current,[draftScope]:cleared}))}:undefined})
    try{for(let index=0;index<localStorage.length;index++){
      const key=localStorage.key(index);if(!key?.startsWith('zhimou:mobile:daily:'))continue
      const d=JSON.parse(localStorage.getItem(key)||'null')
      if(d?.v!==1||d.ownerId!==user.id||d.projectId!==projectId||d.viewOnly||(d.authorId&&d.authorId!==user.id)||!['draft','returned'].includes(d.status)||typeof d.workpointId!=='string'||typeof d.date!=='string'||typeof d.taskId!=='string'||!d.values||!Array.isArray(d.imageIds))continue
      if(key!==`zhimou:mobile:daily:${JSON.stringify([d.ownerId,d.projectId,d.workpointId,d.date,d.taskId])}`)continue
      if(!d.imageIds.length&&!Object.values(d.values).some(v=>typeof v==='string'&&v.trim()))continue
      rows.push({id:key,kind:'工程日报',title:`${d.date} 工程日报`,part:leaves.find(p=>p.id===d.workpointId)?.path||'施工部位未记录',time:d.savedAt,status:d.status==='returned'?'已退回，待修改':'本机输入，提交状态需核对',onOpen:()=>{localStorage.setItem(`zhimou:mobile:daily-last:${JSON.stringify([user.id,projectId])}`,JSON.stringify({workpointId:d.workpointId,date:d.date,taskId:d.taskId}));openDiary({workpointId:d.workpointId,date:d.date,imageIds:d.imageIds,logId:d.logId,taskId:d.taskId})},onDelete:canCapture?()=>{localStorage.removeItem(key);setRevision(v=>v+1)}:undefined})
    }}catch{localDraftReadFailed=true}
    return rows
  }

  const localDraftCards=getDraftCards()
  return (
    <div className={`mobile-app mw-app ${tab==='messages'?'mn-app':''}`}>
      <MobileHeader circle={tab==='circle'} projects={projects} projectId={projectId} onProject={id => {setIssueId(null); setCaptureIssueId(null); setProjectId(id)}} location={selectedWorkpoint?.path || ''} online={online} disabled={sceneBusy || loadingWorkspace || uploading || syncing || (businessBusy && tab === 'issues')} unreadCount={messageUnread} onNotifications={() => setTab('messages')} />

      {installPrompt && (
        <button className="install-bar" onClick={install}>安装到手机桌面，获得更稳定的采集体验</button>
      )}

      {message && <div className={`toast ${message.type}`}>{message.text}</div>}

      <main className="app-content">
        {tab !== 'scene' && tab !== 'home' && tab !== 'circle' && tab !== 'profile' && tab !== 'records' && tab !== 'team' && tab !== 'device' && tab !== 'notification-settings' && tab !== 'help' && tab !== 'messages' && <MobilePageTitle title={({'upload-settings':'上传设置',drafts:'我的草稿',circle:'现场圈',capture:'现场采集',queue:'待上传',recent:'上传记录',daily:'工程日报',issues:'我的问题',profile:'我的工作'})[tab]} onBack={() => {if (!businessBusy && !uploading && !syncing) setTab('home')}} />}
        {tab==='scene'&&<MobileSceneRecords key={`${user.id}:${projectId}`} scope={`scene:${user.id}:${projectId}`} token={token} projectId={projectId} online={online} project={currentProject?.name||'请选择项目'} parts={leaves.map(p=>({id:p.id,name:p.path}))} author={user.full_name||user.username} entry={sceneEntry} onSaving={setSceneBusy} onBack={()=>setTab('home')} onIssues={id=>{setIssueId(id||null);setTab('issues')}} onDiary={(text,part,server)=>{const date=server?.record_date||new Date().toLocaleDateString('sv-SE');if(!part){showMessage('info','请先在记录中选择施工部位');return}try{const key=`zhimou:mobile:daily:${JSON.stringify([user.id,projectId,part,date,''])}`;const old=JSON.parse(localStorage.getItem(key)||'null');if(old&&(!['draft','returned'].includes(old.status)||old.viewOnly)){showMessage('info','原日报不可编辑，请核对原记录');return}const values=old?.values||{process:'',completion:'',issues:'',quantity_done:'',quantity_unit:'',personnel_count:'',machinery_count:''};if(!server||!old?.sceneIds?.includes(server.id))values.process=[values.process,text].filter(Boolean).join('\n');if(values.process.length>2000){showMessage('info','追加后正文超过2000字，请先整理原日报');return}localStorage.setItem(key,JSON.stringify({...old,v:1,ownerId:user.id,projectId,workpointId:part,date,taskId:'',imageIds:[...new Set([...(old?.imageIds||[]),...(server?.images.map(i=>i.id)||[])])],sceneIds:[...new Set([...(old?.sceneIds||[]),...(server?[server.id]:[])])],status:old?.status||'draft',savedAt:new Date().toISOString(),values}));openDiary({workpointId:part,date,imageIds:[...new Set([...(old?.imageIds||[]),...(server?.images.map(i=>i.id)||[])])],sceneIds:[...new Set([...(old?.sceneIds||[]),...(server?[server.id]:[])])]})}catch{showMessage('error','日报草稿保存失败，现场记录保留在本机')}}}/>}
        {tab === 'home' && <MobileRealHome token={token} user={user} projectId={projectId} online={online} queueCount={queue.filter(item => item.ownerId === user.id && item.projectId === projectId).length} canCapture={canCapture} revision={revision} onCapture={() => {setSceneEntry('photo');setTab('scene')}} onUploadFiles={() => {setSceneEntry('upload');setTab('scene')}} onManual={() => {setSceneEntry('manual');setTab('scene')}} onDaily={entry => {if (entry) openDiary(entry); else setTab('daily')}} onIssue={id => {setIssueId(id); setTab('issues')}} onVoice={() => {setSceneEntry('voice');setTab('scene')}} onQueue={() => setTab('queue')} />}
        {['queue','recent','daily'].includes(tab) && <div className="mw-task-tabs" aria-label="采集与记录入口"><button onClick={() => setTab('capture')} disabled={!canCapture || uploading || syncing || businessBusy}>拍照采集</button><button onClick={() => setTab('queue')} disabled={uploading || syncing || businessBusy}>待上传</button><button onClick={() => setTab('recent')} disabled={uploading || syncing || businessBusy}>已上传 查看记录</button><button onClick={() => setTab('daily')} disabled={uploading || syncing || businessBusy}>日报 填写与状态</button></div>}
        {captureIssueId && ['queue','recent'].includes(tab) && <div className="mw-notice">正在补充原事项证据。上传后仍需返回办理页人工提交。<button className="secondary-button" disabled={uploading || syncing} onClick={() => {setIssueId(captureIssueId); setTab('issues')}}>返回原事项</button></div>}
        {tab === 'issues' && <MobileIssueWorkbench key={`${user.id}:${projectId}`} token={token} user={user} projectId={projectId} online={online} images={recent} workpoints={leaves} initialId={issueId} onBusyChange={setBusinessBusy} onDone={() => setRevision(value => value+1)} onCapture={issue => {setCaptureMode('photo');if ((files.length || remark.trim()) && captureSource?.id !== issue.id) {showMessage('info','请先处理已有采集草稿，再补充其他事项。'); setTab('capture');return} setCaptureSource({kind:'issue',id:issue.id,title:issue.title,usageTitle:issue.status==='resolved'?'复查补证据':'整改补证据',requirement:issue.control_measures||'请拍清完整防护边缘，补充整改后全景照片。',imageId:issue.discovery_image_id});setCaptureIssueId(issue.id); setIssueId(issue.id); if (issue.workpoint_id) pickCandidate(issue.workpoint_id); setTab('capture')}} />}
        {tab === 'circle' && <MobileCircle canWrite={canCapture} mine={circleMine} key={`${user.id}:${projectId}`} token={token} projectId={projectId} userId={user.id} workpointId={workpointId} workpoints={leaves}/> }
        {tab==='help'&&<MobileHelpPage key={`${user.id}:${projectId}`} scope={`${user.id}:${projectId}`} onBack={()=>setTab('profile')} onGo={target=>{if(target==='issues')setIssueId(null);setTab(target)}}/>}
        {tab==='messages'&&<MobileMessageCenter key={`${user.id}:${projectId}`} token={token} userId={user.id} projectId={projectId} online={online} onUnread={setMessageUnread} onBack={()=>setTab('profile')} onOpen={async m=>{const issue=m.payload.issue_id,log=m.payload.daily_log_id||m.payload.log_id,image=m.payload.image_id;if(typeof issue==='string'){setIssueId(issue);setTab('issues')}else if(typeof log==='string'){const record=await getMobileDailyLog(token,log);if(record.project_id!==projectId)throw Error('日报项目归属异常');openDiary({logId:log,workpointId:record.workpoint_id,date:record.date,imageIds:[],taskId:record.work_task_id||undefined})}else if(typeof image==='string'){setPreviewId(image)}else throw Error('此消息未提供可访问的手机事项入口，请在电脑端核对原记录。')}}/>}
        {tab==='notification-settings'&&<MobileNotificationSettings token={token} projectId={projectId} key={`${user.id}:${projectId}`} scope={`${user.id}:${projectId}`} onBack={()=>setTab('profile')} onMessages={()=>setTab('messages')} onIssues={()=>{setIssueId(null);setTab('issues')}}/>}
        {tab==='device'&&<MobileDevicePermissions saved={persistence.saved} hasDraft={!!(files.length||remark.trim())} error={persistence.error} onBack={()=>setTab('profile')} onCapture={()=>setTab('capture')} onQueue={()=>setTab('queue')}/>}
        {tab==='team'&&<MobileProjectTeam token={token} admin={user.role==='admin'} membership={membership.data} error={membership.error} onRetry={membership.retry} projects={projects} projectId={projectId} role={user.role==='technician'?'施工员':user.role} onBack={()=>setTab('profile')} onProject={id=>{if((files.length||remark.trim())&&!persistence.saved){showMessage('info','请先保存当前采集草稿，再切换项目。');return}setIssueId(null);setCaptureIssueId(null);setProjectId(id)}} onCapture={id=>{if(files.length||remark.trim()){showMessage('info','请先处理原采集草稿。');setTab('capture');return}setCaptureSource(undefined);setCaptureIssueId(null);pickCandidate(id);setTab('capture')}} onIssues={()=>{setIssueId(null);setTab('issues')}} visible={leaves.map(i=>({id:i.id,name:i.path}))}/>}
        {tab==='records'&&<MobileHandlingRecordsLive key={`${user.id}:${projectId}`} token={token} userId={user.id} projectId={projectId} project={projects.find(p=>p.id===projectId)?.name||''} onBack={()=>setTab('profile')} onOpen={id=>{setIssueId(id);setTab('issues')}}/>}
        {tab==='upload-settings'&&<MobileUploadSettings online={online} auto={uploadPolicy.auto} ready={uploadPolicy.ready} saved={uploadPolicy.saved} error={uploadPolicy.error} busy={syncing||uploading} count={queueKnown?queue.filter(i=>i.ownerId===user.id&&i.projectId===projectId).length:null} failed={queueKnown?queue.filter(i=>i.ownerId===user.id&&i.projectId===projectId&&i.status==='failed').length:null} onAuto={uploadPolicy.setAuto} onBack={()=>setTab('profile')} onQueue={()=>setTab('queue')} onRecords={()=>setTab('recent')}/>}
        {tab==='drafts'&&<MobileDrafts project={projects.find(p=>p.id===projectId)?.name||''} rows={localDraftCards} notice={localDraftReadFailed?'部分本机草稿读取失败，列表与数量待确认。':'采集与本机日报草稿；整改记录请在问题办理中核对。日报提交状态以服务端原记录为准。'} onBack={()=>setTab('profile')} onCapture={()=>setTab(canCapture?'capture':'recent')}/>}
        {tab === 'profile' && <MobileProfilePage onSceneRecords={()=>{setSceneEntry('list');setTab('scene')}} onUploadSettings={()=>setTab('upload-settings')} uploadPolicyLabel={!uploadPolicy.ready||uploadPolicy.error?'设置待确认':uploadPolicy.auto?'自动续传':'手动续传'} unit={membership.data?.team||membership.data?.unit||undefined} username={user.username} name={user.full_name||user.username} role={({admin:'管理员',manager:'管理人员',project_manager:'项目经理',technician:'施工员',viewer:'查看人员'} as Record<string,string>)[user.role]||user.role} duties="按当前账号权限办理现场工作" projects={projects} projectId={projectId} onProject={id=>{setIssueId(null);setCaptureIssueId(null);setProjectId(id)}} queueCount={queueKnown?queue.filter(item=>item.ownerId===user.id&&item.projectId===projectId).length:null} failedCount={queueKnown?queue.filter(item=>item.ownerId===user.id&&item.projectId===projectId&&item.status==='failed').length:null} draftCount={!persistence.ready||persistence.error||localDraftReadFailed?null:localDraftCards.length} onDrafts={()=>setTab('drafts')} uploadedCount={recentKnown?recentTotal:null} hasCaptureDraft={!!(files.length||remark.trim())} saved={persistence.saved} busy={uploading||syncing||loadingWorkspace||logoutBusy} onQueue={()=>setTab('queue')} onRecent={()=>setTab('recent')} onCapture={()=>setTab('capture')} onDaily={()=>setTab('daily')} onCircle={()=>{setCircleMine(true);setTab('circle')}} onIssues={()=>{setIssueId(null);setTab('issues')}} onRecords={()=>setTab('records')} onTeam={()=>setTab('team')} onDevice={()=>setTab('device')} onNotificationSettings={()=>setTab('notification-settings')} onHelp={()=>setTab('help')} onLogout={()=>void userLogout()}/>}


        {['recent','daily'].includes(tab) && handoffs.some(batch => batch.ownerId === user.id && batch.projectId === projectId) && <section className="handoff-section" aria-label="已上传待填日报">
          <div className="page-title"><div><h2>已上传，待填写日报</h2><p>上传保存了影像；在手机填写并提交日报后，才会进入复核。</p></div></div>
          {handoffs.filter(batch => batch.ownerId === user.id && batch.projectId === projectId).map(batch => <article className="handoff-row" key={batch.id}>
            <div className="handoff-title"><b>{batch.workpointPath || '本批现场影像'}</b><span>{batch.ids.length} 个文件</span></div>
            <div className="handoff-action"><label>本次日报日期<input type="date" disabled={uploading || syncing} value={batch.date} onChange={event => setHandoffs(current => current.map(item => item.id === batch.id ? { ...item, date: event.target.value } : item))} /></label>
            {batch.date ? <button className="secondary-button" disabled={uploading || syncing} onClick={() => openDiary({ workpointId: batch.workpointId, date: batch.date, imageIds: batch.ids })}>手机填写本批日报</button> : <p>请补选施工日期</p>}</div>
          </article>)}
        </section>}

        {canCapture && tab === 'capture' && <>
          <MobileCapturePage mode={captureSource&&captureSource.kind!=='ordinary'?'photo':captureMode} onManualDone={() => setTab('home')} project={currentProject?.name || '请先选择项目'} part={selectedWorkpoint?.path || ''} source={captureSource} original={captureSource?.imageId ? <ProtectedMobileImage token={token} id={captureSource.imageId} onZoom={() => setPreviewId(captureSource.imageId!)} /> : undefined} files={files} note={remark} time={captureTime} position={locating?'定位中…':location?'已定位':'未定位'} online={online} busy={uploading || syncing || loadingWorkspace || !persistence.ready} saved={persistence.saved} error={persistence.error} onPart={() => setPickerOpen(true)} onSource={captureSource ? () => {if(captureSource.kind==='issue'){setIssueId(captureSource.id||null);setTab('issues')}else if(captureSource.entry)openDiary(captureSource.entry)} : undefined} onCamera={() => cameraInput.current?.click()} onGallery={() => galleryInput.current?.click()} onRemove={removeFile} onNote={setRemark} onTime={setCaptureTime} onLocate={locate} onUpload={submitCapture} />
          <input ref={cameraInput} className="hidden-input" type="file" accept="image/*" capture="environment" onChange={event => {addFiles(event.target.files);event.target.value=''}} />
          <input ref={galleryInput} className="hidden-input" type="file" accept="image/*,video/mp4,video/quicktime" multiple onChange={event => {addFiles(event.target.files);event.target.value=''}} />
        </>}

        {tab==='queue'&&<MobileQueuePage project={projects.find(p=>p.id===projectId)?.name||''} online={online} busy={syncing||uploading} known={queueKnown} onBack={()=>setTab('profile')} onRecords={()=>setTab('recent')} onSync={canCapture?()=>void syncQueue():undefined} rows={queue.map(item=>{
              // 每条都按"当前账号 + 当前项目"判定一次：能不能用现在的身份上传
              const plan = planQueueItem(item, { userId: user?.id || null, projectId })
              return {id:item.id,label:`${item.workpointPath} ${item.files.map(f=>f.name).join(' ')}`,status:!plan.canSync?'blocked' as const:item.status==='failed'?'failed' as const:'waiting' as const,files:item.files.length,remaining:item.files.length-(item.confirmedFiles?.length||0),onRemove:canCapture&&item.ownerId===user.id&&item.projectId===projectId?()=>deleteQueueItem(item.id):undefined,content:(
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
                  <ul className="mc-progress-list">{item.files.map((file,index)=><li key={index}><span>{file.name}</span><b>{item.confirmedFiles?.some(entry=>entry.index===index)?'已上传':'待上传／待重试'}</b></li>)}</ul>
                  <div className="meta-line">
                    采集账号：{item.ownerName || (item.ownerId ? item.ownerId.slice(0, 8) : '未记录')} · {formatTime(item.captureTime)} · {item.location ? '有定位' : '无定位'}
                  </div>
                  {item.error && <div className="inline-error">{item.error}</div>}
                  {!plan.canSync && plan.message && <div className="inline-error">{plan.message}</div>}
                  {canCapture && <div className="queue-actions">
                    {plan.reason === 'legacy-unassigned' && item.projectId === projectId && (
                      <button onClick={() => claimQueueItem(item.id)}>归属到当前账号</button>
                    )}
                  </div>}
                </article>
              )}
            })}/>}

        {tab==='recent'&&<MobileUploadRecordsLive key={`${user.id}:${projectId}`} token={token} userId={user.id} projectId={projectId} project={currentProject?.name||''} workpoints={leaves} online={online} canCapture={canCapture} onBack={()=>setTab('profile')} onCapture={()=>setTab('capture')} onDiary={openDiary} onIssue={id=>{setIssueId(id);setTab('issues')}}/>}
        {tab === 'daily' && <MobileDailyLog key={`${user.id}:${projectId}:${diaryEntry?.key || 'default'}`} token={token} user={user} projectId={projectId} online={online} workpoints={leaves} images={recent}
          onBusyChange={setBusinessBusy} onCapture={entry => {setCaptureMode('photo');if(files.length || remark.trim()){showMessage('info','请先处理已有采集草稿，再补充日报资料。');setTab('capture');return}let time: string;try{time=diaryCaptureLocalTime(entry.date)}catch{showMessage('error','请先核对有效的施工日期。');return}setCaptureIssueId(null);setCaptureSource({kind:'daily',title:`${entry.date} 工程日报`,requirement:'拍清本日报对应施工部位和关键工序，上传后核对引用。',entry});pickCandidate(entry.workpointId);setCaptureTime(time);setTab('capture')}} initial={diaryEntry?.ownerId === user.id && diaryEntry.projectId === projectId ? diaryEntry : undefined} />}
      </main>

      {tab!=='scene'&&<MobileBottomNav tab={tab === 'circle' || tab === 'home' || tab === 'issues' || tab === 'profile' ? tab : (tab==='upload-settings'||tab==='queue'||tab==='drafts'||tab==='recent'||tab==='records'||tab==='team'||tab==='device'||tab==='notification-settings'||tab==='help'||tab==='messages')?'profile':'capture'} onTab={next => {if(next==='capture')setCaptureMode('photo');if(next==='circle')setCircleMine(false);if(next==='capture'&&!files.length){setCaptureSource(undefined);setCaptureIssueId(null)}if (next === 'issues') setIssueId(null); setTab(next)}} canCapture={canCapture} disabled={sceneBusy || logoutBusy || (businessBusy && tab === 'issues') || uploading || syncing} />}
      {sheet === 'reminders' && <MobileSheet title="办理提醒" onClose={() => setSheet(null)}><p>待办首页按当前项目与账号权限读取。上传影像与提交办理是两个步骤。</p><button className="mw-record-row" onClick={() => {setSheet(null); setTab('home'); setRevision(value => value+1)}}>查看当前待办</button><button className="mw-record-row" onClick={() => {setSheet(null); setTab('queue')}}>检查本机待上传</button></MobileSheet>}
      {sheet==='voice'&&<VoiceInput scene label="语音记录现场" disabled={!canCapture} maxLength={Math.max(0,2000-remark.length-(remark?1:0))} onClose={()=>setSheet(null)} onConfirm={text=>{setRemark(current=>current?`${current}\n${text}`:text);setSheet(null);setTab('capture')}}/>}

      {previewId && <MobileSheet title="影像预览" onClose={() => setPreviewId(null)}><ProtectedMobileImage token={token} id={previewId} /></MobileSheet>}

      {captureResult && <MobileSheet title="影像上传结果" onClose={() => setCaptureResult(null)}><p>已上传 {captureResult.images.length} 个文件，原事项尚未提交。</p><button className="primary-button" onClick={() => {const result=captureResult;setCaptureResult(null);if(result.source?.kind==='issue'){setIssueId(result.source.id||null);setTab('issues')}else if(result.source?.kind==='daily'&&result.source.entry)openDiary({...result.source.entry,imageIds:[...new Set([...result.source.entry.imageIds,...result.images.map(image=>image.id)])]});else {setCaptureSource(undefined);setTab('capture')}}}>{captureResult.source?.kind==='issue'?'返回原事项核对':captureResult.source?.kind==='daily'?'返回原日报核对引用':'继续采集'}</button><button className="secondary-button" onClick={() => {const images=captureResult.images;setCaptureResult(null);openDiary({workpointId:images[0]?.workpoint_id||'',date:(images[0]?.capture_time||images[0]?.created_at||'').slice(0,10),imageIds:images.map(image=>image.id)})}}>引用到日报</button></MobileSheet>}
      {pickerOpen && (
        <div className="picker-layer" role="dialog" aria-modal="true" aria-label="选择分项">
          <div className="picker-panel">
            <div className="picker-header"><div><h2>选择分项</h2><p>与网页端一致，按清单树逐级定位</p></div><button onClick={() => setPickerOpen(false)}>关闭</button></div>
            <div className="cascade-picker">
              {!!candidates.length && <div className="candidate-chips"><span>最近可填部位</span>{candidates.slice(0,8).map(item=><button className="candidate-chip" key={item.workpoint_id} onClick={()=>pickCandidate(item.workpoint_id)}>{item.name||item.code||'填报分项'}</button>)}</div>}
              {!selectionLevels[0]?.length && (leaves.length ? <label>填报分项<select aria-label="填报分项" value={workpointId} onChange={event => pickCandidate(event.target.value)}><option value="">请选择</option>{leaves.map(point => <option key={point.id} value={point.id}>{point.path}</option>)}</select></label> : <div className="empty-state">当前项目没有可选清单树</div>)}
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

const DemoApp = lazy(() => import('./MobileDemoApp'))
export default function MobileEntry() {
 return new URLSearchParams(window.location.search).get('mode') === 'demo' ? <Suspense fallback={<p>正在加载手机预览…</p>}><DemoApp /></Suspense> : <MobileApp />
}
