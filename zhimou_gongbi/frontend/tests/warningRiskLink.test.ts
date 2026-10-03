import { test } from 'node:test'
import assert from 'node:assert/strict'
import { warningRiskLink } from '../src/utils/warningRiskLink.ts'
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
