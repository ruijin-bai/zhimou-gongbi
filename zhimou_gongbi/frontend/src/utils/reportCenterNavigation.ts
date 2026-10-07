export type ReportCenterKind = 'daily' | 'weekly' | 'monthly'

export function reportCenterKind(params: URLSearchParams): ReportCenterKind {
  const kind = params.get('period')
  return kind === 'weekly' || kind === 'monthly' ? kind : 'daily'
}

/** 跨周期保留工程上下文，不能把某份日报/周报ID或模拟字段当作另一个周期的版本。 */
export function reportCenterParams(params: URLSearchParams, kind: ReportCenterKind) {
  const next = new URLSearchParams()
  for (const key of ['date', 'workpoint_id', 'project_id', 'from']) {
    const value = params.get(key)
    if (value) next.set(key, value)
  }
  next.set('mode', 'real')
  next.set('period', kind)
  return next
}
