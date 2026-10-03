import type { P6RiskResponse } from '../api/p6RiskApi'

type Step = P6RiskResponse['successors'][number]['path'][number]
type TaskMeta = Pick<P6RiskResponse, 'task_code' | 'task_name'> & {
  is_milestone?: boolean | null; milestone_type?: 'start' | 'finish' | null
}
const sameStep = (a: Step, b: Step) => a.predecessor_id === b.predecessor_id && a.successor_id === b.successor_id &&
  a.relation_type === b.relation_type && a.lag_hours === b.lag_hours && a.statement === b.statement
export interface ImpactNode {
  id: string
  label: string
  root: boolean
  milestone: boolean
  milestoneType: 'start' | 'finish' | null
  x: number
  y: number
}

/** A bounded view of complete returned paths, never a schedule or critical-path calculation. */
export function p6ImpactGraph(data: P6RiskResponse, maxNodes = 12) {
  const limit = Number.isFinite(maxNodes) ? Math.max(2, Math.min(24, Math.floor(maxNodes))) : 12
  const names = new Map<string, TaskMeta>([[data.p6_task_id, data], ...data.successors.map(task => [task.p6_task_id, task] as [string, TaskMeta])])
  const nodes = new Set([data.p6_task_id])
  const edges = new Map<string, Step>()
  let invalidPaths = 0
  const candidates = [...data.successors].sort((a, b) => Number(b.is_milestone === true) - Number(a.is_milestone === true))
  for (const task of candidates) {
    let cursor = data.p6_task_id
    const seen = new Set([cursor])
    const pathEdges = new Map<string, Step>()
    const proposed = new Set(nodes)
    let valid = task.path.length > 0
    for (const edge of task.path) {
      const existing = pathEdges.get(edge.relation_id) || edges.get(edge.relation_id)
      if (!edge.relation_id || edge.predecessor_id !== cursor || seen.has(edge.successor_id) ||
        !['FS', 'SS', 'FF', 'SF'].includes(edge.relation_type) ||
        (existing && !sameStep(existing, edge))) valid = false
      proposed.add(edge.predecessor_id); proposed.add(edge.successor_id)
      cursor = edge.successor_id; seen.add(cursor)
      pathEdges.set(edge.relation_id, edge)
    }
    if (cursor !== task.p6_task_id) valid = false
    if (!valid) { invalidPaths++; continue }
    if (proposed.size > limit) continue // Omit the whole path rather than inventing a shortcut.
    for (const id of proposed) nodes.add(id)
    for (const edge of task.path) edges.set(edge.relation_id, { ...edge })
  }
  const depth = new Map([[data.p6_task_id, 0]])
  const queue = [data.p6_task_id]
  for (let i = 0; i < queue.length; i++) {
    for (const edge of edges.values()) {
      if (edge.predecessor_id === queue[i] && !depth.has(edge.successor_id)) {
        depth.set(edge.successor_id, depth.get(queue[i])! + 1); queue.push(edge.successor_id)
      }
    }
  }
  const columns = new Map<number, string[]>()
  for (const id of nodes) {
    const level = depth.get(id) ?? 0
    columns.set(level, [...(columns.get(level) || []), id])
  }
  const height = Math.max(...[...columns.values()].map(ids => ids.length), 1) * 104 + 24
  const result: ImpactNode[] = [...nodes].map(id => {
    const task = names.get(id)
    const level = depth.get(id) ?? 0
    const siblings = columns.get(level)!
    return {
      id, root: id === data.p6_task_id,
      label: task ? [task.task_code, task.task_name].filter(Boolean).join(' · ') || '作业名称待核' : '路径中间作业名称待核',
      milestone: task && 'is_milestone' in task ? task.is_milestone === true : false,
      milestoneType: task?.milestone_type ?? null,
      x: level * 296 + 12,
      y: id === data.p6_task_id ? 34 : (siblings.indexOf(id) + .5) * ((height - 24) / siblings.length) - 30 + 12,
    }
  })
  return {
    nodes: result, edges: [...edges.values()], width: (Math.max(...depth.values()) + 1) * 296 - 72,
    height, omittedSuccessors: data.successors.filter(task => !nodes.has(task.p6_task_id)).length,
    invalidPaths,
  }
}
