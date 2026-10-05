import client from './client'
export interface ScanPolicy {
  enabled: boolean; version: number; import_id: string | null; plan_valid_until: string | null; owner_id: string | null
  timezone?: string | null; scheduler_enabled?: boolean; running?: boolean; outbox_dispatch_enabled?: boolean
  external_webhook_enabled?: boolean; owner_configuration_queue?: string[]; owner_candidates?: {id: string; name: string; role: string}[]
  rules: {code: string; version: string; title: string; description: string}[]; rule_version: string
}
export interface ScanRun {
  id: string; project_id: string; state: 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled'; attempts: number
  as_of: string | null; fact_cutoff: string | null; next_attempt_at: string; created_at: string; finished_at: string | null
  trigger_event_id: string; rule_version: string; plan_version: string | null; error_code: string | null
  result: {created: number; continued: number; unknown_conditions: number; owner_configuration_queue: string[]; data_gaps: string[]} | null
  input_snapshot?: {trigger_ids: string[]; selected_import_id: string; as_of: string; fact_cutoff: string; cutoff_mode: string; data_gaps: string[]}
  retry_audit: {actor_id: string; at: string; attempts: number; error_code: string}[]
}
export const scansApi = {
  policy: (projectId: string) => client.get(`/scans/policy/${projectId}`) as Promise<{data: ScanPolicy}>,
  update: (projectId: string, data: {expected_version: number; enabled: boolean; import_id: string | null; plan_valid_until: string | null; owner_id: string | null}) => client.put(`/scans/policy/${projectId}`, data) as Promise<{data: ScanPolicy}>,
  list: (projectId: string, page: number) => client.get('/scans', {params: {project_id: projectId, page}}) as Promise<{data: {items: ScanRun[]; total: number; page: number}}>,
  get: (id: string) => client.get(`/scans/${id}`) as Promise<{data: ScanRun}>,
  retry: (id: string) => client.post(`/scans/${id}/retry`) as Promise<{data: ScanRun}>,
  dispatch: () => client.post('/scans/dispatch') as Promise<{data: {visited: number; recovered: number; error_code: string | null}}>,
}
