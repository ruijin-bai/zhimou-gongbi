import { test } from 'node:test'
import assert from 'node:assert/strict'
import { warningEvidenceLink, warningRiskLink } from '../src/utils/warningRiskLink.ts'
const batch = 'a1000000-0000-0000-0000-000000000001', task = 'b1000000-0000-0000-0000-000000000001'
test('预警定位固定批次、内部作业与两截点，不跳最新批次', () => {
  const link = warningRiskLink({ risk_context: { import_id: batch, p6_task_id: task, as_of: '2026-10-01', fact_cutoff: '2026-10-01T18:00:00Z' } })!
  const url = new URL(link, 'http://local')
  assert.equal(url.searchParams.get('import_id'), batch); assert.equal(url.searchParams.get('risk_task_id'), task)
  assert.equal(url.searchParams.get('fact_cutoff'), '2026-10-01T18:00:00Z')
})
test('历史源系统编号和模型URL不能变成跨站导航目标', () => {
  assert.equal(warningRiskLink({ p6_task_id: 'P6-External-01', import_id: batch }), null)
  assert.equal(warningRiskLink({ p6_task_id: task, import_id: 'https://external.test' }), null)
  assert.equal(warningRiskLink(null), null)
})

const context = { project_id: 'project-a', as_of: '2026-10-01', fact_cutoff: '2026-10-01T18:00:00.123456Z' }
test('旧预警使用自身冻结截点，缺失或冲突时不得默查今天', () => {
  const refs = { import_id: batch, p6_task_id: task }
  assert.equal(warningRiskLink(refs, batch), null)
  const url = new URL(warningRiskLink(refs, batch, context)!, 'http://local')
  assert.equal(url.searchParams.get('fact_cutoff'), context.fact_cutoff)
  assert.equal(url.searchParams.get('project_id'), context.project_id)
  for (const override of [{ as_of: '2026-02-30' }, { fact_cutoff: '2026-10-01T99:00:00Z' }, { project_id: 'other' }, { as_of: '2026-10-02' }]) {
    assert.equal(warningRiskLink({ ...refs, risk_context: { ...context, ...override } }, batch, context), null)
  }
  assert.equal(warningRiskLink({ ...refs, risk_context: { ...context, import_id: task } }, batch, context), null)
})

test('证据回查只读取原任务集合及双截点，分项不能替代任务证据', () => {
  const refs = { import_id: batch, p6_task_id: task, workpoint_id: 'part-a', risk_context: { ...context, evidence_refs: { work_task_ids: [task, task, batch] } } }
  const url = new URL(warningEvidenceLink(refs, batch, context)!, 'http://local')
  assert.deepEqual(url.searchParams.getAll('work_task_id'), [task, batch])
  assert.equal(url.searchParams.get('as_of'), context.as_of)
  assert.equal(url.searchParams.get('fact_cutoff'), context.fact_cutoff)
  assert.equal(url.searchParams.get('view'), 'tasks')
  assert.equal(warningEvidenceLink({ ...refs, risk_context: context }, batch, context), null)
  assert.equal(warningEvidenceLink({ ...refs, risk_context: { ...context, evidence_refs: { work_task_ids: ['invalid'] } } }, batch, context), null)
})
