import client from './client'

export interface P6RiskAction {
  code: string
  label: string
  detail: string
  target_p6_task_ids: string[]
}

export interface P6NodeProgress {
  version: 'p6-node-progress-v1'
  is_milestone: boolean | null
  event: 'start' | 'finish'
  state: 'unknown' | 'completed' | 'overdue_incomplete' | 'not_due' | 'complete_date_unknown'
  due_source: 'baseline' | 'target' | 'planned' | null
  due_date: string | null
  actual_date: string | null
  calendar_day_difference: number | null
  elapsed_calendar_days: number | null
  completion_basis: 'p6_export_actual_event' | 'approved_quantity_at_cutoffs' | null
  data_gaps: string[]
}

export interface P6RiskResponse {
  project_id: string
  import_id: string
  p6_task_id: string
  task_code: string | null
  task_name: string | null
  as_of: string
  fact_cutoff: string
  rule_version: string
  node_progress?: P6NodeProgress | null
  headline: string
  severity: 'critical' | 'warning' | 'info'
  reasons: Array<{ code: string; label: string; detail: string }>
  actual: {
    target_quantity: number | null
    net_quantity: number | null
    unit: string | null
    actual_percent: number | null
    evidence_status: 'known' | 'missing' | 'incomparable' | 'excluded'
  }
  authority: {
    criticality_basis: 'p6_export'
    is_critical: boolean | null
    total_float_hours: number | null
    free_float_hours: number | null
    calendar_status: 'raw_only' | 'missing'
    plan_curve_status: 'unavailable'
    planned_percent_reference: number | null
    percent_gap: null
    impact_days: null
    forecast_finish: null
    plan_known_at_cutoff: boolean
    source_verification: 'captured' | 'legacy_unknown'
  }
  successors: Array<{
    p6_task_id: string
    task_code: string | null
    task_name: string | null
    is_milestone: boolean | null
    milestone_type: 'start' | 'finish' | null
    path: Array<{
      relation_id: string
      predecessor_id: string
      successor_id: string
      relation_type: 'FS' | 'SS' | 'FF' | 'SF'
      lag_hours: number | null
      statement: string
    }>
    implication: string
  }>
  network: { has_cycle: boolean; truncated: boolean; unresolved_relation_count: number }
  evidence_refs: {
    source_sha256: string | null
    data_date: string | null
    source_row_number: number | null
    entry_ids: string[]
    mapping_ids: string[]
    work_task_ids: string[]
    relation_ids: string[]
  }
  missing_inputs: string[]
  manager_actions: P6RiskAction[]
}

export const p6RiskApi = {
  get: (importId: string, params: { project_id: string; p6_task_id: string; as_of: string; fact_cutoff?: string }, signal?: AbortSignal) =>
    client.get(`/p6/imports/${encodeURIComponent(importId)}/risk`, { params: { ...params, limit: 200 }, signal }) as Promise<{ code: number; data: P6RiskResponse }>,
}
