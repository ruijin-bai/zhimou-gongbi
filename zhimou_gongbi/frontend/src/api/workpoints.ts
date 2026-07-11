/** 工点 API — CRUD/parts */
import client from './client'
import type { Workpoint, ConstructionPart } from '../types'

export const workpointsApi = {
  list: (status?: string, projectId?: string) =>
    client.get('/workpoints', { params: { status, project_id: projectId } }) as Promise<{ code: number; data: Workpoint[] }>,

  create: (data: Partial<Workpoint>) =>
    client.post('/workpoints', data) as Promise<{ code: number; data: Workpoint }>,

  update: (id: string, data: Partial<Workpoint>) =>
    client.patch(`/workpoints/${id}`, data) as Promise<{ code: number; data: Workpoint }>,

  delete: (id: string) =>
    client.delete(`/workpoints/${id}`) as Promise<{ code: number }>,

  getParts: (id: string) =>
    client.get(`/workpoints/${id}/parts`) as Promise<{ code: number; data: ConstructionPart[] }>,

  createPart: (workpointId: string, data: Partial<ConstructionPart>) =>
    client.post(`/workpoints/${workpointId}/parts`, data) as Promise<{ code: number; data: ConstructionPart }>,
}
