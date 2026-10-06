/** 只返回应用已有办理入口；不接受附件或模型提供的跨站目标。 */
export const isContextReturnPath = (value: string) => /^\/(project-control\/(plan(\/p6)?|reports|ledger|progress-value|warnings)|daily-logs(\/[^/?]+)?|review|issues|images|dashboard)(\?|$)/.test(value)
export function withReturnContext(target: string, from: string) {
  if (!isContextReturnPath(target)) throw new Error('办理目标不是应用入口')
  if (!isContextReturnPath(from)) return target
  const separator = target.indexOf('?')
  const path = separator === -1 ? target : target.slice(0, separator)
  const params = new URLSearchParams(separator === -1 ? '' : target.slice(separator + 1))
  params.set('from', from)
  return `${path}?${params}`
}
