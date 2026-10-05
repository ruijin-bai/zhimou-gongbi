import client from './client'
import type { AINarrative } from '../types'
export interface ManagementSelection { project_id: string; as_of: string; fact_cutoff: string; issue_id?: string | null; p6_import_id?: string | null; p6_task_id?: string | null }
export interface ManagementRequest extends ManagementSelection { request_id: string }
export interface ManagementRun {
  id: string; actor_id: string; project_id: string; capability: string; request_id: string
  state: 'queued' | 'running' | 'succeeded' | 'failed'; error_code?: string | null; finished_at?: string | null
  reused_run_id?: string | null; attempts: number
  selection: ManagementSelection; context_kind: 'management_snapshot'
  output?: { claims: NonNullable<AINarrative['claims']>; unknowns: string[]; grounding: { context_kind: string; context_id: string; as_of: string; fact_cutoff: string; context_sha256: string; ledger_sha256: string; reference_validation: string; quantitative_validation: string; advisory_only: boolean; limits: string[] } } | null
  source_trace: { run_id: string; model: string | null; provider: string | null; input_sha256: string; prompt_version: string; schema_version: string; usage: Record<string, number> | null; attempts: number }
}
export const managementAI = {
  create: (body: ManagementRequest): Promise<{ data: ManagementRun }> => client.post('/ai-runs/management', body, { timeout: 8000 }),
  get: (id: string): Promise<{ data: ManagementRun }> => client.get(`/ai-runs/management/${encodeURIComponent(id)}`, { timeout: 8000 }),
  list: (project_id: string, as_of: string): Promise<{ data: ManagementRun[] }> => client.get('/ai-runs/management', { params: { project_id, as_of } }),
}
