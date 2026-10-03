/** 使用研究：冻结协议、不可变计时、精确版本复核。金额与分钟均保留服务端Decimal字符串。 */
import client from './client'
import type { ApiResponse, SourceKind, UserRole } from '../types'

export type EffectPurpose = 'daily_log' | 'report' | 'review' | 'configuration'
export type TimeField = 'active_minutes' | 'wait_minutes' | 'review_minutes' | 'rework_minutes'
export type AttemptStatus = 'completed' | 'refused' | 'failed' | 'not_run'
export type QualityResult = 'accepted' | 'needs_revision' | 'rejected' | 'insufficient'
export interface EffectParticipant { id: string; full_name: string | null; username: string; role: UserRole }
export interface EffectProtocol { measurement_steps?: string[]; independent_order_control?: boolean; order_arrangement?: string; [key: string]: unknown }
export interface EffectStudyInput {
  title: string; purpose: EffectPurpose; source_kind: SourceKind; work_task_id: string | null
  period_start: string | null; period_end: string | null; participant_ids: string[]
  git_version: string | null; migration_version: string | null; model_version: string | null; prompt_version: string | null
  quality_criteria: string[]; protocol: EffectProtocol
}
export interface EffectStudy extends EffectStudyInput {
  id: string; project_id: string; created_by: string; status: 'draft' | 'frozen' | 'closed'; version: number
  protocol_sha256: string; quality_sha256: string; frozen_by: string | null; frozen_at: string | null
  created_at: string; updated_at: string; source_evidence_status: 'declared_unverified'
}
export interface TimeBasis { kind: 'stopwatch' | 'activity_log' | 'timesheet'; reference: string; note?: string | null }
export interface EffectMeasurementInput {
  expected_version: number; pair_id: string; input_sha256: string; method: 'manual' | 'system'; attempt_status: AttemptStatus
  active_minutes: string | null; wait_minutes: string | null; review_minutes: string | null; rework_minutes: string | null
  time_basis: Partial<Record<TimeField, TimeBasis>>; wall_started_at: string | null; wall_ended_at: string | null
  actual_cost: string | null; currency: string | null; bill_reference: string | null
  fallback_for_id: string | null; output_sha256: string | null; note: string | null
}
export interface EffectReviewInput {
  expected_version: number; expected_measurement_sha256: string; quality_result: QualityResult
  criteria_results: Record<string, boolean | null>; evidence_reference: string | null; note: string | null
}
export interface EffectReview extends Omit<EffectReviewInput, 'expected_version' | 'expected_measurement_sha256'> {
  id: string; measurement_id: string; measurement_revision: number; measurement_sha256: string
  reviewed_by: string; created_at: string; review_sha256: string; study_version: number
}
export interface EffectMeasurement extends Omit<EffectMeasurementInput, 'expected_version'> {
  id: string; study_id: string; project_id: string; logical_id: string; revision: number; study_version: number
  operator_id: string; source_kind: SourceKind; measurement_sha256: string; protocol_sha256: string; quality_sha256: string
  current_revision: boolean; human_labor_minutes: string | null; wall_elapsed_minutes: string | null
  quality_review: EffectReview | null; all_reviews: EffectReview[]; inclusion_exclusion_reasons: string[]
  created_at: string; cost_evidence_status: 'declared_unverified'; verified_actual_cost: null
}
export interface EffectPair {
  pair_id: string; source_kind: SourceKind; comparison_level: 'paired_recorded_unverified' | 'observational' | 'insufficient'
  manual_labor_minutes: string | null; system_attempt_labor_minutes: string | null
  system_workflow_labor_minutes_including_fallback: string | null; observed_difference_minutes: string | null
  recorded_difference_percent: string | null; strict_savings_percent: null; exclusion_reasons: string[]; measurement_ids: string[]
}
export interface EffectSummary {
  study: EffectStudy; queue_count: number; all_revision_count: number
  source_groups: Record<SourceKind, { current_attempt_count: number; all_revision_count: number; statuses: Record<AttemptStatus, number> }>
  pairs: EffectPair[]; declared_amounts_by_currency: Record<string, string | null>; cost_records_with_unknown_currency: number
  duplicate_cost_references: Array<{ currency: string; bill_reference: string; measurement_ids: string[] }>
  verified_actual_cost: null; strict_savings_percent: null; limitations: string[]; evidence_status: 'declared_unverified'
}
const params = (projectId: string) => ({ project_id: projectId })
const path = (studyId: string) => `/effects/studies/${encodeURIComponent(studyId)}`
export const effectsApi = {
  participants: (projectId: string) => client.get('/effects/participants', { params: params(projectId) }) as Promise<ApiResponse<EffectParticipant[]>>,
  listStudies: (projectId: string) => client.get('/effects/studies', { params: params(projectId) }) as Promise<ApiResponse<EffectStudy[]>>,
  createStudy: (projectId: string, data: EffectStudyInput) => client.post('/effects/studies', data, { params: params(projectId) }) as Promise<ApiResponse<EffectStudy>>,
  getStudy: (projectId: string, studyId: string) => client.get(path(studyId), { params: params(projectId) }) as Promise<ApiResponse<EffectStudy>>,
  updateStudy: (projectId: string, studyId: string, data: Omit<EffectStudyInput, 'purpose' | 'source_kind'> & { expected_version: number }) => client.patch(path(studyId), data, { params: params(projectId) }) as Promise<ApiResponse<EffectStudy>>,
  freezeStudy: (projectId: string, studyId: string, expected_version: number) => client.post(`${path(studyId)}/freeze`, { expected_version }, { params: params(projectId) }) as Promise<ApiResponse<EffectStudy>>,
  closeStudy: (projectId: string, studyId: string, expected_version: number) => client.post(`${path(studyId)}/close`, { expected_version }, { params: params(projectId) }) as Promise<ApiResponse<EffectStudy>>,
  measurements: (projectId: string, studyId: string) => client.get(`${path(studyId)}/measurements`, { params: params(projectId) }) as Promise<ApiResponse<EffectMeasurement[]>>,
  addMeasurement: (projectId: string, studyId: string, data: EffectMeasurementInput) => client.post(`${path(studyId)}/measurements`, data, { params: params(projectId) }) as Promise<ApiResponse<EffectMeasurement>>,
  reviseMeasurement: (projectId: string, studyId: string, measurementId: string, data: EffectMeasurementInput & { expected_measurement_sha256: string }) => client.post(`${path(studyId)}/measurements/${encodeURIComponent(measurementId)}/revisions`, data, { params: params(projectId) }) as Promise<ApiResponse<EffectMeasurement>>,
  reviewMeasurement: (projectId: string, studyId: string, measurementId: string, data: EffectReviewInput) => client.post(`${path(studyId)}/measurements/${encodeURIComponent(measurementId)}/reviews`, data, { params: params(projectId) }) as Promise<ApiResponse<EffectReview>>,
  summary: (projectId: string, studyId: string) => client.get(`${path(studyId)}/summary`, { params: params(projectId) }) as Promise<ApiResponse<EffectSummary>>,
  /** 仍走同一鉴权client；blob响应无需解析，下载前再次校验当前账号/项目。 */
  exportStudy: async (projectId: string, studyId: string, format: 'json' | 'csv', isCurrent: () => boolean) => {
    const blob = await client.get(`${path(studyId)}/export`, { params: { ...params(projectId), format }, responseType: 'blob' }) as unknown as Blob
    if (!isCurrent()) return
    if (!(blob instanceof Blob)) throw new Error('导出未返回文件，请重试')
    const url = URL.createObjectURL(blob)
    try {
      const link = document.createElement('a')
      link.href = url; link.download = `使用研究_${studyId.slice(0, 8)}.${format}`
      document.body.appendChild(link); link.click(); link.remove()
    } finally { window.setTimeout(() => URL.revokeObjectURL(url), 1000) }
  },
}
