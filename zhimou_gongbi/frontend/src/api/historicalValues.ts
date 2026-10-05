import client from './client'

export interface SourcePeriod {
  granularity: 'year' | 'month' | 'week'; period_start: string; period_end: string
  amount: string | null; raw_amount: string | null; amount_basis: string
  cumulative_vs_period_cent_delta: string | null
}
export interface SourceItem { source_key: string; source_row: number; boq_code: string | null; description: string; unit: string | null }
export interface SourceSheet {
  sheet: string; items: SourceItem[]; periods: SourcePeriod[]; gaps: { code: string; cell?: string }[]
  opening_preview: { cutoff_date: string | null; amount: string | null; known_quantity_items: number
    quantity_items: { source_key: string; boq_code: string; unit: string; quantity: string }[] }
  row_reconciliation_differences: { source_key: string; boq_code: string; period_end: string; quantity_delta: string
    weekly_quantity_source: { cell: string; raw_decimal: string }; cumulative_quantity_source: { cell: string; raw_decimal: string } }[]
}
export interface HistoryPreview { source_sha256: string; file_name: string; sheets: SourceSheet[] }
export interface HistoryScope {
  sheet: string; scope_key: string; currency: string; task_links: { source_key: string; work_task_id: string }[]
  mismatch_resolution: 'pending' | 'use_source_cumulative'; resolution_note: string | null
  business_week_end_weekday?: number | null; business_calendar_note?: string | null
  confirmed_zero_production_years?: number[]; zero_production_note?: string | null
}
export interface HistoryMapping { request_id: string; source_sha256: string; scopes: HistoryScope[] }
export interface BusinessPeriod { granularity: SourcePeriod['granularity']; original_period_start: string; original_period_end: string
  period_start: string; period_end: string; original_amount: string | null; selected_report_amount: string | null; selected_report_basis: string | null; report_amount: string | null }
export interface HistoryBatch {
  id: string; state: string; staged_at: string; activated_at: string | null; file_name: string; source_sha256: string
  mapping: Omit<HistoryMapping, 'request_id'>
  reconciliation: { activation_blockers: { scope_key: string; gaps: { code: string }[] }[]; scopes: { scope_key: string; opening_amount: string | null; cutoff_date: string | null; original_cutoff_date?: string | null; business_periods?: BusinessPeriod[] }[] }
}
const form = (projectId: string, file: File, mapping?: HistoryMapping) => {
  const body = new FormData(); body.set('project_id', projectId); body.set('file', file)
  if (mapping) body.set('mapping', JSON.stringify(mapping))
  return body
}
const uploadConfig = { headers: { 'Content-Type': 'multipart/form-data' }, timeout: 120000 }
export const historicalValuesApi = {
  preview: (projectId: string, file: File) => client.post('/historical-values/preview', form(projectId, file), uploadConfig) as Promise<{ data: HistoryPreview }>,
  stage: (projectId: string, file: File, mapping: HistoryMapping) => client.post('/historical-values/batches', form(projectId, file, mapping), uploadConfig) as Promise<{ data: HistoryBatch }>,
  batches: (projectId: string) => client.get('/historical-values/batches', { params: { project_id: projectId } }) as Promise<{ data: { items: HistoryBatch[]; activation_enabled: boolean } }>,
  batch: (id: string) => client.get(`/historical-values/batches/${encodeURIComponent(id)}`) as Promise<{ data: HistoryBatch & { preview: HistoryPreview } }>,
  activate: (id: string, supersedes: string[]) => client.post(`/historical-values/batches/${encodeURIComponent(id)}/activate`, { supersedes_opening_ids: supersedes }) as Promise<{ data: HistoryBatch }>,
  openings: (projectId: string) => client.get('/historical-values/opening/versions', { params: { project_id: projectId } }) as Promise<{ data: { items: { id: string; scope_key: string; version_number: number; cutoff_date: string; amount: string | null; currency: string }[] } }>,
}
