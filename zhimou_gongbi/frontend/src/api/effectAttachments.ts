/** 私有费用凭证：项目鉴权、精确测量与原件摘要，不返回或拼接原始路径。 */
import client from './client'
import type { ApiResponse, SourceKind } from '../types'

export type CostCheckResult = 'consistent' | 'inconsistent' | 'insufficient'
export interface CostAttachmentReviewInput {
  expected_version: number; expected_measurement_sha256: string; expected_byte_sha256: string
  result: CostCheckResult; observed_amount: string | null; observed_currency: string | null
  page_numbers: number[]; verification_basis: string; note: string | null
}
export interface CostAttachmentReview extends Omit<CostAttachmentReviewInput, 'expected_version' | 'expected_measurement_sha256' | 'expected_byte_sha256'> {
  id: string; project_id: string; study_id: string; attachment_id: string; measurement_id: string
  measurement_revision: number; measurement_sha256: string; byte_sha256: string; attachment_sha256: string
  study_version: number; reviewed_by: string; created_at: string; review_sha256: string; current_match?: boolean
}
export interface EffectCostAttachment {
  id: string; project_id: string; study_id: string; measurement_id: string; measurement_revision: number
  measurement_sha256: string; byte_sha256: string; attachment_sha256: string; study_version: number
  uploaded_by: string; source_kind: SourceKind; original_filename: string
  mime_type: 'image/png' | 'image/jpeg' | 'application/pdf'; size_bytes: number; page_count: number
  created_at: string; current_revision?: boolean; original_available?: boolean
  cost_evidence_status: 'attached_unreviewed' | 'human_checked_consistent' | 'inconsistent' | 'insufficient' | 'unavailable' | 'superseded_revision'
  all_reviews: CostAttachmentReview[]; certified_cost: false; verified_actual_cost: null
}
const params = (projectId: string) => ({ project_id: projectId })
const measurementPath = (studyId: string, measurementId: string) => `/effects/studies/${encodeURIComponent(studyId)}/measurements/${encodeURIComponent(measurementId)}/attachments`
export const effectAttachmentsApi = {
  list: (projectId: string, studyId: string, measurementId: string) => client.get(measurementPath(studyId, measurementId), { params: params(projectId) }) as Promise<ApiResponse<EffectCostAttachment[]>>,
  upload: (projectId: string, studyId: string, measurementId: string, file: File, expectedVersion: number, measurementSha256: string) => {
    const form = new FormData()
    form.append('file', file); form.append('expected_version', String(expectedVersion)); form.append('expected_measurement_sha256', measurementSha256)
    return client.post(measurementPath(studyId, measurementId), form, { params: params(projectId), headers: { 'Content-Type': 'multipart/form-data' } }) as Promise<ApiResponse<EffectCostAttachment>>
  },
  review: (projectId: string, attachmentId: string, data: CostAttachmentReviewInput) => client.post(`/effects/attachments/${encodeURIComponent(attachmentId)}/reviews`, data, { params: params(projectId) }) as Promise<ApiResponse<CostAttachmentReview>>,
  download: async (projectId: string, attachment: EffectCostAttachment, isCurrent: () => boolean) => {
    const blob = await client.get(`/effects/attachments/${encodeURIComponent(attachment.id)}/file`, { params: params(projectId), responseType: 'blob' }) as unknown as Blob
    if (!isCurrent()) return
    if (!(blob instanceof Blob)) throw new Error('凭证下载未返回文件，请重试')
    const url = URL.createObjectURL(blob)
    const extension = attachment.mime_type === 'application/pdf' ? '.pdf' : attachment.mime_type === 'image/png' ? '.png' : '.jpg'
    // A readable download name is safe text, never a server filesystem path.
    const filename = attachment.original_filename.replace(/[\x00-\x1f\x7f\\/]/g, '_').slice(0, 220) || `费用凭证${extension}`
    try {
      const link = document.createElement('a'); link.href = url; link.download = filename
      document.body.appendChild(link); link.click(); link.remove()
    } finally { window.setTimeout(() => URL.revokeObjectURL(url), 1000) }
  },
}
