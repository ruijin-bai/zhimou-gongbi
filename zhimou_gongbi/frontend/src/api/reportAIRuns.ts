import client from './client'
import type { AINarrative } from '../types'
export interface ReportAIRequest {
  project_id: string; report_id: string; report_kind: 'weekly' | 'monthly'; expected_version: number; request_id: string
}
export interface ReportAIRun {
  id: string; actor_id: string; project_id: string; capability: string; request_id: string
  state: 'queued' | 'running' | 'succeeded' | 'failed'; error_code?: string | null
  output?: AINarrative | null; usage?: Record<string, number> | null
}
export const reportAIRunApi = {
  create: (body: ReportAIRequest): Promise<{ data: ReportAIRun }> => client.post('/ai-runs/report-narrative', body),
  get: (id: string): Promise<{ data: ReportAIRun }> => client.get(`/ai-runs/${encodeURIComponent(id)}`),
  attach: (id: string, expected_version: number): Promise<{ data: { narrative: AINarrative; report_version: number } }> =>
    client.post(`/ai-runs/report-narrative/${encodeURIComponent(id)}/attach`, { expected_version }),
}
