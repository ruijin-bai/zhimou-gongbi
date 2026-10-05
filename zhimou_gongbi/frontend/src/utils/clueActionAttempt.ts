import type { CaptureRecord } from '../types/capture'
type Common = { ownerId: string; projectId: string; recordId: string; itemId: string }
type Body = { expected_record_version: number; request_id: string }
export type ClueActionAttempt = Common & ({ mode: 'confirm'; body: Body & { title: string; risk_level: 'low' | 'medium' | 'high' | 'critical' } } | { mode: 'reject'; body: Body & { reason: string } })
export const clueAttemptKey = (owner: string, project: string) => `zhimou:clue-action:v1:${owner}:${project}`
export function readClueAttempt(storage: Pick<Storage, 'getItem'>, owner: string, project: string): ClueActionAttempt | null {
  try {
    const value = JSON.parse(storage.getItem(clueAttemptKey(owner, project)) || 'null') as ClueActionAttempt | null
    if (!value || value.ownerId !== owner || value.projectId !== project || !value.recordId || !value.itemId || !value.body?.request_id ||
      !Number.isInteger(value.body.expected_record_version) || value.body.expected_record_version < 1) return null
    return value.mode === 'reject' && typeof value.body.reason === 'string' && !!value.body.reason.trim() ? value :
      value.mode === 'confirm' && typeof value.body.title === 'string' && !!value.body.title.trim() && ['low', 'medium', 'high', 'critical'].includes(value.body.risk_level) ? value : null
  } catch { return null }
}
export function saveClueAttempt(storage: Pick<Storage, 'setItem'>, value: ClueActionAttempt) {
  storage.setItem(clueAttemptKey(value.ownerId, value.projectId), JSON.stringify(value))
}
export function checkedClueReceipt(record: CaptureRecord, attempt: ClueActionAttempt) {
  const item = record.items.find(value => value.id === attempt.itemId)
  if (record.id !== attempt.recordId || record.project_id !== attempt.projectId || record.version <= attempt.body.expected_record_version || !item ||
    (attempt.mode === 'confirm' ? item.state !== 'linked' || !item.issue_id : item.state !== 'rejected_clue' || !!item.issue_id ||
      item.clue_disposition?.decision !== 'rejected' || item.clue_disposition.actor_id !== attempt.ownerId ||
      item.clue_disposition.reason !== attempt.body.reason || item.clue_disposition.request_id !== attempt.body.request_id)) throw new Error('线索办理回执与原请求不一致，请回读原请求核对')
  return item
}
