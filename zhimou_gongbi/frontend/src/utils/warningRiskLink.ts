/** Only API-validated local identifiers become a navigation target. */
const uuid = /^[a-f\d]{8}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{12}$/i
export function warningRiskLink(refs: Record<string, unknown> | null | undefined, planVersion?: string | null): string | null {
  const risk = refs?.risk_context as Record<string, unknown> | null | undefined
  const importId = risk?.import_id ?? refs?.import_id ?? planVersion
  const taskId = risk?.p6_task_id ?? refs?.p6_task_id
  if (typeof importId !== 'string' || !uuid.test(importId) || typeof taskId !== 'string' || !uuid.test(taskId)) return null
  const params = new URLSearchParams({ import_id: importId, risk_task_id: taskId })
  if (typeof risk?.as_of === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(risk.as_of)) params.set('as_of', risk.as_of)
  if (typeof risk?.fact_cutoff === 'string' && /^\d{4}-\d{2}-\d{2}T/.test(risk.fact_cutoff)) params.set('fact_cutoff', risk.fact_cutoff)
  return `/project-control/plan/p6?${params}`
}
