import type { P6Task, P6VarianceResponse } from '../api/p6'
import { sameFactCutoff, validFactCutoff } from './taskEvidenceContext.ts'

export type TriageRow = { task: P6Task; rank: number; category: 'overdue' | 'missing' | 'watch' | 'normal' | 'excluded'; label: string; marker: string }
export type TriageScope = { projectId: string; importId: string; asOf: string; factCutoff: string }
const micros = (value: string) => BigInt(Date.parse(/(?:Z|[+-]\d{2}:\d{2})$/.test(value) ? value : `${value}Z`)) * 1000n + BigInt((value.match(/\.(\d+)/)?.[1] || '').padEnd(6, '0').slice(3))
const finite = (value: unknown) => (typeof value === 'number' || typeof value === 'string' && /^-?\d+(?:\.\d+)?$/.test(value)) && Number.isFinite(Number(value)) ? Number(value) : null

/** 只对同项目/批次/截点的来源排序，不推算关键路径、影响天数或概率。 */
export function p6Triage(tasks: P6Task[], variance: P6VarianceResponse | null, scope: TriageScope) {
  let warning = ''
  const taskIds = new Set(tasks.map(task => task.id))
  const items = variance?.items || []
  if (!variance || variance.project_id !== scope.projectId || variance.import?.id !== scope.importId || variance.as_of !== scope.asOf ||
    !Array.isArray(variance.items) || !variance.fact_cutoff || variance.fact_cutoff.length <= 10 || !validFactCutoff(variance.fact_cutoff) ||
    (scope.factCutoff && !sameFactCutoff(variance.fact_cutoff, scope.factCutoff)) ||
    items.some(item => !item.p6_task_id || !taskIds.has(item.p6_task_id) || item.import_id && item.import_id !== scope.importId) ||
    new Set(items.map(item => item.p6_task_id)).size !== items.length) warning = '进度核对结果未取得或与当前范围不一致；清单只列计划作业，不据此认定没有异常。'
  else if (!variance.import.imported_at || variance.import.imported_at.length <= 10 || !validFactCutoff(variance.import.imported_at) || micros(variance.import.imported_at) > micros(variance.fact_cutoff))
    warning = '此计划在所选已知事实截点尚不可知或导入时间未核定；不使用其关键标记和逾期状态排序。'
  const byId = new Map((warning ? [] : items).map(item => [item.p6_task_id, item]))
  const rows: TriageRow[] = tasks.map(task => {
    if (task.excluded) return { task, rank: 7, category: 'excluded', label: '作业已排除', marker: '不纳入默认核查' }
    const item = byId.get(task.id)
    if (!item || !['lagging', 'no_data', 'on_track', 'ahead'].includes(item.status)) return { task, rank: 4, category: 'missing', label: '核对结果待取得', marker: '关键性未取得' }
    const captured = task.source_status === 'captured' && item.critical_basis === 'p6_export'
    const critical = captured && item.is_critical === true
    const float = captured ? finite(item.total_float_hours) : null
    const exhausted = float !== null && float <= 0
    const marker = critical ? 'P6导出关键标记' : exhausted ? `P6导出总浮时 ${float} 小时` : !captured && (item.is_critical != null || finite(item.total_float_hours) !== null) ? '关键性出处待核' : captured && item.is_critical === false ? 'P6未标为关键' : '关键性未取得'
    if (item.status === 'lagging') return { task, rank: critical ? 0 : exhausted ? 1 : 2, category: 'overdue', label: critical ? '逾期＋关键标记' : exhausted ? '逾期＋浮时用尽' : '逾期未完成', marker }
    if (item.status === 'no_data') return { task, rank: critical || exhausted ? 3 : 4, category: 'missing', label: critical || exhausted ? '重点作业待补实绩依据' : '实绩依据不足', marker }
    if (critical || exhausted) return { task, rank: 5, category: 'watch', label: '计划关注作业', marker }
    return { task, rank: 6, category: 'normal', label: item.status === 'on_track' ? '到期量已完成' : '来源标记超前', marker }
  })
  rows.sort((a, b) => a.rank - b.rank || (a.task.planned_end || '9999').localeCompare(b.task.planned_end || '9999') || a.task.task_code.localeCompare(b.task.task_code) || a.task.id.localeCompare(b.task.id))
  return { rows, warning, preferredTaskId: warning ? tasks.find(task => !task.excluded)?.id : rows.find(row => row.category !== 'excluded')?.task.id }
}
