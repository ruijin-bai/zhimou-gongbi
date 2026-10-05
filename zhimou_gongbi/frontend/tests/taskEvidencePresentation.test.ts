import assert from 'node:assert/strict'
import { test } from 'node:test'
import type { TaskCenterItem, TaskPlanMapping } from '../src/api/factLedger.ts'
import { taskEvidenceStages, taskNextAction, taskTodoStatusLabel } from '../src/utils/taskEvidencePresentation.ts'

const item: TaskCenterItem = {
  work_task_id: 'synthetic-task', project_id: 'synthetic-project', workpoint_id: 'synthetic-wp',
  process_code: 'FILL', process_name: '合成填筑任务', metric_code: 'quantity', unit: 'm³',
  status: 'open', source_kind: 'synthetic', target_quantity: null, plans: [],
  actuals: [], actual_total: null, evidence: { daily_log_count: 0, image_count: 0, has_evidence: false },
  todos: [], report_hint: '', data_gaps: [],
}
const plan: TaskPlanMapping = { mapping_id: 'm', import_id: 'batch', p6_task_id: 'p6', task_code: 'P6-01', task_name: '合成计划', allocation_ratio: .5 }

test('absence of actuals, targets, references and warnings remains distinct from zero or completion', () => {
  const stages = taskEvidenceStages(item)
  assert.equal(stages.find(s => s.id === 'plan')?.detail, '目标量待配置')
  assert.equal(stages.find(s => s.id === 'actual')?.status, '尚未入账')
  assert.equal(stages.find(s => s.id === 'todo')?.status, '暂无关联待办')
  assert.equal(stages.find(s => s.id === 'report')?.status, '待核对报告来源')
  assert.equal(taskNextAction(item).stage, 'plan')
})

test('published zero is a valid ledger group and does not become missing actual', () => {
  const value = { ...item, plans: [plan], target_quantity: 100, evidence: { ...item.evidence, has_evidence: true },
    actuals: [{ metric_code: 'quantity', unit: 'm³', net_quantity: 0, entry_count: 2, source_kind: 'synthetic' }] }
  assert.equal(taskEvidenceStages(value).find(s => s.id === 'actual')?.status, '1 组已入账量')
  assert.equal(taskNextAction(value).stage, 'report')
})

test('mixed units and provenance stay independent groups without calculating a total or progress rate', () => {
  const value = { ...item, actuals: [
    { metric_code: 'quantity', unit: 'm³', net_quantity: 60, entry_count: 1, source_kind: 'real_capture' },
    { metric_code: 'quantity', unit: 'm³', net_quantity: 30, entry_count: 1, source_kind: 'synthetic' },
    { metric_code: 'area', unit: 'm²', net_quantity: 20, entry_count: 1, source_kind: 'legacy_unknown' },
  ] }
  const before = structuredClone(value)
  assert.equal(taskEvidenceStages(value).find(s => s.id === 'actual')?.status, '3 组已入账量')
  assert.deepEqual(value, before)
})

test('evidence presence means references only, not verified originals or report delivery', () => {
  const stages = taskEvidenceStages({ ...item, evidence: { has_evidence: true, daily_log_count: 1, image_count: 2 } })
  assert.equal(stages.find(s => s.id === 'evidence')?.status, '1 份来源日报')
  assert.match(stages.find(s => s.id === 'evidence')!.detail, /可选影像 2 张/)
  assert.equal(stages.find(s => s.id === 'report')?.status, '待核对报告来源')
})

test('no photos never creates attention or a supplement-evidence action', () => {
  const value = { ...item, plans: [plan], target_quantity: 100,
    actuals: [{ metric_code: 'quantity', unit: 'm³', net_quantity: 80, entry_count: 1, source_kind: 'synthetic' }] }
  assert.equal(taskEvidenceStages(value).find(s => s.id === 'evidence')?.attention, false)
  assert.equal(taskNextAction(value).stage, 'report')
})

test('a current pending recheck stays open and insufficient evidence is explicit', () => {
  const value = { ...item, todos: [{ id: 'w', title: '合成预警', severity: 'critical', status: 'pending_review', evidence_sufficient: false }] }
  assert.equal(taskNextAction(value).stage, 'todo')
  assert.match(taskEvidenceStages(value).find(s => s.id === 'todo')!.detail, /证据不足/)
  assert.equal(taskTodoStatusLabel('pending_review'), '待复查')
  assert.equal(taskTodoStatusLabel('unrecognized'), '状态待核')
})

test('plan association alone never supplies a missing target or unit', () => {
  assert.match(taskNextAction(item, [plan]).text, /目标和单位/)
  const value = { ...item, target_quantity: 0, unit: null }
  assert.match(taskEvidenceStages(value, [plan])[0].detail, /0 单位待核/)
  assert.equal(taskEvidenceStages(value, [plan])[0].attention, true)
})
