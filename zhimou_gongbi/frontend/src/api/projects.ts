/** 项目 API — CRUD */
import client from './client'
import type { Project } from '../types'

export const projectsApi = {
  list: (status?: string) =>
    client.get('/projects', { params: { status } }) as Promise<{ code: number; data: Project[] }>,

  create: (data: Partial<Project>) =>
    client.post('/projects', data) as Promise<{ code: number; data: Project }>,

  getDetail: (id: string) =>
    client.get(`/projects/${id}`) as Promise<{ code: number; data: Project }>,

  update: (id: string, data: Partial<Project>) =>
    client.put(`/projects/${id}`, data) as Promise<{ code: number; data: Project }>,

  delete: (id: string) =>
    client.delete(`/projects/${id}`) as Promise<{ code: number }>,
}
