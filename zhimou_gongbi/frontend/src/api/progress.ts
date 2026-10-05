import client from './client'
export interface ProgressPoint { point_date: string; cumulative_planned_quantity: string; source_ref: string }
export interface ProgressTaskInput { work_task_id: string; unit: string; target_quantity: string | null; weight: string; source_ref: string; plan_points: ProgressPoint[] }
export interface ProgressBasisInput {
  request_id: string; scope_key: string; scope_name: string; scope_kind: 'project' | 'lot' | 'wbs' | 'task_range'
  effective_from: string; data_date: string; baseline_ref: string; weight_method: 'budget_hours' | 'manual_work_points'
  source_ref: string; plan_import_id?: string | null; supersedes_id?: string | null; tasks: ProgressTaskInput[]
}
export interface ProgressBasis extends Omit<ProgressBasisInput, 'request_id' | 'tasks'> {
  id: string; version_number: number; confirmed_at: string; confirmed_by: string; superseded_at: string | null
  tasks?: ProgressTaskInput[]
}
export interface ProgressMetrics {
  scope_key: string; as_of: string; fact_cutoff: string | null; level: string; basis: ProgressBasis | null
  actual_percent: string | null; planned_percent: string | null; gap_pp: string | null
  comparison_actual_percent: string | null; comparison_as_of: string | null
  known_subscope_percent: string | null; coverage_percent: string | null; data_gaps: string[]
  tasks: { work_task_id: string; unit: string | null; quantity: string | null; target_quantity: string | null; weight: string | null
    raw_percent: string | null; aggregate_percent?: string | null; anomalies: { code: string; excess_quantity?: string; quantity?: string }[] }[]
}
export const progressApi = {
  bases: (projectId: string) => client.get('/progress/bases', { params: { project_id: projectId } }) as Promise<{ data: { items: ProgressBasis[] } }>,
  basis: (id: string) => client.get(`/progress/bases/${encodeURIComponent(id)}`) as Promise<{ data: ProgressBasis & { tasks: ProgressTaskInput[] } }>,
  saveBasis: (projectId: string, input: ProgressBasisInput) => client.post('/progress/bases', input, { params: { project_id: projectId } }) as Promise<{ data: ProgressBasis & { tasks: ProgressTaskInput[] } }>,
  metrics: (projectId: string, asOf: string, scopeKey: string, cutoff?: string) => client.get('/progress/metrics', { params: { project_id: projectId, as_of: asOf, scope_key: scopeKey, ...(cutoff ? { fact_cutoff: cutoff } : {}) } }) as Promise<{ data: ProgressMetrics }>,
}
