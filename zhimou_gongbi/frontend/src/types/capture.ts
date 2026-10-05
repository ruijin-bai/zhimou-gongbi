export type CaptureKind = 'quantity_report' | 'activity_note' | 'safety_clue' | 'quality_clue'
export interface CaptureItemInput {
  id?: string
  state?: string
  kind: CaptureKind
  description: string
  location_text?: string | null
  process?: string | null
  quantity?: string | null
  unit?: string | null
  work_task_id?: string | null
  workpoint_id?: string | null
}
export interface CaptureItem extends CaptureItemInput {
  clue_disposition?: { decision: 'rejected'; reason: string; actor_id: string; at: string; request_id: string } | null
  field_origins?: { ai_run_id: string; fields: Record<string, { origin: string; proposed: string | null; accepted: string | null }> } | null
  id: string
  state: string
  daily_log_id: string | null
  issue_id: string | null
}
export interface CaptureRecord {
  ai_trace?: { run_id: string; model: string | null; provider: string | null; prompt_version: string; schema_version: string; usage: Record<string,number> | null; attempts: number; finished_at: string | null }
  parse_run_id?: string | null
  id: string
  project_id: string
  created_by: string
  version: number
  status: string
  occurrence_date: string
  timezone: string | null
  raw_text?: string | null
  image_ids?: string[]
  source_kind: string
  items: CaptureItem[]
}
export interface CaptureCreate {
  parse_run_id?: string | null
  project_id: string
  client_record_id: string
  occurrence_date: string
  input_channel: 'structured_form' | 'text' | 'keyboard_voice'
  raw_text?: string | null
  image_ids?: string[]
  items: CaptureItemInput[]
}
export interface CaptureAction {
  expected_version: number
  request_id: string
  selected_item_ids: string[]
  items: CaptureItemInput[]
}
export interface CaptureCandidate { id: string; workpoint_id: string; name: string; unit: string | null; assigned: boolean; reason: string }
export interface LocalCaptureDraft {
  id: string
  schema: 1
  ownerId: string
  projectId: string
  clientRecordId: string
  date: string
  rawText: string
  items: CaptureItemInput[]
  imageIds: string[]
  savedAt: string
  legacyKey?: string
  status: 'local_draft' | 'server_draft' | 'pending_receipt' | 'accepted' | 'archived'
  record?: CaptureRecord
  createAttempt?: CaptureCreate
  submitAttempt?: { recordId: string; body: CaptureAction }
  parseRunId?: string
  aiAttempt?: { body: { project_id: string; request_id: string; raw_text: string; occurrence_date: string; workpoint_id?: string | null }; fingerprint: string; runId?: string }
}
