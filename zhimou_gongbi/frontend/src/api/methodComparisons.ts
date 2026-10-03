/** Frozen-file inspection only: the endpoint does not run models or persist studies. */
import client from './client'
import type { ApiResponse } from '../types'

export interface MethodSource {
  source_kind: string; source_id: string; source_version: unknown; content_sha256: string
  authority?: string; data: Record<string, unknown>
}
export interface MethodFindingSummary {
  queue_total: number; labelled: number; evaluated: number; unknown: number
  label_coverage: number | null; coverage: number | null; queue_evaluation_coverage: number | null
  precision: number | null; recall: number | null; citation_match_rate: number | null
  true_positive: number | null; false_positive: number | null; false_negative: number | null
  unknown_reasons: Record<string, number>
}
export interface MethodOverview {
  method_id: string; queue_total: number; completed: number; failed: number; not_run: number; coverage: number | null
  findings: MethodFindingSummary
  fields: Record<string, { scored: number; strict_accuracy: number | null; [key: string]: unknown }>
  numeric: { value_correct: number; value_total: number; unit_correct: number; unit_total: number }
  refusal: { expected: number; correct: number; over_refused: number; answered_without_basis: number }
  elapsed_ms: number | null; known_elapsed_ms: number | null; timed_items: number
  costs: Array<{ currency: string; amount: string }> | null; costed_items: number
}
export interface MethodQueueRecord {
  sample_id: string; method_id: string; status: 'completed' | 'failed' | 'not_run'; error_code?: string | null
  prediction: Record<string, unknown> | null; field_citations?: Record<string, unknown[]> | null
  findings?: unknown[] | null; execution: Record<string, unknown> | null; input_context_sha256?: string
}
export interface MethodCase {
  sample_id: string; method_id: string; status: string; error_code?: string | null
  fields: Array<{ field: string; status: string; detail: string; expected: unknown; actual: unknown }>
  findings: { status: string; labelled: boolean; reason: string | null; output_support: string
    details?: Array<{ index: number; outcome: string }>; [key: string]: unknown }
  context_sources: MethodSource[]; context_source_validation: 'passed' | 'legacy_unverified'
}
export interface MethodSample {
  sample_id: string; split: string; provenance: Record<string, unknown>; labels: Record<string, unknown>
  images: Array<{ image_id: string; sha256: string }>; contexts: Record<string, unknown>
  finding_labels: { methods?: Record<string, { findings?: unknown[]; [key: string]: unknown }>; [key: string]: unknown } | null
}
export interface MethodInspection {
  schema_version: 'method_comparison_inspect_v1'; project_id: string; read_only: true; persisted: false; can_claim_real_accuracy: false
  comparison: { protocol: string; manifest_sha256: string; methods: MethodOverview[]; queue: MethodQueueRecord[]; cases: MethodCase[]
    real_accuracy_eligibility: Record<string, boolean>; test_sources: Record<string, number>; can_claim_real_accuracy: false; limitations: string[] }
  samples: MethodSample[]
  declarations: { source_and_label_evidence_verified: false; external_execution_verified: false }
  limits: { file_bytes: number; total_body_bytes: number; samples: number; [key: string]: number }
}
export const methodComparisonsApi = {
  inspect: (projectId: string, files: { set: File; manifest: File; results: File }, signal?: AbortSignal) => {
    const body = new FormData()
    body.append('set', files.set); body.append('manifest', files.manifest); body.append('results', files.results)
    return client.post('/method-comparisons/inspect', body, { params: { project_id: projectId }, signal,
      headers: { 'Content-Type': 'multipart/form-data' } }) as Promise<ApiResponse<MethodInspection>>
  },
}
