/** 现场助手 API（fetch + Bearer；网络失败与业务失败区分，便于离线重放） */
export class SiteApiError extends Error {
  status: number
  data: any
  offline: boolean
  constructor(message: string, status = 0, data: any = null) {
    super(message)
    this.status = status
    this.data = data
    this.offline = status === 0
  }
}

async function request<T>(path: string, token: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers)
  headers.set('Authorization', `Bearer ${token}`)
  if (options.body && !(options.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  let res: Response
  try {
    res = await fetch(`/api/v1${path}`, { ...options, headers })
  } catch {
    throw new SiteApiError('网络不可用，已保留在本机', 0)
  }
  let body: any = null
  try { body = await res.json() } catch { /* empty */ }
  if (!res.ok || !body || body.code !== 200) throw new SiteApiError(body?.message || `请求失败(${res.status})`, res.status, body?.data)
  return body.data as T
}

export const siteApi = {
  login: async (username: string, password: string) => {
    let res: Response
    try {
      res = await fetch('/api/v1/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username, password }) })
    } catch { throw new SiteApiError('网络不可用', 0) }
    const body = await res.json().catch(() => null)
    if (!res.ok || !body || body.code !== 200) throw new SiteApiError(body?.message || '登录失败', res.status)
    return body.data as { access_token: string; user: { id: string; username: string; full_name: string; role: string; workbench_role?: string | null } }
  },
  /** 开发期角色快捷登录：后端未开启时 404，返回空列表 */
  devAccounts: async () => {
    try {
      const res = await fetch('/api/v1/auth/dev-accounts')
      const body = await res.json().catch(() => null)
      return res.ok && body?.code === 200 ? (body.data as { username: string; full_name: string; workbench_role: string | null; workbench_label: string; projects: string[] }[]) : []
    } catch { return [] }
  },
  devLogin: async (username: string) => {
    let res: Response
    try {
      res = await fetch('/api/v1/auth/dev-login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username }) })
    } catch { throw new SiteApiError('网络不可用', 0) }
    const body = await res.json().catch(() => null)
    if (!res.ok || !body || body.code !== 200) throw new SiteApiError(body?.message || '登录失败', res.status)
    return body.data as { access_token: string; user: { id: string; username: string; full_name: string; role: string; workbench_role?: string | null } }
  },
  projects: (t: string) => request<any[]>('/projects?status=active', t),
  uploadPhoto: (t: string, projectId: string, file: Blob, name: string, key: string) => {
    const form = new FormData()
    form.append('project_id', projectId)
    form.append('capture_method', 'phone')
    form.append('capture_time', new Date().toISOString())
    form.append('idempotency_key', key)
    form.append('files', file, name)
    return request<{ id: string }[]>('/images/upload', t, { method: 'POST', body: form }).then((r) => r[0])
  },
  analyze: (t: string, body: Record<string, unknown>) => request<any>('/siteloop/capture/drafts', t, { method: 'POST', body: JSON.stringify(body) }),
  submit: (t: string, draftId: string, body: Record<string, unknown>) => request<any>(`/siteloop/capture/drafts/${draftId}/submit`, t, { method: 'POST', body: JSON.stringify(body) }),
  oneShot: (t: string, body: Record<string, unknown>) => request<any>('/siteloop/capture/submit', t, { method: 'POST', body: JSON.stringify(body) }),
  fieldBoard: (t: string, projectId: string) => request<any>(`/siteloop/workbench?project_id=${projectId}&view=field`, t),
  myDrafts: (t: string, projectId: string) => request<any[]>(`/siteloop/capture/drafts?project_id=${projectId}`, t),
  log: (t: string, id: string) => request<any>(`/daily-logs/${id}`, t),
  myImages: (t: string, projectId: string, userId: string) => request<{ items: any[] }>(`/images?project_id=${projectId}&uploader_id=${userId}&page_size=12`, t).then((r) => r.items),
  runSafety: (t: string, projectId: string, imageId: string) => request<any>('/siteloop/agents/safety/run', t, { method: 'POST', body: JSON.stringify({ project_id: projectId, image_id: imageId }) }),
  suggestions: (t: string, projectId: string, subjectId: string) => request<any[]>(`/siteloop/agents/suggestions?project_id=${projectId}&subject_id=${subjectId}&status=all`, t),
  createIssue: (t: string, body: Record<string, unknown>) => request<any>('/issues', t, { method: 'POST', body: JSON.stringify(body) }),
  myIssues: (t: string, projectId: string) => request<any[]>(`/issues?project_id=${projectId}`, t),
  transition: (t: string, id: string, body: Record<string, unknown>) => request<any>(`/issues/${id}/transition`, t, { method: 'POST', body: JSON.stringify(body) }),
  imageBlobUrl: async (t: string, id: string) => {
    const res = await fetch(`/api/v1/images/${id}/thumbnail`, { headers: { Authorization: `Bearer ${t}` } })
    if (!res.ok) throw new Error('图片不可用')
    return URL.createObjectURL(await res.blob())
  },
}
