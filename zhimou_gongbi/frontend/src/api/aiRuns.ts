import { captureRequest } from './captureRecords'
import type { CaptureItemInput } from '../types/capture'
export interface CaptureAIRequest { project_id: string; request_id: string; raw_text: string; occurrence_date: string; workpoint_id?: string | null }
export interface CaptureAIItem extends CaptureItemInput {
  reliability: 'high' | 'needs_review' | 'insufficient'
  task_candidates: { task_id: string; reason_codes: string[]; name?: string; workpoint_id?: string; unit?: string | null; assigned?: boolean }[]
  clarifications: string[]
}
export interface AIRun {
  id: string; project_id: string; actor_id: string; request_id: string
  state: 'queued' | 'running' | 'succeeded' | 'failed'; error_code?: string | null
  attempts: number; elapsed_ms?: number | null; usage?: Record<string, number> | null
  output?: { items: CaptureAIItem[]; occurrence_date: string | null; date_ambiguous: boolean; empty_message: string | null; duplicate_suspects?: string[] } | null
}
export interface AIBudget {
  enabled: boolean; version: number; daily_calls: number; daily_reserved_tokens: number
  used_calls_or_reservations: number; reserved_tokens: number; day: string; timezone: string; token_basis: string
}
export const aiRunApi = {
  create: (token: string, body: CaptureAIRequest) => captureRequest<AIRun>(token, '/ai-runs/capture', 'POST', body),
  get: (token: string, id: string) => captureRequest<AIRun>(token, `/ai-runs/${encodeURIComponent(id)}`),
  budget: (token: string, projectId: string) => captureRequest<AIBudget>(token, `/ai-runs/budget/${encodeURIComponent(projectId)}`),
  updateBudget: (token: string, projectId: string, body: { expected_version: number; enabled: boolean; daily_calls: number; daily_reserved_tokens: number }) =>
    captureRequest<AIBudget>(token, `/ai-runs/budget/${encodeURIComponent(projectId)}`, 'PUT', body),
}
