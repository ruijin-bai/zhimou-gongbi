import client from './client'

export interface EvidenceCitation {
  source_kind: string
  source_id: string
  source_version: string | number | null
  content_sha256: string
  field_path: string
  value: unknown
}
export interface EvidenceSource extends Omit<EvidenceCitation, 'field_path' | 'value'> {
  authority: string
  data: Record<string, unknown>
}
export interface EvidenceFinding {
  code: string
  title: string
  detail: string
  origin: 'rule' | 'ai'
  severity: 'info' | 'warning'
  evidence_basis?: 'records' | 'images' | 'mixed'
  citations: EvidenceCitation[]
  suggestion: { field: 'next_day_plan'; text: string } | null
}
export interface EvidenceReview {
  id: string
  daily_log_id: string
  log_version: number
  work_task_id: string | null
  context_sha256: string
  current_match: boolean
  findings: EvidenceFinding[]
  model_status: string
  model_note: string | null
  provider: string | null
  model_name: string | null
  created_at: string
  review_mode?: 'records' | 'joint_images'
  context_snapshot: {
    as_of: string
    fact_cutoff: string
    sources: EvidenceSource[]
    truncated: boolean
    limits: string[]
    review_mode?: 'records' | 'joint_images'
    record_context_sha256?: string
  }
}
export const evidenceReviewsApi = {
  list: (id: string) => client.get(`/daily-logs/${id}/evidence-reviews`) as Promise<{ data: EvidenceReview[] }>,
  generate: (id: string, expectedVersion: number, useAi = true, reviewMode: 'records' | 'joint_images' = 'records') => client.post(`/daily-logs/${id}/evidence-reviews`, {
    expected_version: expectedVersion, use_ai: useAi, review_mode: reviewMode,
  }) as Promise<{ data: EvidenceReview }>,
}
