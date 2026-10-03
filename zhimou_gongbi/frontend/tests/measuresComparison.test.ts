import { test } from 'node:test'
import assert from 'node:assert/strict'
import { compareMeasures, inputNumber, measureDecisionSummary } from '../src/utils/measuresComparison.ts'

const measure = (override = {}) => ({ id: 'a', name: '资源增配', productivity: 30, preparationShifts: 1, mobilizationCost: 50, incrementalCostPerShift: 10, basis: '班组确认30m³/作业日；调配1日', ...override })
const input = (override = {}) => ({ remainingQuantity: 90, unit: 'm³', availableShifts: 3, currency: 'NGN', measures: [measure()], ...override })

test('调配时间计入任务窗口，增量日费只按生产作业日，采用摘要保留假设和待确认状态', () => {
  const i = input(), [r] = compareMeasures(i)
  assert.equal(r.productionShifts, 3); assert.equal(r.totalShifts, 4); assert.equal(r.windowGap, 1); assert.equal(r.incrementalCost, 80)
  const summary = measureDecisionSummary(i, r, '批准净实绩推导')!
  assert.match(summary, /待责任人确认/); assert.match(summary, /批准净实绩推导/); assert.match(summary, /80 NGN/); assert.match(summary, /不代表P6节点实际延误/)
})
test('浮点整数附近不多算一整日；大于整数的真实余量仍向上取整', () => {
  assert.equal(compareMeasures(input({ remainingQuantity: 0.3, measures: [measure({ productivity: 0.1, preparationShifts: 0 })] }))[0].totalShifts, 3)
  assert.equal(compareMeasures(input({ remainingQuantity: 3.00001, measures: [measure({ productivity: 1, preparationShifts: 0 })] }))[0].totalShifts, 4)
})
test('缺剩余量、单位、生产率或准备依据不能输出可采用结论，零剩余量是已知', () => {
  for (const partial of [{ remainingQuantity: null }, { unit: '' }, { measures: [measure({ productivity: 0 })] }, { measures: [measure({ preparationShifts: null })] }, { measures: [measure({ basis: '' })] }]) {
    const i = input(partial), [r] = compareMeasures(i)
    assert.equal(r.totalShifts, null); assert.equal(measureDecisionSummary(i, r, '人工输入'), null)
  }
  const [zero] = compareMeasures(input({ remainingQuantity: 0, measures: [measure({ preparationShifts: 0 })] }))
  assert.equal(zero.totalShifts, 0); assert.equal(zero.incrementalCost, 50)
})
test('未知费用或币种不填零；明确零费用和零可用窗口分别可判定', () => {
  assert.equal(compareMeasures(input({ currency: '' }))[0].incrementalCost, null)
  assert.equal(compareMeasures(input({ measures: [measure({ mobilizationCost: null })] }))[0].incrementalCost, null)
  assert.equal(compareMeasures(input({ measures: [measure({ mobilizationCost: 0, incrementalCostPerShift: 0 })] }))[0].incrementalCost, 0)
  assert.equal(compareMeasures(input({ availableShifts: 0 }))[0].windowGap, 4)
  assert.equal(compareMeasures(input({ availableShifts: null }))[0].windowGap, null)
})
test('负量、无限、非整数日和溢出阻止推演，空输入保持null', () => {
  assert.equal(inputNumber(''), null); assert.equal(inputNumber('0'), 0); assert.equal(inputNumber('Infinity'), null)
  for (const partial of [{ remainingQuantity: -1 }, { remainingQuantity: Infinity }, { availableShifts: 1.5 }, { measures: [measure({ preparationShifts: -1 })] }, { measures: [measure({ mobilizationCost: -1 })] }, { remainingQuantity: 1e308, measures: [measure({ productivity: 1e-300 })] }]) assert.equal(compareMeasures(input(partial))[0].totalShifts, null)
})
