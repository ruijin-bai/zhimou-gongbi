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
  status: 'open' | 'dispatched' | 'rectifying' | 'resolved' | 'closed' | 'voided'
  risk_level: 'low' | 'medium' | 'high' | 'critical'
  control_measures: string | null
  overdue: boolean
  rectification_note: string | null
  review_note: string | null
  discovery_image_id: string | null
  rectification_image_id: string | null
  review_image_id: string | null
  created_by: string
  created_at: string | null
  updated_at: string | null
  dispatched_by: string | null
  dispatched_at: string | null
  rectifying_by: string | null
  rectifying_at: string | null
  rectification_submitted_by: string | null
  rectification_submitted_at: string | null
  reviewed_by: string | null
  reviewed_at: string | null
  closed_by: string | null
  resolved_at: string | null
  voided_by: string | null
  voided_at: string | null
}

export interface IssueStats {
  open: number
  dispatched: number
  rectifying: number
  resolved: number
  closed: number
  voided: number
  overdue: number
  total: number
  active: number
}

export const issuesApi = {
  list: (params: { project_id?: string; status?: string; workpoint_id?: string } = {}) =>
    client.get('/issues', { params }) as Promise<{ code: number; data: Issue[] }>,

  stats: (projectId?: string) =>
    client.get('/issues/stats', { params: { project_id: projectId } }) as Promise<{ code: number; data: IssueStats }>,

  collectFromLogs: (projectId: string) =>
    client.post('/issues/collect-from-logs', undefined, { params: { project_id: projectId } }) as Promise<{ code: number; data: { collected: number } }>,

  createFromRecognition: (imageId: string) =>
    client.post(`/issues/from-recognition/${imageId}`) as Promise<{ code: number; data: Issue }>,

  create: (data: { project_id: string; title: string; category?: string; risk_level?: Issue['risk_level']; control_measures?: string; responsibility?: string; deadline?: string; workpoint_id?: string; discovery_image_id?: string }) =>
    client.post('/issues', data) as Promise<{ code: number; data: Issue }>,

  update: (id: string, data: Partial<Issue>) =>
    client.patch(`/issues/${id}`, data) as Promise<{ code: number; data: Issue }>,

  remove: (id: string) => client.delete(`/issues/${id}`) as Promise<{ code: number }>,
}

export type { IssueItem }
