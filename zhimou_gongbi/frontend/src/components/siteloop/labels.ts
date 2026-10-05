/** 现场闭环界面文案：业务对象状态与类型一律显示中文，不把内部编码暴露给用户 */
export const ISSUE_STATUS_LABEL: Record<string, string> = {
  open: '待派发', dispatched: '待整改', rectifying: '整改中', resolved: '待复查', closed: '已销项', voided: '已作废',
}
export const SUGGESTION_KIND_LABEL: Record<string, string> = {
  duplicate_report: '疑似重复', exceeds_target: '超目标量', outlier_quantity: '产量异常', evidence_date_mismatch: '照片日期不符',
  evidence_reused: '照片重复引用', missing_price: '缺单价', unmapped_task: '未关联计划', partial_allocation: '分配不足',
  value_reconciliation: '产值对账差异', safety_hazard: '疑似隐患', quality_issue: '疑似质量问题', schedule_risk: '进度风险',
}
export const TRIGGER_LABEL: Record<string, string> = { manual: '手动', event: '业务触发', scheduled: '定时', simulation: '仿真初始化' }
export const LOG_STATUS_LABEL: Record<string, string> = { draft: '草稿', pending_review: '待审核', submitted: '已批准入账', returned: '被退回' }
export const SEVERITY_TEXT: Record<string, string> = { critical: '严重', high: '高', medium: '中', low: '低', info: '提示' }

/** 工程量显示：去掉无意义的小数位，保留千分位 */
export const fmtQty = (v: string | number | null | undefined, unit?: string | null) => {
  if (v === null || v === undefined || v === '') return '—'
  const n = Number(v)
  if (Number.isNaN(n)) return String(v)
  return `${n.toLocaleString('zh-CN', { maximumFractionDigits: 2 })}${unit ? ' ' + unit : ''}`
}

/** Agent 工具（只读查询或受控动作）的中文名；未登记的保留原代码。 */
export const TOOL_LABEL: Record<string, string> = {
  list_open_tasks: '在施施工任务', recent_reports_by_user: '本人近期报量', p6_window: 'P6计划窗口', unit_vocabulary: '计量单位词表',
  read_image: '读取照片', vision_model: '视觉识别', open_safety_issues: '未销项安全问题',
  recent_daily_logs: '近期日报', ai_observations: '照片观察记录', open_quality_issues: '未销项质量问题',
  p6_activities: 'P6作业', task_plan_mappings: '任务-作业映射', ledger_actuals: '实绩账本', p6_calendars: 'P6日历', p6_relations: 'P6逻辑关系',
  pending_daily_logs: '待审日报', ledger_history: '账本历史', task_targets: '任务目标量', image_metadata: '照片元数据',
  work_tasks: '施工任务', boq_items: '清单项', weekly_value_records: '周产值台账',
  report_metrics: '报表指标', agent_suggestions: 'AI建议', issues: '问题台账', previous_report_defaults: '上期报告设置', read_report_text: '报告文字',
}
export const toolLabel = (t: string) => TOOL_LABEL[t] || t
