/** 影像 API — upload/list/detail/file */
import client from './client'
import { getLiveToken } from './client'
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
}

export const imagesApi = {
  list: (params: ImageListParams = {}) =>
    client.get('/images', { params }) as Promise<{ code: number; data: PaginatedResponse<SiteImage> }>,

  upload: (files: File[], workpointId?: string, partId?: string, captureMethod?: string, projectId?: string) => {
    const formData = new FormData()
    if (workpointId) formData.append('workpoint_id', workpointId)
    if (partId) formData.append('part_id', partId)
    if (projectId) formData.append('project_id', projectId)
    if (captureMethod) formData.append('capture_method', captureMethod)
    files.forEach((f) => formData.append('files', f))
    return client.post('/images/upload', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }) as Promise<{ code: number; data: SiteImage[] }>
  },

  getDetail: (id: string) =>
    client.get(`/images/${id}`) as Promise<{ code: number; data: ImageDetail }>,

  update: (id: string, data: Partial<SiteImage>) =>
    client.patch(`/images/${id}`, data) as Promise<{ code: number; data: SiteImage }>,

  delete: (id: string) =>
    client.delete(`/images/${id}`) as Promise<{ code: number }>,

  getRelatedLogs: (id: string) =>
    client.get(`/images/${id}/related-logs`) as Promise<{ code: number; data: any[] }>,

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
    throw new Error(`图片加载失败 (${res.status})`)
  }
  const blob = await res.blob()
  return URL.createObjectURL(blob)
}
