/** AI 观察与字段确认 API —— /api/v1/ai-observations */
import client from './client'

export interface ObservationConfirmation {
  confirmed_value: string | null
  unknown: boolean
  is_modified: boolean
  confirmed_at: string | null
}

export interface AiObservation {
  id: string
  project_id: string | null
  job_id: string
  attempt: number
  primary_image_id: string | null
  input_image_ids: string[]
  input_image_sha256: Record<string, string>
  provider: string | null
  model_name: string | null
  prompt_version: string | null
  prompt_hash: string | null
  fields: Record<string, unknown>
  /** 字段 → 证据影像 id 列表；空数组表示该字段没有可指的证据 */
  field_citations: Record<string, string[]>
  rationale: string | null
  sufficiency: { level?: string; missing?: string[]; note?: string } | null
  contradictions: Array<{ kind?: string; note?: string }>
  suggested_actions: Array<{ kind?: string; note?: string }>
  status: 'pending' | 'confirmed' | 'rejected' | 'failed'
  failure_code: string | null
  failure_reason: string | null
  daily_log_id: string | null
  referenced_at: string | null
  is_referenced: boolean
  created_at: string | null
  confirmations: Record<string, ObservationConfirmation>
}

export interface FieldDecision {
  field_key: string
  confirmed_value?: string | null
  unknown?: boolean
  note?: string
}

export const aiObservationsApi = {
  /** 某影像的**全部**识别尝试（含历史与失败）：证据链不能被"最新一条"糊掉 */
  byImage: (imageId: string) =>
    client.get(`/ai-observations/by-image/${imageId}`) as Promise<{ code: number; data: AiObservation[] }>,

  get: (id: string) =>
    client.get(`/ai-observations/${id}`) as Promise<{ code: number; data: AiObservation }>,

  /** 已确认字段（未确认的不会出现在这里） */
  confirmedValues: (id: string) =>
    client.get(`/ai-observations/${id}/confirmed-values`) as Promise<{
      code: number
      data: Record<string, { value: string | null; unknown: boolean; is_modified: boolean }>
    }>,

  confirm: (id: string, decisions: FieldDecision[]) =>
    client.post(`/ai-observations/${id}/confirm`, { decisions }) as Promise<{
      code: number
      message: string
      data: {
        observation_id: string
        status: string
        confirmed_values: Record<string, string>
        unknown_fields: string[]
        modified_fields: string[]
      }
    }>,

  reject: (id: string, reason: string) =>
    client.post(`/ai-observations/${id}/reject`, { reason }) as Promise<{
      code: number
      message: string
      data: AiObservation
    }>,

  /** 发布前门禁自检：AI 工程量是否已人工确认、单位是否成对 */
  releaseCheck: (id: string) =>
    client.get(`/ai-observations/${id}/release-check`) as Promise<{
      code: number
      data: { releasable: boolean; reason?: string; values?: { quantity_done: string; quantity_unit: string } }
    }>,
}
