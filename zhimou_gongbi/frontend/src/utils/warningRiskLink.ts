import { sameFactCutoff, taskEvidenceLink, validFactCutoff, validOccurrenceDate } from './taskEvidenceContext.ts'

type WarningContext = { project_id: string | null; as_of: string | null; fact_cutoff: string | null }
/** Only consistent frozen identifiers and cutoffs become a navigation target. */
const uuid = /^[a-f\d]{8}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{12}$/i
export function warningRiskLink(refs: Record<string, unknown> | null | undefined, planVersion?: string | null, warning?: WarningContext): string | null {
  const risk = refs?.risk_context as Record<string, unknown> | null | undefined
  const importId = risk?.import_id ?? refs?.import_id ?? planVersion
  const taskId = risk?.p6_task_id ?? refs?.p6_task_id
  if (typeof importId !== 'string' || !uuid.test(importId) || typeof taskId !== 'string' || !uuid.test(taskId)) return null
  if ([refs?.import_id, planVersion].some(id => id != null && id !== importId) || (refs?.p6_task_id != null && refs.p6_task_id !== taskId)) return null
  const asOf = risk?.as_of ?? warning?.as_of
  const cutoff = risk?.fact_cutoff ?? warning?.fact_cutoff
  const project = risk?.project_id ?? warning?.project_id
  if (typeof asOf !== 'string' || !validOccurrenceDate(asOf) || typeof cutoff !== 'string' || !validFactCutoff(cutoff)) return null
  if (warning?.as_of && warning.as_of !== asOf) return null
  if (warning?.fact_cutoff && !sameFactCutoff(cutoff, warning.fact_cutoff)) return null
  if (warning?.project_id && warning.project_id !== project) return null
  const params = new URLSearchParams({ import_id: importId, risk_task_id: taskId })
  params.set('as_of', asOf)
  params.set('fact_cutoff', cutoff)
  if (typeof project === 'string' && project) params.set('project_id', project)
  return `/project-control/plan/p6?${params}`
}

export function warningEvidenceLink(refs: Record<string, unknown> | null | undefined, planVersion: string | null, warning: WarningContext): string | null {
  const link = warningRiskLink(refs, planVersion, warning)
  if (!link || !warning.project_id) return null
  const risk = refs?.risk_context as Record<string, unknown> | undefined
  const evidence = risk?.evidence_refs as Record<string, unknown> | undefined
  const ids = evidence?.work_task_ids ?? refs?.work_task_ids
  if (!Array.isArray(ids) || ids.some(id => typeof id !== 'string' || !uuid.test(id))) return null
  const params = new URL(link, 'http://local').searchParams
  return taskEvidenceLink({ projectId: warning.project_id, importId: params.get('import_id')!, taskId: params.get('risk_task_id')!, asOf: params.get('as_of')!, factCutoff: params.get('fact_cutoff')!, workTaskIds: ids })
}
