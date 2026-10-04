import type { TaskCenterItem, TaskPlanMapping } from '../api/factLedger'

export type EvidenceStageId = 'plan' | 'evidence' | 'actual' | 'todo' | 'report'
export interface EvidenceStage {
  id: EvidenceStageId
  title: string
  status: string
  detail: string
  attention: boolean
}

export const taskTodoStatusLabel = (status: string) => ({
  open: '待确认', acknowledged: '已确认', in_progress: '处置中', pending_review: '待复查',
  closed: '已关闭', dismissed: '已排除',
}[status] || '状态待核')

/** 只表达接口已有的独立状态；关联、引用和无待办都不等于业务完成。 */
export function taskEvidenceStages(item: TaskCenterItem, plans: TaskPlanMapping[] = item.plans || []): EvidenceStage[] {
  return [
    { id: 'plan', title: '计划依据', status: plans.length ? `${plans.length} 项P6关联` : '待关联计划',
      detail: item.target_quantity == null ? '目标量待配置' : `任务目标 ${item.target_quantity} ${item.unit || '单位待核'}`,
      attention: !plans.length || item.target_quantity == null || !item.unit },
    { id: 'evidence', title: '现场证据', status: item.evidence.has_evidence ? `${item.evidence.image_count} 张影像引用` : '待补证据',
      detail: `发布账本引用 ${item.evidence.daily_log_count} 份日报；原件可用性需逐笔核对`, attention: !item.evidence.has_evidence },
    { id: 'actual', title: '批准实绩', status: item.actuals.length ? `${item.actuals.length} 组已入账量` : '尚未入账',
      detail: '按计量项、单位和来源分列；回查批准修订', attention: !item.actuals.length },
    { id: 'todo', title: '风险处置', status: item.todos.length ? `${item.todos.length} 项当前待办` : '暂无关联待办',
      detail: item.todos.some(todo => !todo.evidence_sufficient) ? '存在证据不足事项，先核对判断依据' : '查看当前处置与复查状态；不重建历史状态',
      attention: !!item.todos.length },
    { id: 'report', title: '报告交付', status: '待核对报告来源',
      detail: '在周期报告中核对引用、版本和更正影响', attention: false },
  ]
}

export function taskNextAction(item: TaskCenterItem, plans: TaskPlanMapping[] = item.plans || []): { stage: EvidenceStageId; text: string } {
  if (item.todos.length) return { stage: 'todo', text: '跟进关联待办，核对责任、期限与复查结果' }
  if (!plans.length) return { stage: 'plan', text: '核对P6关联；当前不能据此判断计划偏差' }
  if (item.target_quantity == null || !item.unit) return { stage: 'plan', text: '补齐任务目标和单位，再核对实绩' }
  if (!item.evidence.has_evidence) return { stage: 'evidence', text: '核对来源日报与影像引用，补足证据缺口' }
  if (!item.actuals.length) return { stage: 'actual', text: '确认现场记录并独立审批，再发布实绩' }
  if (item.data_gaps.length) return { stage: 'actual', text: '核对数据缺口及已发布来源' }
  return { stage: 'report', text: '核对周期报告是否引用本任务及正确修订' }
}
