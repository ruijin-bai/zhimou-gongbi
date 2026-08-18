/** 日报 API — CRUD/submit/approve/return/bindImages */
import client from './client'
import type { DailyLog, DailyLogDetail, PaginatedResponse } from '../types'

export interface DailyLogListParams {
  page?: number
  page_size?: number
  project_id?: string
  workpoint_id?: string
  status?: string
}

export const dailyLogsApi = {
  list: (params: DailyLogListParams = {}) =>
    client.get('/daily-logs', { params }) as Promise<{ code: number; data: PaginatedResponse<DailyLog> }>,

  create: (data: any) =>
    client.post('/daily-logs', data) as Promise<{ code: number; data: DailyLog }>,

  createFromRecognition: (imageIds: string[], workpointId?: string, date?: string) =>
    client.post('/daily-logs/from-recognition', { image_ids: imageIds, workpoint_id: workpointId, date }) as Promise<{ code: number; data: DailyLog }>,

  getDetail: (id: string) =>
    client.get(`/daily-logs/${id}`) as Promise<{ code: number; data: DailyLogDetail }>,

  getVersions: (id: string) =>
    client.get(`/daily-logs/${id}/versions`) as Promise<{ code: number; data: any[] }>,

  update: (id: string, data: any) =>
    client.patch(`/daily-logs/${id}`, data) as Promise<{ code: number; data: DailyLog }>,

  delete: (id: string) =>
    client.delete(`/daily-logs/${id}`) as Promise<{ code: number }>,

  submit: (id: string) =>
    client.post(`/daily-logs/${id}/submit`) as Promise<{ code: number; data: DailyLog }>,

  getReadiness: (id: string) =>
    client.get(`/daily-logs/${id}/readiness`) as Promise<{ code: number; data: { ready: boolean; missing: string[]; image_count: number; statistics_ready: boolean } }>,

  approve: (id: string) =>
    client.post(`/daily-logs/${id}/approve`) as Promise<{ code: number; data: DailyLog }>,

  return: (id: string, reason: string) =>
    client.post(`/daily-logs/${id}/return`, { reason }) as Promise<{ code: number; data: DailyLog }>,

  bindImages: (id: string, imageIds: string[]) =>
    client.post(`/daily-logs/${id}/images`, { image_ids: imageIds }) as Promise<{ code: number }>,

  unbindImage: (id: string, imageId: string) =>
    client.delete(`/daily-logs/${id}/images/${imageId}`) as Promise<{ code: number }>,
}
