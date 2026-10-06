export const automationTasks = [
  { id: 'capture', name: '现场资料整理', icon: 'report', description: '整理照片、语音与现场记录，保留来源，输出待核对观察。', output: '现场感知 / 结构化观察', trigger: '新资料到达', rule: '采集规则 V3', downstream: '观察核对后可用于任务关联与日报整理。' },
  { id: 'matching', name: '施工任务关联', icon: 'link', description: '按工点与工程结构推荐候选任务，多候选交由人工确认。', output: '现场感知 / 候选任务', trigger: '新资料到达', rule: '关联规则 V3', downstream: '人工确认任务后，日报和工程证据使用同一归属。' },
  { id: 'daily', name: '日报草稿整理', icon: 'report', description: '新资料到达后整理日报草稿，保留人工修改，缺项交由人员核对。', output: '智能工作台 / 日报草稿', trigger: '新资料到达', rule: '日报规则 V3', downstream: '日报确认后可进入周月汇总；批准实绩更新后触发进度分析。' },
  { id: 'period', name: '周报与月报汇总', icon: 'progress', description: '按项目周期整理报告；正式工程量使用批准实绩，待确认量单列。', output: '智能报告 / 汇总草稿', trigger: '周期截止', rule: '汇总规则 V3', downstream: '复核后进入原报告交付流程，保留来源和修订版本。' },
  { id: 'analysis', name: '安质与进度分析', icon: 'shield', description: '依据核对记录与批准实绩形成风险线索、偏差及待核查建议。', output: '安质研判 / 进度洞察', trigger: '批准实绩更新', rule: '分析规则 V3', downstream: '分析建议进入人工核查，不自动认定原因或改写正式计划。' },
  { id: 'evidence', name: '工程证据归集', icon: 'folder', description: '归集报告引用与来源版本，检查资料包缺项，保留证据链。', output: '工程证据库 / 待核对资料包', trigger: '报告版本更新', rule: '证据规则 V3', downstream: '资料包完整性检查后，由原业务流程办理冻结与交付。' },
] as const
export type TaskId = typeof automationTasks[number]['id']
export type TaskConfig = {
  trigger: string; batch: string; scope: string; rule: string; model: string;
  service: 'ready' | 'missing' | 'error'; mapping: boolean; reviewer: string;
  suggest: boolean; updateDraft: boolean; createTodo: boolean;
  timeout: string; retries: string; budget: string; pausePolicy: string; variant: string;
}
export type TrialState = 'success' | 'waiting' | 'failed' | 'stale'
export type TrialRecord = { id: string; taskId: TaskId; time: string; sample: string; status: TrialState; fingerprint: string; messages: string[] }
export const samples = ['正常资料', '缺少数量依据', '人工修改冲突', '重复来源与单位冲突', '服务异常', '输入版本已更新'] as const
export type Sample = typeof samples[number]
export function initialConfigs(): Record<TaskId, TaskConfig> {
  return Object.fromEntries(automationTasks.map(t => [t.id, {
    trigger: t.trigger, batch: '2', scope: '当前项目 · 全部分项', rule: t.rule,
    model: t.id === 'capture' ? '影像与语音服务 · 示例' : '项目默认文本服务 · 示例',
    service: t.id === 'analysis' ? 'error' : 'ready', mapping: t.id !== 'daily', reviewer: '项目核对员 · 示例',
    suggest: true, updateDraft: true, createTodo: true, timeout: '120', retries: '2', budget: '',
    pausePolicy: '停止新任务，当前任务保留结果待核对', variant: t.id === 'period' ? '施工周报' : '进度分析',
  }])) as Record<TaskId, TaskConfig>
}
export function configErrors(c: TaskConfig): string[] {
  const result: string[] = []
  if (c.service !== 'ready') result.push(c.service === 'error' ? '模型服务异常' : '模型服务待接入')
  if (!c.mapping) result.push('工程映射待确认')
  if (!c.reviewer.trim()) result.push('人工接管角色待指定')
  if (!c.rule.trim()) result.push('引用规则待指定')
  if (!c.suggest && !c.updateDraft && !c.createTodo) result.push('至少选择一项允许操作')
  for (const [key, min, max, label] of [['batch', 0, 60, '合并时间'], ['timeout', 10, 600, '执行超时'], ['retries', 0, 5, '重试次数']] as const) {
    const n = Number(c[key]); if (!c[key].trim() || !Number.isInteger(n) || n < min || n > max) result.push(`${label}须为${min}—${max}的整数`)
  }
  if (c.budget !== '' && (!Number.isFinite(Number(c.budget)) || Number(c.budget) <= 0)) result.push('预算须为正数，留空表示未配置')
  return result
}
export function simulateTask(c: TaskConfig, sample: Sample): { status: TrialState; messages: string[] } {
  const errors = configErrors(c)
  if (errors.length) return { status: 'failed', messages: errors }
  if (sample === '服务异常') return { status: 'failed', messages: ['示例服务返回异常；输出未写入，按重试策略交人工处理。'] }
  if (sample === '输入版本已更新') return { status: 'stale', messages: ['输入从示例V1更新为V2；旧结果作废，不覆盖新草稿。'] }
  if (sample === '缺少数量依据') return { status: 'waiting', messages: ['施工描述可整理；工程量缺少测量依据，保留待补，不补零。', c.createTodo ? '拟创建补充待办，交项目核对员处理。' : '未允许创建待办；在结果中保留缺项提示。'] }
  if (sample === '人工修改冲突') return { status: 'waiting', messages: ['人工原文保持不变，新建议并列展示，等待人工选择。'] }
  if (sample === '重复来源与单位冲突') return { status: 'waiting', messages: ['同一来源仅保留一次；m³与t的记录不相加，单位冲突单独核查。'] }
  return { status: 'success', messages: [c.suggest ? '拟生成带来源的整理建议。' : '未允许生成建议。', c.updateDraft ? '拟更新待核对草稿，保留人工修改与原版本。' : '未允许更新草稿，仅预览结果。', '模拟检查完成；未调用模型、写入报告或执行审批。'] }
}
export function canEnable(c: TaskConfig, saved: TaskConfig, checked: string, trial?: TrialRecord, impact = false) {
  const fingerprint = JSON.stringify(c)
  return configErrors(c).length === 0 && fingerprint === JSON.stringify(saved) && checked === fingerprint && trial?.fingerprint === fingerprint && trial.status === 'success' && impact
}
export function validConfigs(value: unknown): value is Record<TaskId, TaskConfig> {
  if (!value || typeof value !== 'object') return false
  const all = value as Record<TaskId, TaskConfig>
  const defaults = initialConfigs()
  return automationTasks.every(({ id }) => {
    const c = all[id]
    return !!c && typeof c === 'object' && Object.entries(defaults[id]).every(([key, val]) => typeof c[key as keyof TaskConfig] === typeof val) && ['ready', 'missing', 'error'].includes(c.service)
  })
}
