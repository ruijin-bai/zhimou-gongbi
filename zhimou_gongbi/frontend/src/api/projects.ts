/** 项目 API — CRUD */
import client from './client'
import type { Project } from '../types'

export const projectsApi = {
  /** 项目数据字典（分包队伍 / 工程量单位 / 工序名称） */
  getDictionaries: (projectId: string) =>
    client.get(`/projects/${projectId}/dictionaries`) as Promise<{ code: number; data: Record<string, string[]> }>,

  updateDictionary: (projectId: string, category: string, values: string[]) =>
    client.put(`/projects/${projectId}/dictionaries/${category}`, { values }) as Promise<{ code: number; message: string }>,

  /** 把历史日报里的旧写法统一到标准词条 */
  mergeDictionary: (projectId: string, category: string, source: string, target: string) =>
    client.post(`/projects/${projectId}/dictionaries/${category}/merge`, { source, target }) as Promise<{
      code: number; message: string; data: { updated_rows: number }
    }>,

  list: (status?: string, includeInactive?: boolean) =>
    client.get('/projects', {
      params: { status, include_inactive: includeInactive },
    }) as Promise<{ code: number; data: Project[] }>,

  create: (data: Partial<Project>) =>
    client.post('/projects', data) as Promise<{ code: number; data: Project }>,

  getDetail: (id: string) =>
    client.get(`/projects/${id}`) as Promise<{ code: number; data: Project }>,

  update: (id: string, data: Partial<Project>) =>
    client.put(`/projects/${id}`, data) as Promise<{ code: number; data: Project }>,

  /** 停用项目 */
  deactivate: (id: string) =>
    client.put(`/projects/${id}`, { is_active: false }) as Promise<{ code: number; data: Project }>,

  /** 恢复（启用）项目 */
  reactivate: (id: string) =>
    client.put(`/projects/${id}`, { is_active: true }) as Promise<{ code: number; data: Project }>,

  /** 删除项目；force=true 级联删除。默认拦截有下挂数据者（409，data 含计数） */
  delete: (id: string, force: boolean = false) =>
    client.delete(`/projects/${id}`, { params: { force } }) as Promise<{ code: number; data?: any }>,
}
