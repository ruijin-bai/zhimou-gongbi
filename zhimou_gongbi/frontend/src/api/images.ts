/** 影像 API — upload/list/detail/file */
import client from './client'
import { getLiveToken } from './client'
import { ImageFetchError } from '../utils/imageAvailability'
import type { SiteImage, ImageDetail, PaginatedResponse, UploaderBrief } from '../types'

export interface ImageListParams {
  page?: number
  page_size?: number
  project_id?: string
  workpoint_id?: string
  part_id?: string
  recognition_status?: string
  capture_method?: string
  uploader_id?: string
  start_date?: string
  end_date?: string
  /** 只返回未指定分项的影像（现场先拍照后填单） */
  unassigned?: boolean
}

export const imagesApi = {
  list: (params: ImageListParams = {}) =>
    client.get('/images', { params }) as Promise<{ code: number; data: PaginatedResponse<SiteImage> }>,

  upload: (files: File[], workpointId?: string, partId?: string, captureMethod?: string, projectId?: string, captureTime?: string) => {
    const formData = new FormData()
    if (workpointId) formData.append('workpoint_id', workpointId)
    if (partId) formData.append('part_id', partId)
    if (projectId) formData.append('project_id', projectId)
    if (captureMethod) formData.append('capture_method', captureMethod)
    // 拍摄时间：微信/截图等场景 EXIF 常被剥离，允许人工补填，保证影像按真实日期归档与日报绑定
    if (captureTime) formData.append('capture_time', captureTime)
    files.forEach((f) => formData.append('files', f))
    return client.post('/images/upload', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }) as Promise<{ code: number; data: SiteImage[] }>
  },

  /** 单张上传（阶段 5 影像专项）：逐张请求让部分失败不影响其它图片，支持单张重试。
   *  复用既有 /images/upload 端点（每次 1 张），后端零改动。 */
  uploadOne: (file: File, workpointId?: string, partId?: string, captureMethod?: string, projectId?: string, captureTime?: string, idempotencyKey?: string) => {
    const formData = new FormData()
    if (workpointId) formData.append('workpoint_id', workpointId)
    if (partId) formData.append('part_id', partId)
    if (projectId) formData.append('project_id', projectId)
    if (captureMethod) formData.append('capture_method', captureMethod)
    if (captureTime) formData.append('capture_time', captureTime)
    if (idempotencyKey) formData.append('idempotency_key', idempotencyKey)
    formData.append('files', file)
    return client.post('/images/upload', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }) as Promise<{ code: number; data: SiteImage[] }>
  },

  /** 影像被日报引用的关联列表（含日报状态，用于证据链/锁级判断） */
  relatedLogs: (id: string) =>
    client.get(`/images/${id}/related-logs`) as Promise<{
      code: number
      data: { id: string; date: string; workpoint_id: string; status: string }[]
    }>,

  getDetail: (id: string) =>
    client.get(`/images/${id}`) as Promise<{ code: number; data: ImageDetail }>,

  update: (id: string, data: Partial<SiteImage>) =>
    client.patch(`/images/${id}`, data) as Promise<{ code: number; data: SiteImage }>,

  delete: (id: string) =>
    client.delete(`/images/${id}`) as Promise<{ code: number }>,

  listUploaders: (projectId?: string) =>
    client.get('/images/uploaders', { params: { project_id: projectId } }) as Promise<{ code: number; data: UploaderBrief[] }>,
}

/**
 * 生成不带 token 的图片接口路径。
 * 注意：不再附加 ?t= 查询参数，避免 JWT 出现在 URL / 访问日志 / Referer 中。
 */
export function getImageApiUrl(imageId: string, kind: 'file' | 'thumbnail' = 'file'): string {
  const path = kind === 'thumbnail' ? 'thumbnail' : 'file'
  return `/api/v1/images/${imageId}/${path}`
}

/**
 * 通过 fetch + Authorization 头拉取鉴权图片，返回 Blob Object URL。
 * 取代「把 JWT 拼进 URL 的 ?t=」做法：
 *   - token 仅经 Authorization 头传递（来源为 AuthContext 注册的实时 token，不读 URL/localStorage 重组）；
 *   - 返回临时 Blob URL，调用方需在组件卸载/复用前 URL.revokeObjectURL 释放。
 */
export async function getImageObjectUrl(imageUrl: string): Promise<string> {
  const token = getLiveToken()
  const res = await fetch(imageUrl, {
    headers: token ? { Authorization: `Bearer ${token}` } : undefined,
  })
  if (!res.ok) {
    throw new ImageFetchError(res.status)
  }
  const blob = await res.blob()
  return URL.createObjectURL(blob)
}
