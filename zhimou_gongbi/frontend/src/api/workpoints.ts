/** 工点 API — 分部分项树 CRUD / tree */
import client from './client'
import type { Workpoint, WorkpointNode } from '../types'

export const workpointsApi = {
  /** 平列表（父节点下拉选择用） */
  list: (status?: string, projectId?: string) =>
    client.get('/workpoints', { params: { status, project_id: projectId } }) as Promise<{ code: number; data: Workpoint[] }>,

  /** 分部分项工程树（已组装 children[]） */
  getTree: (projectId?: string) =>
    client.get('/workpoints/tree', { params: { project_id: projectId } }) as Promise<{ code: number; data: WorkpointNode[] }>,

  create: (data: Partial<Workpoint>) =>
    client.post('/workpoints', data) as Promise<{ code: number; data: Workpoint }>,

  update: (id: string, data: Partial<Workpoint>) =>
    client.patch(`/workpoints/${id}`, data) as Promise<{ code: number; data: Workpoint }>,

  delete: (id: string) =>
    client.delete(`/workpoints/${id}`) as Promise<{ code: number }>,

  /** 可选：按子节点工程量加权自动折算父节点形象进度% */
  rollupProgress: (id: string) =>
    client.post(`/workpoints/${id}/rollup-progress`) as Promise<{ code: number; data: Workpoint }>,
}
