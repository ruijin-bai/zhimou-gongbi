import assert from 'node:assert/strict'
import { test } from 'node:test'
import { readTaskEvidenceContext, readTaskSourceOffset, sameFactCutoff, taskEvidenceLink, taskSourceReturnLink, validFactCutoff } from '../src/utils/taskEvidenceContext.ts'
const input = { projectId: 'synthetic-p', importId: 'fixed+batch', taskId: 'selected/task', asOf: '2026-10-01', factCutoff: '2026-10-01T10:12:13.123456Z', workTaskIds: ['first', 'second', 'first'] }
test('handoff retains every distinct task and exact UTC cutoff and return batch/task', () => {
  const link = taskEvidenceLink(input)!, url = new URL(link, 'http://synthetic')
  assert.deepEqual(url.searchParams.getAll('work_task_id'), ['first', 'second'])
  assert.equal(url.searchParams.get('fact_cutoff'), input.factCutoff)
  const from = new URL(url.searchParams.get('from')!, 'http://synthetic')
  assert.equal(from.pathname, '/project-control/plan/p6')
  assert.equal(from.searchParams.get('import_id'), input.importId); assert.equal(from.searchParams.get('risk_task_id'), input.taskId)
  assert.deepEqual(readTaskEvidenceContext(url.searchParams).ids, ['first', 'second'])
})
test('absent or excessive task references cannot expand to a project list', () => {
  assert.equal(taskEvidenceLink({ ...input, workTaskIds: [] }), null)
  assert.equal(taskEvidenceLink({ ...input, workTaskIds: Array.from({ length: 201 }, (_, i) => String(i)) }), null)
  assert.match(readTaskEvidenceContext(new URLSearchParams('work_task_id=&project_id=p')).error, /不能扩大/)
})
test('invalid dates and imprecise malformed timestamps fail visibly', () => {
  for (const value of ['2026-02-30', '2026-10-01T99:10:00Z', '2026/10/01', 'tomorrow']) assert.equal(validFactCutoff(value), false)
  assert.equal(taskEvidenceLink({ ...input, asOf: '2026-02-30' }), null)
})
test('UTC instant equivalence accepts naive UTC and offset but does not round to day', () => {
  assert.equal(sameFactCutoff('2026-10-01T08:12:13.123456', '2026-10-01T10:12:13.123456+02:00'), true)
  assert.equal(sameFactCutoff('2026-10-01T23:59:59.999999', '2026-10-01'), true)
  assert.equal(sameFactCutoff('2026-10-01T10:12:13', '2026-10-01'), false)
  assert.equal(sameFactCutoff('2026-10-01T10:12:13.124Z', input.factCutoff), false)
  assert.equal(sameFactCutoff('2026-10-01T10:12:13.123457Z', input.factCutoff), false)
  assert.equal(sameFactCutoff(null, ''), true)
})
test('ordinary task list remains available without a fixed handoff', () => {
  assert.equal(readTaskEvidenceContext(new URLSearchParams('view=tasks')).fixed, false)
})

test('source return preserves task collection, precise cutoff and second page', () => {
  const original = new URL(taskEvidenceLink(input)!, 'http://synthetic')
  const returned = new URL(taskSourceReturnLink(original.search, 'second', 50), 'http://synthetic')
  assert.deepEqual(returned.searchParams.getAll('work_task_id'), ['first', 'second'])
  assert.equal(returned.searchParams.get('from'), original.searchParams.get('from'))
  assert.equal(returned.searchParams.get('fact_cutoff'), input.factCutoff)
  assert.deepEqual(readTaskSourceOffset(returned.searchParams, 'second'), { offset: 50, error: '' })
  assert.deepEqual(readTaskSourceOffset(returned.searchParams, 'first'), { offset: 0, error: '' })
})
test('invalid source page is refused instead of silently reading page zero', () => {
  for (const value of ['', '-50', '1', '50.0', '100050', 'NaN', '1e2']) {
    assert.match(readTaskSourceOffset(new URLSearchParams({ focus_task_id: 't', source_offset: value }), 't').error, /未读取其他页/)
  }
  assert.equal(readTaskSourceOffset(new URLSearchParams({ focus_task_id: 't', source_offset: '100000' }), 't').error, '')
})
test('ordinary task return carries editable dates and closed-task selection without inventing a fixed task set', () => {
  const returned = new URL(taskSourceReturnLink('?view=tasks', 'ordinary', 50, { asOf: input.asOf, factCutoff: input.factCutoff, includeClosed: true }), 'http://synthetic')
  assert.equal(returned.searchParams.get('as_of'), input.asOf)
  assert.equal(returned.searchParams.get('fact_cutoff'), input.factCutoff)
  assert.equal(returned.searchParams.get('include_closed'), 'true')
  assert.equal(readTaskEvidenceContext(returned.searchParams).fixed, false)
})
