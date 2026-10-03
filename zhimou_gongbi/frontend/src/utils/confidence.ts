/**
 * 识别置信度展示工具
 *
 * 后端在模型未返回置信度时置 null（不编造数字），前端统一在此处
 * 降级为「未评估」，避免在各组件里出现 `null * 100` 的运行时崩溃。
 *
 * ⚠️ 口径提醒：大模型自报的置信度**未经校准**（calibration），
 * 只能用于粗排/参考，不能当作「可信概率」。对外展示时必须带上这一层说明，
 * 否则会给使用者虚假的确定感 —— 现场据此省掉人工核对，风险比不显示更大。
 */
export function formatConfidence(confidence: number | null | undefined): string {
  if (confidence == null || Number.isNaN(confidence)) return '未评估'
  return `${Math.round(confidence * 100)}%`
}

/** 带校准说明的展示文案（用于需要明确口径的位置） */
export function formatConfidenceWithCaveat(confidence: number | null | undefined): string {
  if (confidence == null || Number.isNaN(confidence)) return '置信度未评估（模型未给出）'
  return `置信度 ${formatConfidence(confidence)}（未校准，仅供参考）`
}
