import type { ManagementRequest, ManagementRun, ManagementSelection } from '../api/managementAI'
import { sameFactCutoff, validFactCutoff, validOccurrenceDate } from './taskEvidenceContext.ts'
export interface ManagementAttempt { ownerId: string; body: ManagementRequest; runId?: string; terminal?: boolean }
export const managementAttemptKey = (owner: string, scope: ManagementSelection) => `zhimou:management-ai:v1:${owner}:${scope.project_id}:${scope.as_of}:${scope.issue_id || ''}:${scope.p6_import_id || ''}:${scope.p6_task_id || ''}`
export function sameManagementSelection(a: ManagementSelection, b: ManagementSelection, exactCutoff = false) {
  return a.project_id === b.project_id && a.as_of === b.as_of && (a.issue_id || '') === (b.issue_id || '') &&
    (a.p6_import_id || '') === (b.p6_import_id || '') && (a.p6_task_id || '') === (b.p6_task_id || '') &&
    (!exactCutoff || sameFactCutoff(a.fact_cutoff, b.fact_cutoff))
}
export function readManagementAttempt(storage: Pick<Storage, 'getItem'>, owner: string, scope: ManagementSelection): ManagementAttempt | null {
  try {
    const value = JSON.parse(storage.getItem(managementAttemptKey(owner, scope)) || 'null') as ManagementAttempt | null
    return value?.ownerId === owner && value.body && sameManagementSelection(value.body, scope) &&
      typeof value.body.request_id === 'string' && !!value.body.request_id && validFactCutoff(value.body.fact_cutoff) && validOccurrenceDate(value.body.as_of) &&
      (value.runId == null || typeof value.runId === 'string') ? value : null
  } catch { return null }
}
export function writeManagementAttempt(storage: Pick<Storage, 'setItem'>, value: ManagementAttempt) {
  // Only scope and request IDs. No token, raw records or output.
  storage.setItem(managementAttemptKey(value.ownerId, value.body), JSON.stringify(value))
}
export function checkedManagementRun(run: ManagementRun, selection: ManagementSelection, attempt?: ManagementAttempt) {
  if (run.project_id !== selection.project_id || run.capability !== 'management_explain' || run.context_kind !== 'management_snapshot' ||
    !sameManagementSelection(run.selection, selection, true) || (attempt && (run.actor_id !== attempt.ownerId ||
      run.request_id !== attempt.body.request_id || (attempt.runId && attempt.runId !== run.id)))) throw new Error('解释结果与当前项目、事项或原请求不一致')
  if (run.state === 'succeeded' && (!run.output || run.output.grounding.context_kind !== 'management_snapshot' ||
    !run.output.grounding.advisory_only || run.output.grounding.reference_validation !== 'passed' ||
    run.output.grounding.quantitative_validation !== 'passed' || run.output.grounding.as_of !== selection.as_of ||
    !sameFactCutoff(run.output.grounding.fact_cutoff, selection.fact_cutoff))) throw new Error('解释的冻结来源尚未通过校验')
  return run
}
