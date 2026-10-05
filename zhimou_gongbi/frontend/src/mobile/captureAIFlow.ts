import type { LocalCaptureDraft, CaptureItemInput } from '../types/capture'
import type { AIRun } from '../api/aiRuns'

export function aiFingerprint(draft: LocalCaptureDraft) {
  return JSON.stringify([draft.id, draft.date, draft.rawText, draft.items, draft.imageIds, draft.status])
}
export function canApplyAIRun(draft: LocalCaptureDraft, run: AIRun) {
  return run.project_id === draft.projectId && run.actor_id === draft.ownerId && run.state === 'succeeded'
    && draft.aiAttempt?.body.request_id === run.request_id && draft.aiAttempt?.runId === run.id
    && !!run.output?.items.length && !run.output.date_ambiguous && !draft.record && draft.status === 'local_draft'
}
export function applyAIRun(draft: LocalCaptureDraft, run: AIRun): LocalCaptureDraft {
  if (!canApplyAIRun(draft, run)) throw new Error(run.output?.date_ambiguous ? '原话包含多个施工日期，请按日期分别填写' : '该AI草稿不可用于当前输入')
  const items: CaptureItemInput[] = run.output!.items.map(item => ({
    kind: item.kind, description: item.description, quantity: item.quantity ?? null, unit: item.unit ?? null,
    work_task_id: item.work_task_id ?? null, location_text: item.location_text ?? null, process: item.process ?? null,
    workpoint_id: item.workpoint_id ?? null,
  }))
  return { ...draft, items, rawText: draft.aiAttempt!.body.raw_text,
    date: run.output!.occurrence_date || draft.date, parseRunId: run.id, savedAt: new Date().toISOString() }
}
export function aiFailureMessage(code?: string | null) {
  const messages: Record<string, string> = { provider_unavailable: 'AI服务尚未配置', timeout: 'AI处理超时', interrupted: 'AI处理已中断',
    invalid_output: 'AI结果未通过原文校验', provider_error: 'AI服务暂不可用', quota_exceeded: '项目AI日额度已用完' }
  return `${messages[code || ''] || 'AI草稿暂不可用'}，原话已保留，可直接人工填写和提交`
}
