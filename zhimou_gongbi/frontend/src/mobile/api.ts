import type { LocationData, MobileDailyLogRecord, MobileWorkTask, Project, QueuedUpload, SiteImage, UserBrief, WorkpointNode } from './types'
import { fileIdempotencyKey } from './queuePolicy'
import type { Issue, IssueHistory, IssueTransition } from '../api/issues'

interface Envelope<T> {
  code: number
  message: string
  data: T
}

export class ApiError extends Error {
  status: number

  constructor(message: string, status = 0) {
    super(message)
    this.status = status
  }
}

const API_BASE = '/api/v1'

async function request<T>(path: string, options: RequestInit = {}, token?: string): Promise<T> {
  const headers = new Headers(options.headers)
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (options.body && !(options.body instanceof FormData)) headers.set('Content-Type', 'application/json')

  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, { ...options, headers })
  } catch {
    throw new ApiError('网络不可用，已保留现场数据', 0)
  }

  let body: Envelope<T> | null = null
  try {
    body = await response.json()
  } catch {
    // 交由统一错误分支处理。
  }
  if (!response.ok || !body || body.code !== 200) {
    throw new ApiError(body?.message || `请求失败 (${response.status})`, response.status)
  }
  return body.data
}

export async function login(username: string, password: string) {
  return request<{ access_token: string; user: UserBrief }>('/auth/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  })
}

export const getProjects = (token: string) => request<Project[]>('/projects?status=active', {}, token)

export const getWorkpointTree = (token: string, projectId: string) =>
  request<WorkpointNode[]>(`/workpoints/tree?project_id=${encodeURIComponent(projectId)}`, {}, token)

export const getRecentImages = (token: string, projectId: string, uploaderId: string) =>
  request<{ items: SiteImage[] }>(
    `/images?project_id=${encodeURIComponent(projectId)}&uploader_id=${encodeURIComponent(uploaderId)}&page_size=20`,
    {},
    token,
  ).then((data) => data.items)

export const getUploadedImage = (token: string, id: string) => request<SiteImage>(`/images/${encodeURIComponent(id)}`, {}, token)
export async function getMobileIssueTodos(token: string, projectId: string) {
  const items: Issue[] = [], seen = new Set<string>()
  let scope = 'none', scopeNote = ''
  for (let page = 1; ; page++) {
    const data = await request<{items: Issue[]; total: number; scope: string; scope_note: string}>(`/issues/my-todo?project_id=${encodeURIComponent(projectId)}&page=${page}&page_size=100`, {}, token)
    if (!Array.isArray(data.items) || !Number.isInteger(data.total) || data.total < 0) throw new ApiError('待办返回不完整，请刷新后再办理')
    scope = data.scope; scopeNote = data.scope_note
    for (const item of data.items) {
      if (item.project_id !== projectId || seen.has(item.id)) throw new ApiError('待办归属或分页结果异常，请刷新后再办理')
      seen.add(item.id); items.push(item)
    }
    if (items.length >= data.total) return {items, scope, scopeNote}
    if (!data.items.length) throw new ApiError('待办列表不完整，请刷新后再办理')
  }
}
export const getMobileIssues = (token: string, projectId: string) => request<Issue[]>(`/issues?project_id=${encodeURIComponent(projectId)}`, {}, token)
export const getMobileIssue = (token: string, id: string) => request<Issue>(`/issues/${encodeURIComponent(id)}`, {}, token)
export const getMobileIssueHistory = (token: string, id: string) => request<IssueHistory[]>(`/issues/${encodeURIComponent(id)}/history`, {}, token)
export const transitionMobileIssue = (token: string, id: string, data: IssueTransition) => request<Issue>(`/issues/${encodeURIComponent(id)}/transition`, {method: 'POST', body: JSON.stringify(data)}, token)
export async function getMobileImageUrl(token: string, id: string) {
  const response = await fetch(`${API_BASE}/images/${encodeURIComponent(id)}/file`, {headers: {Authorization: `Bearer ${token}`}})
  if (!response.ok) throw new ApiError('影像无法读取，请重试', response.status)
  return URL.createObjectURL(await response.blob())
}
export const getMobileTasks = (token: string, projectId: string, workpointId: string) =>
  request<{ items: MobileWorkTask[] }>(`/ledger/tasks?project_id=${encodeURIComponent(projectId)}&workpoint_id=${encodeURIComponent(workpointId)}&include_closed=true`, {}, token).then(data => data.items || [])
export async function getMobileDailyLogs(token: string, projectId: string, workpointId?: string, date?: string) {
  const records: MobileDailyLogRecord[] = [], seen = new Set<string>()
  for (let page = 1; ; page += 1) {
    const data = await request<{ items: MobileDailyLogRecord[]; total?: number }>(`/daily-logs?project_id=${encodeURIComponent(projectId)}&page_size=100&page=${page}&sort=date${workpointId ? `&workpoint_id=${encodeURIComponent(workpointId)}` : ''}`, {}, token)
    const items = data.items || [], fresh = items.filter(item => !seen.has(item.id))
    if (items.length && !fresh.length) throw new ApiError('日报列表分页未推进，无法核实原草稿，请稍后重试')
    for (const item of fresh) { seen.add(item.id); if (!date || item.date === date) records.push(item) }
    // sort=date 为日期倒序，越过所选日期后无需继续读更早记录。
    if (date && items.some(item => item.date < date)) return records
    if (typeof data.total === 'number' && Number.isFinite(data.total)) {
      if (seen.size >= data.total) return records
      if (!items.length) throw new ApiError('日报列表不完整，无法核实原草稿，请稍后重试')
    } else if (items.length < 100) return records
  }
}
export const getMobileDailyLog = (token: string, id: string) => request<MobileDailyLogRecord>(`/daily-logs/${encodeURIComponent(id)}`, {}, token)
export const createMobileDailyLog = (token: string, data: Record<string, unknown>) => request<MobileDailyLogRecord>('/daily-logs', { method: 'POST', body: JSON.stringify(data) }, token)
export const updateMobileDailyLog = (token: string, id: string, data: Record<string, unknown>) => request<MobileDailyLogRecord>(`/daily-logs/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify(data) }, token)
export const bindMobileImages = (token: string, id: string, imageIds: string[]) => request<unknown>(`/daily-logs/${encodeURIComponent(id)}/bind-images`, { method: 'POST', body: JSON.stringify({ image_ids: imageIds }) }, token)
export const getMobileReadiness = (token: string, id: string) => request<{ ready: boolean; missing: string[]; ledger_ready?: boolean; ledger_missing?: string[] }>(`/daily-logs/${encodeURIComponent(id)}/readiness`, {}, token)
export const submitMobileDailyLog = (token: string, id: string) => request<MobileDailyLogRecord>(`/daily-logs/${encodeURIComponent(id)}/submit`, { method: 'POST' }, token)

/** 今日待填分项候选 —— 把「几百项里检索」变成「一键确认」（阶段 1C，候选失败静默降级） */
export interface ReportCandidate {
  workpoint_id: string
  name: string | null
  code: string | null
  quantity_unit: string | null
  source_label: string
  filled_today: boolean
  reported_yesterday: boolean
}

export const getReportCandidates = (token: string, projectId: string, date: string) =>
  request<{ candidates: ReportCandidate[] }>(
    `/daily-logs/report-candidates?project_id=${encodeURIComponent(projectId)}&date=${encodeURIComponent(date)}`,
    {},
    token,
  ).then((data) => data.candidates || [])


interface UploadMetadata {
  projectId: string
  workpointId: string
  captureTime: string
  remark: string
  location: LocationData | null
  /** 幂等键：同一次采集任务重试必须复用同一个键，服务端据此不产生重复影像记录 */
  idempotencyKey?: string
}

export async function uploadFiles(token: string, files: File[], metadata: UploadMetadata): Promise<SiteImage[]> {
  const form = new FormData()
  form.append('project_id', metadata.projectId)
  form.append('workpoint_id', metadata.workpointId)
  form.append('capture_method', 'phone')
  if (metadata.captureTime) form.append('capture_time', metadata.captureTime)
  if (metadata.remark.trim()) form.append('remark', metadata.remark.trim())
  if (metadata.idempotencyKey) form.append('idempotency_key', metadata.idempotencyKey)
  if (metadata.location) {
    form.append('latitude', String(metadata.location.latitude))
    form.append('longitude', String(metadata.location.longitude))
    if (metadata.location.accuracy !== null) form.append('location_accuracy', String(metadata.location.accuracy))
  }
  files.forEach((file) => form.append('files', file, file.name))
  return request<SiteImage[]>('/images/upload', { method: 'POST', body: form }, token)
}

/**
 * 续传一批待传数据：**逐个文件上传**，每个文件用自己的稳定幂等键。
 * 逐文件而不是整批，是因为 `idempotency_key` 在服务端是每次上传任务一个键：
 * 整批共用一个键时，重试只会上传第一个文件（其余被当成重复跳过），
 * 也不会多产生重复记录 —— 结果是"显示同步成功但只进了一张"。
 */
export async function uploadQueued(
  token: string,
  item: QueuedUpload,
  idempotencyKeys: string[],
  onProgress?: (progress:{index:number;image:SiteImage}[])=>Promise<unknown>,
): Promise<SiteImage[]> {
  const progress=[...(item.confirmedFiles||[])]
  if(progress.some((entry,i)=>!Number.isInteger(entry.index)||entry.index<0||entry.index>=item.files.length||entry.image.project_id!==item.projectId||entry.image.workpoint_id!==item.workpointId||progress.slice(0,i).some(previous=>previous.index===entry.index))) throw new ApiError('上传进度归属异常，请核对原记录')
  const uploaded: SiteImage[] = progress.map(entry=>entry.image)
  for (let index = 0; index < item.files.length; index += 1) {
    if(progress.some(entry=>entry.index===index)) continue
    const queued = item.files[index]
    const file = new File([queued.blob], queued.name, {
      type: queued.type,
      lastModified: queued.lastModified,
    })
    const result = await uploadFiles(token, [file], {
      projectId: item.projectId,
      workpointId: item.workpointId,
      captureTime: item.captureTime,
      remark: item.remark,
      location: item.location,
      idempotencyKey: idempotencyKeys[index] || fileIdempotencyKey(item, index),
    })
    if(result.length!==1||result[0].project_id!==item.projectId||result[0].workpoint_id!==item.workpointId) throw new ApiError('上传结果未完整确认，请按原记录重试',0)
    uploaded.push(...result)
    progress.push({index,image:result[0]})
    await onProgress?.(progress)
  }
  return uploaded
}
