/** 固定研判截点的只读交接；不默选多任务，不扩到整个项目。 */
export const validOccurrenceDate = (value: string) => /^\d{4}-\d{2}-\d{2}$/.test(value) &&
  Number.isFinite(Date.parse(value)) && new Date(value).toISOString().slice(0, 10) === value
export const validFactCutoff = (value: string) => validOccurrenceDate(value) ||
  (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?(Z|[+-]\d{2}:\d{2})?$/.test(value) &&
    validOccurrenceDate(value.slice(0, 10)) && Number.isFinite(Date.parse(/(Z|[+-]\d{2}:\d{2})$/.test(value) ? value : `${value}Z`)))
const instant = (value: string) => Date.parse(/(Z|[+-]\d{2}:\d{2})$/.test(value) ? value : `${value}Z`)
const micros = (value: string) => (value.match(/\.(\d+)/)?.[1] || '').padEnd(6, '0').slice(3)
export const sameFactCutoff = (actual: string | null, expected: string) => !expected ? actual === null :
  !!actual && validFactCutoff(actual) && validFactCutoff(expected) &&
    (expected.length === 10 ? instant(actual) === Date.parse(`${expected}T23:59:59.999Z`) && micros(actual) === '999' : instant(actual) === instant(expected) && micros(actual) === micros(expected))

export function taskEvidenceLink(input: { projectId: string; importId: string; taskId: string; asOf: string; factCutoff: string; workTaskIds: string[] }) {
  const ids = [...new Set(input.workTaskIds.filter(Boolean))]
  if (!input.projectId || !input.importId || !input.taskId || !ids.length || ids.length > 200 ||
    !validOccurrenceDate(input.asOf) || !validFactCutoff(input.factCutoff)) return null
  const from = new URLSearchParams({ import_id: input.importId, risk_task_id: input.taskId, as_of: input.asOf, fact_cutoff: input.factCutoff })
  const params = new URLSearchParams({ view: 'tasks', project_id: input.projectId, as_of: input.asOf, fact_cutoff: input.factCutoff, from: `/project-control/plan/p6?${from}` })
  ids.forEach(id => params.append('work_task_id', id))
  return `/project-control/ledger?${params}`
}

export function readTaskEvidenceContext(params: URLSearchParams) {
  const ids = [...new Set(params.getAll('work_task_id'))]
  const fixed = params.has('work_task_id')
  const projectId = params.get('project_id') || ''
  const asOf = params.get('as_of') || ''
  const factCutoff = params.get('fact_cutoff') || ''
  const error = fixed && (!projectId || !ids.length || ids.length > 200 || ids.some(id => !id || id.length > 128) ||
    !validOccurrenceDate(asOf) || !validFactCutoff(factCutoff)) ? '来源任务或研判截点不完整，不能扩大为项目全部实绩。请返回来源重新进入。' : ''
  return { fixed, ids, projectId, asOf, factCutoff, error }
}

/** 页码只属于当前焦点任务，不能挪用其他任务的翻页位置。 */
export function readTaskSourceOffset(params: URLSearchParams, taskId: string) {
  const value = params.get('source_offset')
  if (params.get('focus_task_id') !== taskId || value === null) return { offset: 0, error: '' }
  const offset = Number(value)
  return /^\d+$/.test(value) && Number.isSafeInteger(offset) && offset <= 100000 && offset % 50 === 0
    ? { offset, error: '' } : { offset: 0, error: '来源页码无效，请返回任务清单重新选择；未读取其他页。' }
}

export function taskSourceReturnLink(search: string, taskId: string, offset: number, filters?: { asOf: string; factCutoff: string; includeClosed: boolean }) {
  const params = new URLSearchParams(search)
  params.set('view', 'tasks'); params.set('focus_task_id', taskId); params.set('source_offset', String(offset))
  if (filters) {
    for (const [name, value] of [['as_of', filters.asOf], ['fact_cutoff', filters.factCutoff]]) {
      if (value) params.set(name, value); else params.delete(name)
    }
    params.set('include_closed', String(filters.includeClosed))
  }
  return `/project-control/ledger?${params}`
}
