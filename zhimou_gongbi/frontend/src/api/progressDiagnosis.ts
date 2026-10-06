/** Provider boundary: inject a reviewed transport; no invented backend endpoint. */
export interface ProgressDiagnosisRequest {
  projectId: string
  baselineId: string
  cutoff: string
  taskId: string
  mode: 'demo' | 'real'
  unit: string
  plannedQuantity: number
  approvedQuantity: number
  sourceIds: string[]
}
export interface ProgressDiagnosisResult {
  projectId: string
  baselineId: string
  cutoff: string
  taskId: string
  facts: Array<{ text: string; sourceIds: string[] }>
  hypotheses: string[]
  actions: string[]
}
export interface ProgressDiagnosisProvider {
  diagnose(request: ProgressDiagnosisRequest, signal: AbortSignal): Promise<ProgressDiagnosisResult>
}
export function validateProgressDiagnosis(result: ProgressDiagnosisResult, request: ProgressDiagnosisRequest) {
  if (!result || ['projectId', 'baselineId', 'cutoff', 'taskId'].some(key => result[key as keyof ProgressDiagnosisResult] !== request[key as keyof ProgressDiagnosisRequest])) throw new Error('诊断上下文不一致，请重新分析。')
  if (!Array.isArray(result.facts) || !Array.isArray(result.hypotheses) || !Array.isArray(result.actions)) throw new Error('诊断结果格式不完整。')
  if (result.facts.some(fact => !fact || typeof fact.text !== 'string' || !Array.isArray(fact.sourceIds) || !fact.sourceIds.length || fact.sourceIds.some(id => !request.sourceIds.includes(id)))) throw new Error('诊断事实缺少有效来源。')
  if ([...result.hypotheses, ...result.actions].some(value => typeof value !== 'string')) throw new Error('诊断建议格式不正确。')
  return result
}
