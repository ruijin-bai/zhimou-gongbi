import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  ApiError,
  getProjects,
  getRecentImages,
  getWorkpointTree,
  login,
  uploadFiles,
  uploadQueued,
} from './api'
import { offlineQueue } from './offlineQueue'
import { NODE_TYPE_LABELS } from '../types'
import type {
  LocationData,
  Project,
  QueuedUpload,
  SiteImage,
  UserBrief,
  WorkpointLeaf,
  WorkpointNode,
} from './types'

type Tab = 'capture' | 'queue' | 'recent'

interface SelectedFile {
  id: string
  file: File
  previewUrl: string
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
  const [projects, setProjects] = useState<Project[]>(() => readJson<Project[]>(PROJECT_CACHE_KEY, []))
  const [projectId, setProjectId] = useState(() => localStorage.getItem(PROJECT_KEY) || '')
  const [workpoints, setWorkpoints] = useState<WorkpointNode[]>([])
  const [selectedPath, setSelectedPath] = useState<string[]>([])
  const [workpointId, setWorkpointId] = useState('')
  const [pickerOpen, setPickerOpen] = useState(false)
  const [files, setFiles] = useState<SelectedFile[]>([])
  const [captureTime, setCaptureTime] = useState(() => localDateTimeValue())
  const [remark, setRemark] = useState('')
  const [location, setLocation] = useState<LocationData | null>(null)
  const [locating, setLocating] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [queue, setQueue] = useState<QueuedUpload[]>([])
  const [syncing, setSyncing] = useState(false)
  const [recent, setRecent] = useState<SiteImage[]>([])
  const [tab, setTab] = useState<Tab>('capture')
  const [online, setOnline] = useState(navigator.onLine)
  const [message, setMessage] = useState<{ type: 'success' | 'error' | 'info'; text: string } | null>(null)
  const [loadingWorkspace, setLoadingWorkspace] = useState(false)
  const [installPrompt, setInstallPrompt] = useState<InstallPromptEvent | null>(null)
  const cameraInput = useRef<HTMLInputElement>(null)
  const galleryInput = useRef<HTMLInputElement>(null)
  const latestFiles = useRef<SelectedFile[]>([])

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
    try {
      setRecent(await getRecentImages(token, projectId, user.id))
    } catch (err) {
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
    latestFiles.current = files
  }, [files])

  useEffect(() => () => latestFiles.current.forEach((item) => URL.revokeObjectURL(item.previewUrl)), [])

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
        if (err instanceof ApiError && err.status === 401) logout()
        else if (!projects.length) showMessage('error', err instanceof Error ? err.message : '项目加载失败')
      })
      .finally(() => { if (!cancelled) setLoadingWorkspace(false) })
    return () => { cancelled = true }
  }, [token]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!token || !projectId) return
    localStorage.setItem(PROJECT_KEY, projectId)
    setSelectedPath([])
    setWorkpointId('')
    const cacheKey = `zhimou:mobile:workpoints:${projectId}`
    const cached = readJson<WorkpointNode[]>(cacheKey, [])
    setWorkpoints(cached)
    getWorkpointTree(token, projectId)
      .then((items) => {
        setWorkpoints(items)
        localStorage.setItem(cacheKey, JSON.stringify(items))
      })
      .catch((err) => {
        if (err instanceof ApiError && err.status === 401) logout()
        else if (!cached.length) showMessage('error', err instanceof Error ? err.message : '分部分项加载失败')
      })
  }, [logout, projectId, token])

  useEffect(() => { refreshRecent() }, [refreshRecent])

  const handleLogin = (nextToken: string, nextUser: UserBrief) => {
    localStorage.setItem(TOKEN_KEY, nextToken)
    localStorage.setItem(USER_KEY, JSON.stringify(nextUser))
    setToken(nextToken)
    setUser(nextUser)
  }

  const selectAtLevel = (levelIndex: number, nodeId: string) => {
    const options = selectionLevels[levelIndex] || []
    const selected = options.find((item) => item.id === nodeId) || null
    const nextPath = selected
      ? [...selectedPath.slice(0, levelIndex), selected.id]
      : selectedPath.slice(0, levelIndex)
    setSelectedPath(nextPath)
    setWorkpointId(selected && !(selected.children || []).length ? selected.id : '')
  }

  const addFiles = (incoming: FileList | null) => {
    if (!incoming) return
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
    setFiles((current) => [...current, ...accepted].slice(0, 30))
    if (rejection) showMessage('error', rejection)
  }

  const removeFile = (id: string) => {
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

  const makeQueueItem = (): QueuedUpload => ({
    id: makeId(),
    createdAt: new Date().toISOString(),
    projectId,
    projectName: currentProject?.name || '未命名项目',
    workpointId,
    workpointPath: selectedWorkpoint?.path || '',
    captureTime: isoFromLocal(captureTime),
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
  })

  const saveOffline = async (item: QueuedUpload, reason: string) => {
    await offlineQueue.put(item)
    await refreshQueue()
    clearForm()
    setTab('queue')
    showMessage('info', reason)
  }

  const submitCapture = async () => {
    if (!projectId || !workpointId || !files.length) return
    const item = makeQueueItem()
    if (!online) {
      try {
        await saveOffline(item, '当前离线，影像已保存到本机待传队列')
      } catch (err) {
        showMessage('error', err instanceof Error ? err.message : '本机暂存失败')
      }
      return
    }

    setUploading(true)
    try {
      await uploadFiles(token, files.map((entry) => entry.file), {
        projectId,
        workpointId,
        captureTime: item.captureTime,
        remark,
        location,
      })
      const count = files.length
      clearForm()
      showMessage('success', `${count} 个现场文件已进入影像库`)
      refreshRecent()
    } catch (err) {
      if (err instanceof ApiError && [0, 408, 502, 503, 504].includes(err.status)) {
        try {
          await saveOffline(item, '网络中断，影像已转入本机待传队列')
        } catch (queueError) {
          showMessage('error', queueError instanceof Error ? queueError.message : '上传和本机暂存均失败')
        }
      } else if (err instanceof ApiError && err.status === 401) {
        logout()
      } else {
        showMessage('error', err instanceof Error ? err.message : '上传失败')
      }
    } finally {
      setUploading(false)
    }
  }

  const syncQueue = useCallback(async () => {
    if (!token || !online || syncing) return
    setSyncing(true)
    let successCount = 0
    try {
      const items = await offlineQueue.list()
      for (const item of items.sort((a, b) => a.createdAt.localeCompare(b.createdAt))) {
        try {
          await uploadQueued(token, item)
          await offlineQueue.remove(item.id)
          successCount += 1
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
  }, [logout, online, refreshQueue, refreshRecent, syncing, token])

  useEffect(() => {
    if (online && queue.length && token) syncQueue()
  }, [online, queue.length, token]) // eslint-disable-line react-hooks/exhaustive-deps

  const deleteQueueItem = async (id: string) => {
    await offlineQueue.remove(id)
    await refreshQueue()
    showMessage('info', '已移除该批本机待传数据')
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
          <select value={projectId} onChange={(event) => setProjectId(event.target.value)} disabled={loadingWorkspace}>
            {!projects.length && <option value="">暂无可用项目</option>}
            {projects.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}
          </select>
        </label>
        <button className="text-button" onClick={logout}>{user.full_name || user.username} · 退出</button>
      </div>

      {installPrompt && (
        <button className="install-bar" onClick={install}>安装到手机桌面，获得更稳定的采集体验</button>
      )}

      {message && <div className={`toast ${message.type}`}>{message.text}</div>}

      <main className="app-content">
        {tab === 'capture' && (
          <div className="capture-page">
            <section className="form-section">
              <div className="section-heading"><span>1</span><div><h2>定位施工任务</h2><p>影像必须挂到最终分部分项</p></div></div>
              <button className={`field-button ${selectedWorkpoint ? 'selected' : ''}`} onClick={() => setPickerOpen(true)} disabled={!projectId}>
                <span>{selectedWorkpoint ? selectedWorkpoint.path : '选择分部分项'}</span>
                <b>{selectedWorkpoint ? '已定位' : leaves.length ? '逐级选择' : '未加载'}</b>
              </button>
            </section>

            <section className="form-section">
              <div className="section-heading"><span>2</span><div><h2>采集现场影像</h2><p>支持照片、相册多选和短视频</p></div></div>
              <div className="capture-actions">
                <button className="primary-button" onClick={() => cameraInput.current?.click()}>打开相机</button>
                <button className="secondary-button" onClick={() => galleryInput.current?.click()}>从相册选择</button>
              </div>
              <input ref={cameraInput} className="hidden-input" type="file" accept="image/*" capture="environment" onChange={(event) => { addFiles(event.target.files); event.target.value = '' }} />
              <input ref={galleryInput} className="hidden-input" type="file" accept="image/*,video/mp4,video/quicktime" multiple onChange={(event) => { addFiles(event.target.files); event.target.value = '' }} />
              {!files.length ? (
                <div className="empty-file-box">尚未选择现场文件</div>
              ) : (
                <div className="preview-grid">
                  {files.map((entry, index) => (
                    <div className="preview-item" key={entry.id}>
                      {entry.file.type.startsWith('image/')
                        ? <img src={entry.previewUrl} alt={`待上传 ${index + 1}`} />
                        : <video src={entry.previewUrl} muted />}
                      <div className="preview-meta"><span>{index + 1}</span><button onClick={() => removeFile(entry.id)}>移除</button></div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="form-section">
              <div className="section-heading"><span>3</span><div><h2>补充现场信息</h2><p>数据随影像一并归档</p></div></div>
              <label>
                采集时间
                <input type="datetime-local" value={captureTime} onChange={(event) => setCaptureTime(event.target.value)} />
              </label>
              <label>
                现场备注
                <textarea value={remark} maxLength={2000} onChange={(event) => setRemark(event.target.value)} placeholder="施工内容、关键工序、异常情况等（选填）" rows={3} />
              </label>
              <div className="location-row">
                <button className="secondary-button" onClick={locate} disabled={locating}>{locating ? '定位中…' : location ? '重新定位' : '记录 GPS 位置'}</button>
                <span>{location ? `${location.latitude.toFixed(5)}, ${location.longitude.toFixed(5)}${location.accuracy ? `（±${Math.round(location.accuracy)}m）` : ''}` : '未记录位置'}</span>
              </div>
            </section>

            <div className="submit-dock">
              <div><b>{files.length}</b> 个文件<span>{online ? '在线上传' : '离线暂存'}</span></div>
              <button className="primary-button" onClick={submitCapture} disabled={uploading || !workpointId || !files.length}>
                {uploading ? '上传中…' : online ? '提交到影像库' : '保存到待传队列'}
              </button>
            </div>
          </div>
        )}

        {tab === 'queue' && (
          <section className="list-page">
            <div className="page-title"><div><h2>待上传</h2><p>影像文件保存在本机浏览器中</p></div><button className="primary-button compact" onClick={syncQueue} disabled={!online || syncing || !queue.length}>{syncing ? '续传中…' : '全部续传'}</button></div>
            {!queue.length ? <div className="empty-state">没有待上传的现场数据</div> : queue.map((item) => (
              <article className="queue-card" key={item.id}>
                <div className="queue-card-head"><b>{item.files.length} 个文件</b><span className={item.status}>{item.status === 'failed' ? '需处理' : '等待上传'}</span></div>
                <p>{item.workpointPath}</p>
                <div className="meta-line">{formatTime(item.captureTime)} · {item.location ? '有定位' : '无定位'}</div>
                {item.error && <div className="inline-error">{item.error}</div>}
                <div className="queue-actions"><button onClick={() => deleteQueueItem(item.id)}>移除本机数据</button></div>
              </article>
            ))}
          </section>
        )}

        {tab === 'recent' && (
          <section className="list-page">
            <div className="page-title"><div><h2>我的最近上传</h2><p>当前项目最近 20 条影像记录</p></div><button className="secondary-button compact" onClick={refreshRecent} disabled={!online}>刷新</button></div>
            {!recent.length ? <div className="empty-state">暂无上传记录，或当前处于离线状态</div> : recent.map((image) => (
              <article className="recent-row" key={image.id}>
                <div className="file-type">{(image.original_filename?.split('.').pop() || '文件').toUpperCase()}</div>
                <div className="recent-main"><b>{image.original_filename || '现场影像'}</b><span>{formatTime(image.capture_time || image.created_at)} · {image.file_size || '大小未知'}</span></div>
                <span className={`recognition ${image.recognition_status}`}>{recognitionLabel(image.recognition_status)}</span>
              </article>
            ))}
          </section>
        )}
      </main>

      <nav className="bottom-nav" aria-label="采集端导航">
        <button className={tab === 'capture' ? 'active' : ''} onClick={() => setTab('capture')}><span>采集</span><small>拍照上传</small></button>
        <button className={tab === 'queue' ? 'active' : ''} onClick={() => setTab('queue')}><span>待上传{queue.length ? ` ${queue.length}` : ''}</span><small>弱网续传</small></button>
        <button className={tab === 'recent' ? 'active' : ''} onClick={() => setTab('recent')}><span>最近</span><small>上传记录</small></button>
      </nav>

      {pickerOpen && (
        <div className="picker-layer" role="dialog" aria-modal="true" aria-label="选择分部分项">
          <div className="picker-panel">
            <div className="picker-header"><div><h2>选择分部分项</h2><p>与网页端一致，按清单树逐级定位</p></div><button onClick={() => setPickerOpen(false)}>关闭</button></div>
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
