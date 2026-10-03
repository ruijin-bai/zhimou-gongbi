/** 来源清册 API —— 「这些数据里有多少是真的」的可核查答案 */
import client from './client'
import type { SourceKind } from '../types'

export interface ProvenanceDefinition {
  label: string
  hint: string
  counts_as_real: boolean
}

export interface ProvenanceSummary {
  project_id: string | null
  scope: 'current_project' | 'all_authorized_projects'
  daily_logs: Record<SourceKind, number>
  site_images: Record<SourceKind, number>
  real_totals: { daily_logs: number; site_images: number }
  total: { daily_logs: number; site_images: number }
  definitions: Record<SourceKind, ProvenanceDefinition>
  caveats: string[]
}

export type SourceTargetType = 'work_task' | 'workpoint' | 'p6_task'
export interface SourceMapping {
  id: string; project_id: string; source_system: string; external_id: string; source_version: string
  target_type: SourceTargetType; target_id: string; is_active: boolean; note: string | null
  governance_revision: number; supersedes_id: string | null; confirmed_by: string | null
  confirmed_at: string | null; created_by: string | null; created_at: string | null
  confirmation_status: 'confirmed' | 'legacy_unknown'
}
export interface SourceTarget {
  id: string; name: string | null; code: string | null; workpoint_id: string | null
  unit: string | null; metric_code: string | null; import_id: string | null
}
export interface SourceRevisionInput {
  source_system: string; external_id: string; source_version: string; target_type: SourceTargetType
  target_id: string; note: string; confirmed: true; expected_revision: number; expected_mapping_id: string | null
}

export const provenanceApi = {
  /** 当前授权项目范围内的来源分布（无 project_id 时按全部授权项目） */
  summary: (projectId?: string) =>
    client.get('/provenance/summary', { params: { project_id: projectId } }) as Promise<{
      code: number
      data: ProvenanceSummary
    }>,
  sources: (projectId: string) => client.get('/provenance/sources', { params: { project_id: projectId, include_history: true } }) as Promise<{ code: number; data: { project_id: string; items: SourceMapping[]; scope: 'source_identity_only'; notes: string[] } }>,
  sourceTargets: (projectId: string, targetType: SourceTargetType, q?: string) =>
    client.get('/provenance/sources/targets', { params: { project_id: projectId, target_type: targetType, q } }) as Promise<{ code: number; data: { project_id: string; target_type: SourceTargetType; items: SourceTarget[]; truncated: boolean } }>,
  appendSource: (projectId: string, data: SourceRevisionInput) =>
    client.post('/provenance/sources', data, { params: { project_id: projectId } }) as Promise<{ code: number; data: { mapping: SourceMapping; scope: 'source_identity_only'; notes: string[] } }>,
}
