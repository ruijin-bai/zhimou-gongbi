/** Task-level what-if comparison. Inputs are explicit assumptions, never a P6 reschedule. */
export interface MeasureAssumption {
  id: string
  name: string
  productivity: number | null
  preparationShifts: number | null
  mobilizationCost: number | null
  incrementalCostPerShift: number | null
  basis: string
}
export interface ComparisonInput {
  remainingQuantity: number | null
  unit: string
  availableShifts: number | null
  currency: string
  measures: MeasureAssumption[]
}
export interface MeasureResult {
  assumption: MeasureAssumption
  productionShifts: number | null
  totalShifts: number | null
  windowGap: number | null
  incrementalCost: number | null
  errors: string[]
  gaps: string[]
}
const finite = (value: number | null): value is number => value !== null && Number.isFinite(value)
const nonnegative = (value: number | null): value is number => finite(value) && value >= 0
export function inputNumber(value: string): number | null {
  if (!value.trim()) return null
  const number = Number(value)
  return Number.isFinite(number) ? number : null
}

export function compareMeasures(input: ComparisonInput): MeasureResult[] {
  return input.measures.map(assumption => {
    const errors: string[] = [], gaps: string[] = []
    if (!nonnegative(input.remainingQuantity)) errors.push('剩余量须为已知的非负数量')
    if (!input.unit.trim()) errors.push('请先明确工程量单位')
    if (!finite(assumption.productivity) || assumption.productivity <= 0) errors.push('有效生产率须大于零')
    if (!nonnegative(assumption.preparationShifts) || !Number.isInteger(assumption.preparationShifts)) errors.push('准备时间须明确为非负整数作业日')
    if (input.availableShifts !== null && (!nonnegative(input.availableShifts) || !Number.isInteger(input.availableShifts))) errors.push('可用时间须为非负整数作业日')
    if (!assumption.basis.trim()) errors.push('请记录生产率与准备时间的依据')
    for (const [value, label] of [[assumption.mobilizationCost, '单次增量成本'], [assumption.incrementalCostPerShift, '每生产作业日增量成本']] as const) {
      if (value !== null && !nonnegative(value)) errors.push(`${label}须为非负数`)
    }
    if (errors.length) return { assumption, productionShifts: null, totalShifts: null, windowGap: null, incrementalCost: null, errors, gaps }
    const ratio = input.remainingQuantity! / assumption.productivity!
    // Floating-point noise at an exact whole shift must not add a working day.
    const productionShifts = Math.ceil(ratio - Math.min(1e-10, Math.abs(ratio) * Number.EPSILON * 4))
    const totalShifts = productionShifts + assumption.preparationShifts!
    const windowGap = input.availableShifts === null ? null : Math.max(0, totalShifts - input.availableShifts)
    if (input.availableShifts === null) gaps.push('未给可用作业日，不能判断是否满足窗口')
    let incrementalCost: number | null = null
    if (assumption.mobilizationCost === null || assumption.incrementalCostPerShift === null) gaps.push('成本未完整输入，不能比较增量费用')
    else if (!/^[A-Z]{3}$/.test(input.currency.trim())) gaps.push('请填写三位币种代码后比较费用')
    else incrementalCost = assumption.mobilizationCost + assumption.incrementalCostPerShift * productionShifts
    if (!Number.isSafeInteger(totalShifts) || !Number.isFinite(ratio) || (incrementalCost !== null && !Number.isFinite(incrementalCost))) {
      return { assumption, productionShifts: null, totalShifts: null, windowGap: null, incrementalCost: null, errors: ['输入超出可计算范围'], gaps }
    }
    return { assumption, productionShifts, totalShifts, windowGap, incrementalCost, errors, gaps }
  })
}

const format = (value: number) => value.toLocaleString('zh-CN', { maximumFractionDigits: 6 })
export function measureDecisionSummary(input: ComparisonInput, result: MeasureResult, quantityBasis: string): string | null {
  if (result.errors.length || result.totalShifts === null) return null
  const a = result.assumption
  return [
    `处置草案：${a.name}（任务级假设推演，待责任人确认）。`,
    `剩余量 ${format(input.remainingQuantity!)} ${input.unit}；量的依据：${quantityBasis}。`,
    `有效生产率 ${format(a.productivity!)} ${input.unit}/作业日；准备 ${a.preparationShifts} 作业日；依据：${a.basis.trim()}。`,
    `推演生产 ${result.productionShifts} 作业日，总计 ${result.totalShifts} 作业日（整日取整）。`,
    input.availableShifts === null ? '可用作业日未明确，未判断窗口。' : `可用窗口 ${input.availableShifts} 作业日；超出窗口 ${result.windowGap} 作业日。`,
    result.incrementalCost === null ? '增量成本未完整确认，未计算费用。' : `单次增量 ${format(a.mobilizationCost!)}、每生产作业日增量 ${format(a.incrementalCostPerShift!)}；推演合计 ${format(result.incrementalCost)} ${input.currency.trim()}。`,
    '以上不包含全网重排、资源冲突、间歇或日历换算，不代表P6节点实际延误或已实现收益。复查：确认资源到场与有效生产率，按同口径批准实绩更新剩余量，重新核对P6节点。',
  ].join('\n')
}
