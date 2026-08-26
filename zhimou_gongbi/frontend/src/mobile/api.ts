import type { LocationData, Project, QueuedUpload, SiteImage, UserBrief, WorkpointNode } from './types'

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
const UPLOAD_ID_PREFIX = 'zhimou:mobile:upload-id:'
const volatileUploadIds = new Map<string, string>()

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

function newUploadId() {
  return typeof crypto.randomUUID === 'function'
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}-${Math.random().toString(16).slice(2)}`
}

function hashFingerprint(value: string) {
  let first = 0x811c9dc5
  let second = 0x9e3779b9
  for (let index = 0; index < value.length; index += 1) {
    const code = value.charCodeAt(index)
    first = Math.imul(first ^ code, 0x01000193)
    second = Math.imul(second ^ code, 0x85ebca6b)
  }
  return `${(first >>> 0).toString(16).padStart(8, '0')}${(second >>> 0).toString(16).padStart(8, '0')}`
}

interface UploadMetadata {
  projectId: string
  workpointId: string
  captureTime: string
  remark: string
  location: LocationData | null
}

function uploadFingerprint(files: File[], metadata: UploadMetadata) {
  return hashFingerprint(JSON.stringify({
    projectId: metadata.projectId,
    workpointId: metadata.workpointId,
    captureTime: metadata.captureTime,
    remark: metadata.remark.trim(),
    location: metadata.location,
    files: files.map((file) => [file.name, file.size, file.type, file.lastModified]),
  }))
}

function getClientUploadId(fingerprint: string) {
  const key = `${UPLOAD_ID_PREFIX}${fingerprint}`
  try {
    const stored = localStorage.getItem(key)
    if (stored) return stored
    const created = newUploadId()
    localStorage.setItem(key, created)
    return created
  } catch {
    const stored = volatileUploadIds.get(fingerprint)
    if (stored) return stored
    const created = newUploadId()
    volatileUploadIds.set(fingerprint, created)
    return created
  }
}

function forgetClientUploadId(fingerprint: string, uploadId: string) {
  const key = `${UPLOAD_ID_PREFIX}${fingerprint}`
  try {
    if (localStorage.getItem(key) === uploadId) localStorage.removeItem(key)
  } catch {
    // localStorage 在隐私模式等环境不可用时由内存映射兜底。
  }
  if (volatileUploadIds.get(fingerprint) === uploadId) volatileUploadIds.delete(fingerprint)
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

export async function uploadFiles(token: string, files: File[], metadata: UploadMetadata): Promise<SiteImage[]> {
  const fingerprint = uploadFingerprint(files, metadata)
  const clientUploadId = getClientUploadId(fingerprint)
  const form = new FormData()
  form.append('project_id', metadata.projectId)
  form.append('workpoint_id', metadata.workpointId)
  form.append('capture_method', 'phone')
  form.append('client_upload_id', clientUploadId)
  if (metadata.captureTime) form.append('capture_time', metadata.captureTime)
  if (metadata.remark.trim()) form.append('remark', metadata.remark.trim())
  if (metadata.location) {
    form.append('latitude', String(metadata.location.latitude))
    form.append('longitude', String(metadata.location.longitude))
    if (metadata.location.accuracy !== null) form.append('location_accuracy', String(metadata.location.accuracy))
  }
  files.forEach((file) => form.append('files', file, file.name))

  try {
    const uploaded = await request<SiteImage[]>('/images/upload', { method: 'POST', body: form }, token)
    forgetClientUploadId(fingerprint, clientUploadId)
    return uploaded
  } catch (error) {
    if (error instanceof ApiError && error.status >= 400 && error.status < 500 && error.status !== 408) {
      forgetClientUploadId(fingerprint, clientUploadId)
    }
    throw error
  }
}

export function uploadQueued(token: string, item: QueuedUpload) {
  const files = item.files.map((file) => new File([file.blob], file.name, {
    type: file.type,
    lastModified: file.lastModified,
  }))
  return uploadFiles(token, files, {
    projectId: item.projectId,
    workpointId: item.workpointId,
    captureTime: item.captureTime,
    remark: item.remark,
    location: item.location,
  })
}
