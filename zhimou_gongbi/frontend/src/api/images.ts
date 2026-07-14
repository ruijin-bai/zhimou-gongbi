/** 影像 API — upload/list/detail/file */
import client from './client'
import type { SiteImage, ImageDetail, PaginatedResponse } from '../types'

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

  getFileUrl: (id: string) => {
    const t = localStorage.getItem('token')
    return `/api/v1/images/${id}/file${t ? '?t=' + encodeURIComponent(t) : ''}`
  },
  getThumbnailUrl: (id: string) => {
    const t = localStorage.getItem('token')
    return `/api/v1/images/${id}/thumbnail${t ? '?t=' + encodeURIComponent(t) : ''}`
  },

  getRelatedLogs: (id: string) =>
    client.get(`/images/${id}/related-logs`) as Promise<{ code: number; data: any[] }>,
}
