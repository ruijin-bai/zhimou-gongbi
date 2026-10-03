/** 预警与处置 API —— /api/v1/warnings */
import client from './client'
import type { Issue, IssueCreate } from './issues'

export interface WarningEvent {
  round: number
  action: string
  from_status: string | null
  to_status: string | null
  actor_id: string | null
  actor_name: string | null
  note: string | null
  created_at: string | null
}

export interface WarningItem {
  id: string
  project_id: string | null
  rule_code: string
  rule_version: string
  rule_params: Record<string, number> | null
  plan_version: string | null
  as_of: string | null
  fact_cutoff: string | null
  subject_type: string
  subject_id: string
  subject_label: string | null
  severity: 'info' | 'warning' | 'critical'
  title: string
  detail: string | null
  evidence_refs: Record<string, unknown> | null
  evidence_sufficient: boolean
  /** 后端给的可读标签：「证据充分」/「证据不足/未报」 */
  evidence_label: string
  owner_id: string | null
  owner_name: string | null
  due_date: string | null
  linked_issue_id: string | null
  status: 'open' | 'acknowledged' | 'in_progress' | 'pending_review' | 'closed' | 'dismissed'
  round: number
  version: number
  handling_source?: 'issue' | 'warning'
  linked_issue?: Issue | null
  acknowledged_at: string | null
  closed_at: string | null
  close_note: string | null
  created_at: string | null
  updated_at: string | null
  events: WarningEvent[]
}

export interface WarningCounts {
  open: number
  acknowledged: number
  in_progress: number
  pending_review: number
  closed: number
  dismissed: number
  evidence_insufficient_open: number
}

export interface WarningListResult {
  items: WarningItem[]
  total: number
  page: number
  page_size: number
  counts: WarningCounts
}

export interface WarningRule {
  code: string
  version: string
  title: string
  description: string
  severity: string
  params: Record<string, number>
}

export interface OutboxItem {
  id: string
  warning_id: string | null
  channel: string
  recipient_ref: string
  status: string
  attempt: number
  next_attempt_at: string | null
  receipt: string | null
  last_error: string | null
  created_at: string | null
}

export interface OutboxResult {
  items: OutboxItem[]
  pending: number
  counts?: { pending: number; delivered: number; failed: number; retrying: number }
  channels?: Array<{
    channel: string
    label: string
    state: 'disabled' | 'not_configured' | 'configured' | 'invalid'
    target_count: number
  }>
  scheduler_enabled?: boolean
  total?: number
  items_limit?: number
}

export type WarningAction =
  | 'acknowledge' | 'start' | 'submit_review' | 'close' | 'return_review' | 'reopen' | 'dismiss'

/** 状态键（与后端 WarningStatus 对齐，用于计数与筛选） */
export type WarningStatusKey =
  | 'open' | 'acknowledged' | 'in_progress' | 'pending_review' | 'closed' | 'dismissed'

export const warningsApi = {
  rules: () => client.get('/warnings/rules') as Promise<{ code: number; data: WarningRule[] }>,

  list: (params: {
    project_id: string
    status?: string
    severity?: string
    evidence_sufficient?: boolean
    owner_id?: string
    page?: number
    page_size?: number
  }) => client.get('/warnings', { params }) as Promise<{ code: number; data: WarningListResult }>,

  get: (id: string, projectId: string) =>
    client.get(`/warnings/${id}`, { params: { project_id: projectId } }) as Promise<{
      code: number
      data: WarningItem
    }>,

  /** 扫描当前计划偏差生成/更新预警（幂等） */
  scan: (payload: {
    project_id: string
    import_id?: string
    as_of?: string
    fact_cutoff?: string
    cutoff_mode?: 'strict' | 'include_late'
    assign_owner_to?: string
    owner_name?: string
  }) => client.post('/warnings/scan', payload) as Promise<{
    code: number
    message: string
    data: { created: number; updated: number; warning_ids: string[]; as_of?: string; notes: string[] }
  }>,

  transition: (id: string, projectId: string, payload: {
    action: WarningAction
    expected_version: number
    note?: string
    owner_id?: string
    owner_name?: string
    due_date?: string
  }) => client.post(`/warnings/${id}/transition`, payload, { params: { project_id: projectId } }) as Promise<{
    code: number
    message: string
    data: { id: string; status: string; round: number; version: number }
  }>,

  linkIssue: (id: string, projectId: string, payload: { expected_version: number } & ({ issue_id: string; create_issue?: never } | { create_issue: IssueCreate; issue_id?: never })) =>
    client.post(`/warnings/${id}/issue`, payload, { params: { project_id: projectId } }) as Promise<{
      code: number; data: { warning_id: string; warning_version: number; issue: Issue; created: boolean }
    }>,

  outbox: (projectId: string) =>
    client.get('/warnings/outbox/pending', { params: { project_id: projectId } }) as Promise<{
      code: number
      data: OutboxResult
    }>,

  retryOutbox: (id: string, projectId: string, payload: { expected_attempt: number; note: string }) =>
    client.post(`/warnings/outbox/${encodeURIComponent(id)}/retry`, payload, { params: { project_id: projectId } }) as Promise<{
      code: number; message: string; data: { id: string; status: 'pending'; attempt: number; sent: false }
    }>,
}
