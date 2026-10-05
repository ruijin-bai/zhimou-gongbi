/** 现场问题 API */
import client from './client'
import type { IssueItem } from '../types'

export interface Issue {
  id: string
  project_id: string
  workpoint_id: string | null
  daily_log_id: string | null
  capture_record_id?: string | null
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
  resolved_at: string | null
  owner_id: string | null
  work_task_id: string | null
  version: number
  round: number
  review_submitted_by: string | null
  review_submitted_at: string | null
  reviewed_by: string | null
  reviewed_at: string | null
  linked_warning_ids?: string[]
}

export interface IssueCreate {
  project_id: string
  title: string
  category?: string
  risk_level?: Issue['risk_level']
  control_measures?: string
  responsibility?: string
  deadline?: string
  workpoint_id?: string
  daily_log_id?: string
  discovery_image_id?: string
  work_task_id?: string
  owner_id?: string
}

export type IssueAction = 'dispatch' | 'start' | 'submit_review' | 'close' | 'return_review' | 'reopen' | 'void'
export interface IssueTransition {
  action: IssueAction
  expected_version: number
  owner_id?: string
  responsibility?: string
  deadline?: string
  reason?: string
  discovery_image_id?: string
  rectification_note?: string
  rectification_image_id?: string
  review_note?: string
  review_image_id?: string
}
export interface IssueHistory {
  id: string
  action: string
  audit_action?: string
  actor_id: string | null
  created_at: string | null
  detail: { round?: number; version?: number; actor_name?: string; reason?: string; legacy_note?: string; before?: Record<string, unknown>; after?: Record<string, unknown> }
  legacy: boolean
}
export interface IssueOwner { id: string; name: string; role: string }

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
  /** 「待我办」：按真实权限口径（整改责任人 / 复核人 / 无待办） */
  myTodo: (params: { project_id?: string; page?: number; page_size?: number } = {}) =>
    client.get('/issues/my-todo', { params }) as Promise<{
      code: number
      data: { scope: 'rectify' | 'review' | 'none'; scope_note: string; total: number; items: Array<{ id: string }> }
    }>,

  list: (params: { project_id?: string; status?: string; workpoint_id?: string } = {}) =>
    client.get('/issues', { params }) as Promise<{ code: number; data: Issue[] }>,

  stats: (projectId?: string) =>
    client.get('/issues/stats', { params: { project_id: projectId } }) as Promise<{ code: number; data: IssueStats }>,

  collectFromLogs: (projectId: string) =>
    client.post('/issues/collect-from-logs', undefined, { params: { project_id: projectId } }) as Promise<{ code: number; data: { collected: number } }>,

  createFromRecognition: (imageId: string) =>
    client.post(`/issues/from-recognition/${imageId}`) as Promise<{ code: number; data: Issue }>,

  get: (id: string) => client.get(`/issues/${id}`) as Promise<{ code: number; data: Issue }>,
  history: (id: string) => client.get(`/issues/${id}/history`) as Promise<{ code: number; data: IssueHistory[] }>,
  owners: (projectId: string) => client.get('/issues/owners', { params: { project_id: projectId } }) as Promise<{ code: number; data: IssueOwner[] }>,
  transition: (id: string, data: IssueTransition) => client.post(`/issues/${id}/transition`, data) as Promise<{ code: number; data: Issue }>,

  create: (data: IssueCreate) =>
    client.post('/issues', data) as Promise<{ code: number; data: Issue }>,

  update: (id: string, data: Partial<Issue> & { expected_version: number; reason?: string }) =>
    client.patch(`/issues/${id}`, data) as Promise<{ code: number; data: Issue }>,

  remove: (id: string) => client.delete(`/issues/${id}`) as Promise<{ code: number }>,
}

export type { IssueItem }
