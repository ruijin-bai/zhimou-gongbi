/** 现场助手（手机）：快报 / 安全 / 待办 / 原照片采集。登录状态与原采集端共用。 */
import { useCallback, useEffect, useState } from 'react'
import MobileApp from '../MobileApp'
import QuickReport from './QuickReport'
import SafetySnap from './SafetySnap'
import { siteApi, SiteApiError } from './siteApi'
import { siteStore, type OutboxItem } from './siteStore'
import './site.css'

const TOKEN_KEY = 'zhimou:mobile:token'
const USER_KEY = 'zhimou:mobile:user'
const PROJECT_KEY = 'zhimou:mobile:project'

type Tab = 'report' | 'safety' | 'todo' | 'classic'

function readUser() {
  try { return JSON.parse(localStorage.getItem(USER_KEY) || 'null') } catch { return null }
}

function Login({ onLogin }: { onLogin: (t: string, u: any) => void }) {
  const [u, setU] = useState('')
  const [p, setP] = useState('')
  const [err, setErr] = useState('')
  const [dev, setDev] = useState<Awaited<ReturnType<typeof siteApi.devAccounts>>>([])
  useEffect(() => {
    // 现场角色排前面；后端未开启 DEV_QUICK_LOGIN 时为空，不显示
    const rank = (r: string | null) => ['field', 'safety', 'engineering', 'commercial', 'leader'].indexOf(r || '') >>> 0
    siteApi.devAccounts().then((rows) => setDev([...rows].sort((a, b) => rank(a.workbench_role) - rank(b.workbench_role) || a.username.localeCompare(b.username))))
  }, [])
  return (
    <div className="site-login">
      <h2>智眸·工笔 现场助手</h2>
      <p className="muted">说一句、拍一张，AI 帮你整理成报量与隐患记录</p>
      <input className="site-input" placeholder="账号" value={u} onChange={(e) => setU(e.target.value)} data-testid="m-user" />
      <input className="site-input" placeholder="密码" type="password" value={p} onChange={(e) => setP(e.target.value)} data-testid="m-pass" />
      <button className="site-btn primary big" data-testid="m-login" onClick={async () => {
        try { const r = await siteApi.login(u, p); onLogin(r.access_token, r.user) } catch (e) { setErr((e as Error).message) }
      }}>登录</button>
      {err && <p className="err">{err}</p>}
      {dev.length > 0 && <div className="dev-login" data-testid="m-dev-login">
        <div className="dev-login-title">开发环境 · 点角色直接进入</div>
        <div className="chips">
          {dev.map((a) => <button key={a.username} className="chip" data-testid={`m-dev-${a.username}`} onClick={async () => {
            try { const r = await siteApi.devLogin(a.username); onLogin(r.access_token, r.user) } catch (e) { setErr((e as Error).message) }
          }}>{a.full_name.replace(/^仿真·/, '')}</button>)}
        </div>
        <p className="muted small">仅仿真演示账号；正式部署关闭后不出现。</p>
      </div>}
    </div>
  )
}

function Todo({ token, projectId, outbox, onSync }: { token: string; projectId: string; outbox: OutboxItem[]; onSync: () => void }) {
  const [drafts, setDrafts] = useState<any[]>([])
  const [logs, setLogs] = useState<Record<string, any>>({})
  useEffect(() => {
    siteApi.myDrafts(token, projectId).then(async (rows) => {
      setDrafts(rows)
      const out: Record<string, any> = {}
      for (const d of rows.filter((x) => x.daily_log_id).slice(0, 10)) {
        try { out[d.daily_log_id] = await siteApi.log(token, d.daily_log_id) } catch { /* ignore */ }
      }
      setLogs(out)
    }).catch(() => undefined)
  }, [token, projectId])
  const label: Record<string, string> = { pending_review: '待审核', submitted: '已批准入账', returned: '被退回', draft: '草稿' }
  return (
    <div>
      <div className="site-card">
        <div className="site-title">离线待发（{outbox.length}）</div>
        {outbox.map((o) => <div key={o.clientDraftId} className="todo-row"><div>{o.text || '（照片）'}<div className="muted small">{o.lastError ? `上次失败：${o.lastError}` : '等待网络'}</div></div></div>)}
        {outbox.length > 0 && <button className="site-btn" onClick={onSync}>立即重试</button>}
        {outbox.length === 0 && <p className="muted">无</p>}
      </div>
      <div className="site-card">
        <div className="site-title">我的快报</div>
        {drafts.map((d) => {
          const log = d.daily_log_id ? logs[d.daily_log_id] : null
          return (
            <div key={d.id} className="todo-row" data-testid="m-my-draft">
              <div><b>{d.raw_text || '（照片）'}</b>
                <div className="muted small">{d.status === 'submitted' ? `日报：${label[log?.status] || '已提交'}` : d.status === 'draft' ? '草稿未提交' : '已作废'}
                  {d.confirmed ? `｜确认 ${d.confirmed.quantity} ${d.confirmed.unit}` : ''}{d.corrections?.length ? `｜修正AI ${d.corrections.length} 处` : ''}</div>
                {log?.status === 'returned' && <div className="warn small">退回原因请在电脑端日报中查看并修改</div>}
              </div>
            </div>
          )
        })}
        {drafts.length === 0 && <p className="muted">暂无</p>}
      </div>
    </div>
  )
}

