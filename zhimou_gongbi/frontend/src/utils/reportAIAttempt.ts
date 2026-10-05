import type { ReportAIRequest, ReportAIRun } from '../api/reportAIRuns'
export interface ReportAIAttempt { ownerId: string; body: ReportAIRequest; runId?: string; terminal?: boolean }
export const reportAttemptKey = (ownerId: string, kind: string, reportId: string) => `zhimou:report-ai:v1:${ownerId}:${kind}:${reportId}`
export function readReportAttempt(storage: Pick<Storage, 'getItem'>, ownerId: string, kind: string, reportId: string): ReportAIAttempt | null {
  try {
    const value = JSON.parse(storage.getItem(reportAttemptKey(ownerId, kind, reportId)) || 'null') as ReportAIAttempt | null
    const body = value?.body
    return value?.ownerId === ownerId && body?.report_kind === kind && body.report_id === reportId &&
      typeof body.project_id === 'string' && !!body.project_id && typeof body.request_id === 'string' && !!body.request_id &&
      Number.isInteger(body.expected_version) && body.expected_version >= 1 &&
      (value.runId == null || typeof value.runId === 'string') ? value : null
  } catch { return null }
}
export function writeReportAttempt(storage: Pick<Storage, 'setItem'>, value: ReportAIAttempt) {
  // Contains only scope/version/request IDs. No token, raw report body or model output.
  storage.setItem(reportAttemptKey(value.ownerId, value.body.report_kind, value.body.report_id), JSON.stringify(value))
}
export function checkedReportRun(run: ReportAIRun, attempt: ReportAIAttempt) {
  if (run.actor_id !== attempt.ownerId || run.project_id !== attempt.body.project_id || run.request_id !== attempt.body.request_id ||
      run.capability !== 'report_narrative' || (attempt.runId && attempt.runId !== run.id)) throw new Error('AI运行不属于当前账号或报告请求，结果未采用')
  return run
}
