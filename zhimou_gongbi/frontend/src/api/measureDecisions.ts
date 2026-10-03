import client from './client'
import type { Issue } from './issues'
import type { P6RiskResponse } from './p6RiskApi'

export type DecimalInput = string | number | null
export interface DecisionComparison {
  remainingQuantity: DecimalInput
  unit: string | null
  availableShifts: DecimalInput
  currency: string | null
  measures: Array<{ id: string; name: string; productivity: DecimalInput; preparationShifts: DecimalInput; mobilizationCost: DecimalInput; incrementalCostPerShift: DecimalInput; basis: string }>
}
export interface DecisionTaskOption {
  id: string; workpoint_id: string; name: string; code: string | null; unit: string | null
  metric_code: string; source_kind: string; remaining_quantity: string | null
  precision_gaps?: string[]
  configuration?: Record<string, unknown>; mappings?: Array<Record<string, unknown>>; ledger?: Record<string, unknown>
}
export interface DecisionContext {
  project_id: string; import_id: string; p6_task_id: string; as_of: string; fact_cutoff: string
  context_sha256: string; risk: P6RiskResponse; task_options: DecisionTaskOption[]
}
export interface DecisionResult {
  option_id: string; name: string; production_shifts: number | null; total_shifts: number | null
  window_gap: number | null; incremental_cost: string | null; currency: string | null; errors: string[]; gaps: string[]
}
export interface DecisionReviewInput {
  request_id: string; expected_context_sha256: string; expected_issue_version: number; expected_issue_round: number
  action: 'approve_review' | 'return_review'; assessment: 'observed_improvement' | 'not_improved' | 'insufficient_evidence'
  note: string; review_image_id: string | null; start_date: string; end_date: string; fact_cutoff: string
  production_shifts: DecimalInput; preparation_shifts: DecimalInput; cost_amount: DecimalInput
  cost_scope: 'incremental_same_basis' | 'total_cost' | 'unspecified'
  currency: string | null; resource_note: string | null; measurement_basis: string | null
}
export interface DecisionReview {
  id: string; issue_version: number; issue_round: number; action: DecisionReviewInput['action']; assessment: DecisionReviewInput['assessment']; note: string
  created_by: string; created_at: string; review_image_id: string | null
  snapshot: {
    version: string
    observation: { start_date: string; end_date: string; fact_cutoff: string; ledger: {
      actuals?: Array<{ metric_code: string; unit: string | null; source_kind: string; net_quantity: string | number; entry_count?: number }>
      amounts?: Array<{ currency: string | null; source_kind: string; amount: string | number }>
      approved_logs_without_ledger?: Array<{ id: string; source_kind: string }>
      entries_without_price?: number
      [key: string]: unknown
    } }
    reported: { production_shifts: DecimalInput; preparation_shifts: DecimalInput; cost_amount: DecimalInput; cost_scope?: DecisionReviewInput['cost_scope']; currency: string | null; resource_note: string | null; measurement_basis: string | null; authority: string }
    comparison: { comparable: boolean; quantity_matches: boolean; production_shifts_delta: DecimalInput; total_shifts_delta: DecimalInput; cost_delta: DecimalInput; gaps: string[]; notice: string }
  }
}
export interface MeasureDecision {
  id: string; project_id: string; import_id: string; p6_task_id: string; work_task_id: string; workpoint_id: string; issue_id: string
  as_of: string; fact_cutoff: string; context_sha256: string; context_snapshot: DecisionContext
  comparison_snapshot: { version: string; input: DecisionComparison; quantity_basis: 'frozen_task' | 'manual_assumption'; quantity_note: string | null; results: DecisionResult[] }
  selected_option_id: string; quantity_basis: 'frozen_task' | 'manual_assumption'; quantity_note: string | null
  selection_reason: string; review_goal: string; created_by: string; created_at: string; request_id: string
  supersedes_decision_id: string | null; issue: Issue; reviews: DecisionReview[]
}
export interface DecisionCreateInput {
  project_id: string; import_id: string; p6_task_id: string; work_task_id: string; as_of: string; fact_cutoff: string
  expected_context_sha256: string; request_id: string; comparison: DecisionComparison; selected_option_id: string
  quantity_basis: 'frozen_task' | 'manual_assumption'; quantity_note: string | null; selection_reason: string; review_goal: string
  issue: { title: string; risk_level: Issue['risk_level']; owner_id: string; responsibility: string; deadline: string | null; discovery_image_id: string | null; control_measures: string | null }
}
type Response<T> = Promise<{ code: number; data: T }>
export const measureDecisionsApi = {
  context: (params: { project_id: string; import_id: string; p6_task_id: string; as_of: string; fact_cutoff: string }, signal?: AbortSignal) => client.get('/measure-decisions/context', { params, signal }) as Response<DecisionContext>,
  list: (params: { project_id: string; import_id: string; p6_task_id: string }, signal?: AbortSignal) => client.get('/measure-decisions', { params, signal }) as Response<MeasureDecision[]>,
  create: (input: DecisionCreateInput) => client.post('/measure-decisions', input) as Response<MeasureDecision>,
  get: (id: string, signal?: AbortSignal) => client.get(`/measure-decisions/${encodeURIComponent(id)}`, { signal }) as Response<MeasureDecision>,
  byIssue: (id: string) => client.get(`/measure-decisions/by-issue/${encodeURIComponent(id)}`) as Response<MeasureDecision | null>,
  review: (id: string, input: DecisionReviewInput) => client.post(`/measure-decisions/${encodeURIComponent(id)}/reviews`, input) as Response<MeasureDecision>,
}