export default function SiteApp() {
  const [token, setToken] = useState(() => localStorage.getItem(TOKEN_KEY) || '')
  const [user, setUser] = useState<any>(readUser)
  const [projects, setProjects] = useState<any[]>([])
  const [projectId, setProjectId] = useState(() => localStorage.getItem(PROJECT_KEY) || '')
  const [tab, setTab] = useState<Tab>('report')
  const [online, setOnline] = useState(navigator.onLine)
  const [outbox, setOutbox] = useState<OutboxItem[]>([])
  const [syncing, setSyncing] = useState(false)

  const logout = () => { localStorage.removeItem(TOKEN_KEY); localStorage.removeItem(USER_KEY); setToken(''); setUser(null) }
  useEffect(() => {
    const on = () => setOnline(true)
    const off = () => setOnline(false)
    window.addEventListener('online', on); window.addEventListener('offline', off)
    return () => { window.removeEventListener('online', on); window.removeEventListener('offline', off) }
  }, [])
  useEffect(() => {
    if (!token) return
    siteApi.projects(token).then((list) => {
      setProjects(list)
      if (!list.find((p) => p.id === projectId) && list[0]) { setProjectId(list[0].id); localStorage.setItem(PROJECT_KEY, list[0].id) }
    }).catch((e: SiteApiError) => { if (e.status === 401) logout() })
  }, [token])

  const refreshOutbox = useCallback(() => { if (user) siteStore.listOutbox(user.id).then(setOutbox).catch(() => undefined) }, [user?.id])
  useEffect(refreshOutbox, [refreshOutbox])

  const sync = useCallback(async () => {
    if (!token || !user || syncing) return
    setSyncing(true)
    try {
      for (const item of await siteStore.listOutbox(user.id)) {
        try {
          const photos = [...item.photos]
          for (let i = 0; i < photos.length; i += 1) {
            if (!photos[i].uploadedId) photos[i] = { ...photos[i], uploadedId: (await siteApi.uploadPhoto(token, item.projectId, photos[i].blob, photos[i].name, `${item.clientDraftId}-p${i}`)).id }
          }
          const imageIds = photos.map((p) => p.uploadedId).filter(Boolean)
          await siteApi.oneShot(token, { project_id: item.projectId, client_draft_id: item.clientDraftId, text: item.text, channel: item.channel,
            image_ids: imageIds, confirmed: { ...item.confirmed, image_ids: imageIds }, allow_duplicate: !!item.allowDuplicate, duplicate_reason: item.duplicateReason })
          await siteStore.removeOutbox(item.clientDraftId)
        } catch (e) {
          const err = e as SiteApiError
          if (err.offline) break
          await siteStore.putOutbox({ ...item, attempts: item.attempts + 1, lastError: err.message })
        }
      }
    } finally { setSyncing(false); refreshOutbox() }
  }, [token, user, syncing, refreshOutbox])
  useEffect(() => { if (online) sync() }, [online, token])

  if (!token || !user) return <Login onLogin={(t, u) => { localStorage.setItem(TOKEN_KEY, t); localStorage.setItem(USER_KEY, JSON.stringify(u)); setToken(t); setUser(u) }} />
  if (tab === 'classic') return (
    <div>
      <button className="site-back" onClick={() => setTab('report')}>← 返回现场助手</button>
      <MobileApp />
    </div>
  )
  const project = projects.find((p) => p.id === projectId)
  return (
    <div className="site-app">
      <header className="site-header">
        <div>
          <div className="site-brand">现场助手</div>
          <select className="site-project" value={projectId} data-testid="m-project" onChange={(e) => { setProjectId(e.target.value); localStorage.setItem(PROJECT_KEY, e.target.value) }}>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </div>
        <div className="site-status">
          <span className={online ? 'dot ok' : 'dot off'} />{online ? '在线' : '离线'}{outbox.length ? `｜待发${outbox.length}` : ''}
          <button className="site-link" onClick={logout}>退出</button>
        </div>
      </header>
      {project?.code?.endsWith('-SIM') && <div className="site-sim">仿真演示项目：数据为程序生成，不代表真实现场</div>}
      <main className="site-main">
        {projectId && tab === 'report' && <QuickReport key={projectId} token={token} userId={user.id} projectId={projectId} online={online} onQueued={refreshOutbox} />}
        {projectId && tab === 'safety' && <SafetySnap key={projectId} token={token} userId={user.id} projectId={projectId} />}
        {projectId && tab === 'todo' && <Todo token={token} projectId={projectId} outbox={outbox} onSync={sync} />}
        {!projectId && <div className="site-card">没有可用项目，请联系管理员授权。</div>}
      </main>
      <nav className="site-tabs">
        {([['report', '🎤', '快报'], ['safety', '🦺', '安全'], ['todo', '📋', '待办'], ['classic', '📷', '原采集']] as [Tab, string, string][]).map(([k, i, l]) => (
          <button key={k} className={tab === k ? 'on' : ''} data-testid={`m-tab-${k}`} onClick={() => setTab(k)}><span>{i}</span>{l}</button>
        ))}
      </nav>
    </div>
  )
}
