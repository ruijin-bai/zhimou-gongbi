import type { ConstructionTask } from '../api/factLedger'

/** 整个结果必须属于当前项目，不用过滤坏行来假装正常。 */
export function checkConstructionTasks(items: ConstructionTask[], projectId: string): ConstructionTask[] {
  if (!Array.isArray(items) || items.some(task => !task || typeof task.id !== 'string' || !task.id || task.id.length > 128 ||
    task.project_id !== projectId || typeof task.workpoint_id !== 'string' || !task.workpoint_id || typeof task.process_code !== 'string') ||
    new Set(items.map(task => task.id)).size !== items.length) throw new Error('施工任务结果与当前项目不一致，请重新读取')
  return items
}
export const constructionTaskLabel = (task: ConstructionTask) => [task.process_code, task.process_name].filter(Boolean).join(' · ') || '任务名称待核'
export const constructionTaskPlans = (task: ConstructionTask) =>
  (Array.isArray(task.plans) ? task.plans : []).map(plan => [plan.task_code, plan.task_name].filter(Boolean).join(' · ')).filter(Boolean).join('；')
export const tasksAtWorkpoint = (tasks: ConstructionTask[], workpointId: string) => workpointId ? tasks.filter(task => task.workpoint_id === workpointId) : tasks
