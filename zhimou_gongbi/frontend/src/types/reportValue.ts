export interface ReportValueAmount {
  currency: string
  amount: string | null
  known_subtotal: string
  missing_amount_records: number
}

export interface ReportHistoryPeriod {
  state: string
  start_date: string
  end_date: string
  record_ids: string[]
  overlapping_periods: Array<{ id: string; granularity: string; period_start: string; period_end: string; amount: string | null; currency: string; reason: string }>
  source_conflicts: Array<{ id: string; scope_key: string; period_start: string; period_end: string; amount: string | null; source_cumulative_delta: string }>
  data_gaps: Array<{ code: string; scope_key: string; start_date?: string; end_date?: string }>
}

export interface ReportValuePeriod {
  amounts: ReportValueAmount[]
  start_date?: string
  end_date?: string
  entry_count?: number
  entry_ids?: string[]
  entries_without_price?: number
  state?: string
  historical?: ReportHistoryPeriod | null
  actuals?: Array<{ work_task_id: string; work_task_name?: string; metric_code: string; unit: string; source_kind: string; net_quantity: string }>
}

export interface ReportValueSnapshot {
  version: string
  report_context?: { version: string; report_kind: 'weekly' | 'monthly'; template_version: string; metric_version: string;
    project_name: string | null; project_code: string | null; workpoint_name: string | null; timezone: string | null; source_mode: string }
  value_basis: string
  scope: { project_id: string; workpoint_id: string | null; start_date: string; as_of: string; fact_cutoff: string }
  period: ReportValuePeriod
  previous_period: ReportValuePeriod
  previous_period_basis: string
  cumulative: ReportValuePeriod
  annual: ReportValuePeriod
  opening_cutoff_date: string | null
  opening_ids: string[]
  opening_batch_ids: string[]
  overlap_entry_ids: string[]
  excluded_demo_synthetic_ids: string[]
  data_gaps: string[]
  opening: { basis: string; quantity_totals: Array<{
    work_task_id: string; unit: string; metric_code: string; source_kind?: string;
    net_quantity?: string; opening_quantity?: string | null; net_increment?: string | null;
    cumulative_quantity?: string | null
  }> } | null
  value_progress_percent: string | null
  value_progress_basis: string
  limits: string[]
}

export interface ReportResourceObservations {
  policy_version: string
  record_count: number
  reported_dates: number
  basis: string
  records: Array<{ daily_log_id: string | null; date: string; author_id: string | null; version: number | null;
    personnel_count: number | null; personnel_text: string | null;
    machinery_count: number | null; machinery_text: string | null; materials_text: string | null }>
}

export interface ReportPhysicalSnapshot {
  level: string
  as_of: string
  fact_cutoff: string | null
  actual_percent: string | null
  planned_percent: string | null
  gap_pp: string | null
  comparison_as_of: string | null
  comparison_actual_percent: string | null
  known_subscope_percent: string | null
  coverage_percent: string | null
  value_report_blocked: false
  basis: { id: string; version_number: number; baseline_ref: string; data_date: string } | null
  data_gaps: string[]
}
