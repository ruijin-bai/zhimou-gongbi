import type { AINarrative } from '../types'
export function canApplyNarrative(narrative: AINarrative | null | undefined, reportId: string): boolean {
  const g = narrative?.grounding
  return !!g && g.schema_version === 2 && g.claim_rendering === 'frozen_facts_v2' && g.quantitative_validation === 'passed' &&
    g.report_id === reportId && g.can_apply === true && g.status === 'current' && g.reference_validation === 'passed' && g.source_verdict === 'intact'
}
export function narrativeSourceLink(kind: string, sourceId: string): string | null {
  if (kind === 'ledger_snapshot' && /^[a-f\d]{64}$/i.test(sourceId)) return '/project-control/ledger?view=tasks'
  if (!/^[a-f\d]{8}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{12}$/i.test(sourceId)) return null
  if (kind === 'daily_log') return `/daily-logs/${encodeURIComponent(sourceId)}`
  if (kind === 'work_task') return `/project-control/ledger?view=tasks&focus_task_id=${encodeURIComponent(sourceId)}`
  if (['actual_entry', 'ledger_snapshot', 'report_statistic'].includes(kind)) return '/project-control/ledger?view=tasks'
  return null
}
