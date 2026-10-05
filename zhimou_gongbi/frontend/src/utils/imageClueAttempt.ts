import type { ImageCheck, ImageClueAction, ImageClueDecision, ImageClueRequest, ImageClueRun } from '../api/imageClues'
export interface ImageClueAttempt { ownerId: string; body: ImageClueRequest; runId?: string; terminal?: boolean }
export interface ImageDecisionAttempt { ownerId: string; projectId: string; imageId: string; runId: string; index: number; body: ImageClueAction }
const checks: ImageCheck[] = ['edge_protection', 'excavation', 'access', 'material_surface', 'visible_crack', 'work_area']
export const imageAttemptKey = (owner: string, project: string, image: string) => `zhimou:image-clues:v1:${owner}:${project}:${image}`
export const imageDecisionKey = (owner: string, project: string, image: string) => `zhimou:image-clue-decision:v1:${owner}:${project}:${image}`
const validChecks = (value: unknown): value is ImageCheck[] => Array.isArray(value) && value.length > 0 && value.length <= 6 && new Set(value).size === value.length && value.every(check => checks.includes(check))
export function readImageAttempt(storage: Pick<Storage, 'getItem'>, owner: string, project: string, image: string): ImageClueAttempt | null {
  try {
    const value = JSON.parse(storage.getItem(imageAttemptKey(owner, project, image)) || 'null') as ImageClueAttempt | null
    return value?.ownerId === owner && value.body?.project_id === project && value.body.image_id === image &&
      typeof value.body.request_id === 'string' && !!value.body.request_id && validChecks(value.body.checks) ? value : null
  } catch { return null }
}
export function readImageDecision(storage: Pick<Storage, 'getItem'>, owner: string, project: string, image: string): ImageDecisionAttempt | null {
  try {
    const value = JSON.parse(storage.getItem(imageDecisionKey(owner, project, image)) || 'null') as ImageDecisionAttempt | null
    if (!value || value.ownerId !== owner || value.projectId !== project || value.imageId !== image || !value.runId || !Number.isInteger(value.index) || value.index < 0 || !value.body?.request_id) return null
    return value.body.decision === 'reject' && !!value.body.reason?.trim() ? value : value.body.decision === 'confirm' && !!value.body.title?.trim() && ['low', 'medium', 'high', 'critical'].includes(value.body.risk_level || '') ? value : null
  } catch { return null }
}
export function writeImageAttempt(storage: Pick<Storage, 'setItem'>, value: ImageClueAttempt) { storage.setItem(imageAttemptKey(value.ownerId, value.body.project_id, value.body.image_id), JSON.stringify(value)) }
export function writeImageDecision(storage: Pick<Storage, 'setItem'>, value: ImageDecisionAttempt) { storage.setItem(imageDecisionKey(value.ownerId, value.projectId, value.imageId), JSON.stringify(value)) }
export function checkedImageRun(run: ImageClueRun, project: string, image: string, attempt?: ImageClueAttempt) {
  if (run.project_id !== project || run.capability !== 'image_clues' || run.image.id !== image ||
    (attempt && (run.actor_id !== attempt.ownerId || run.request_id !== attempt.body.request_id ||
      (attempt.runId && run.id !== attempt.runId) || [...run.checks].sort().join() !== [...attempt.body.checks].sort().join()))) throw new Error('图像检查回执与原项目、图片或请求不一致')
  if (run.state === 'succeeded' && (!run.output?.advisory_only || run.output.image_sha256 !== run.image.sha256 ||
    !run.output.observation_id || run.output.clues.some(clue => clue.image_id !== image || !run.checks.includes(clue.check)))) throw new Error('图像线索出处核对失败')
  return run
}
export function checkedImageDecision(value: ImageClueDecision, attempt: ImageDecisionAttempt) {
  if (value.run_id !== attempt.runId || value.clue_index !== attempt.index || value.actor_id !== attempt.ownerId ||
    value.request_id !== attempt.body.request_id || value.decision !== attempt.body.decision ||
    (value.decision === 'confirm' ? !value.issue_id : !!value.issue_id || value.reason !== attempt.body.reason)) throw new Error('图像线索办理回执与原请求不一致')
  return value
}
