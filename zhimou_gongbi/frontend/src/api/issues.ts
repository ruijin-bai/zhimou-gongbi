/** 现场问题 API */
import client from './client'
import type { IssueItem } from '../types'

export interface Issue {
  id: string
  project_id: string
  workpoint_id: string | null
  daily_log_id: string | null
  title: string
  category: string | null
  responsibility: string | null
  deadline: string | null
  status: 'open' | 'rectifying' | 'resolved' | 'closed'
  created_by: string
  created_at: string | null
  updated_at: string | null
  resolved_at: string | null
}

export interface IssueStats {
  open: number
  rectifying: number
  resolved: number
  closed: number
  total: number
  active: number
}

export const issuesApi = {
  list: (params: { project_id?: string; status?: string; workpoint_id?: string } = {}) =>
    client.get('/issues', { params }) as Promise<{ code: number; data: Issue[] }>,

  stats: (projectId?: string) =>
    client.get('/issues/stats', { params: { project_id: projectId } }) as Promise<{ code: number; data: IssueStats }>,

  create: (data: { project_id: string; title: string; category?: string; responsibility?: string; deadline?: string; workpoint_id?: string }) =>
    client.post('/issues', data) as Promise<{ code: number; data: Issue }>,

  update: (id: string, data: Partial<Issue>) =>
    client.patch(`/issues/${id}`, data) as Promise<{ code: number; data: Issue }>,

  remove: (id: string) => client.delete(`/issues/${id}`) as Promise<{ code: number }>,
}

export type { IssueItem }
