import assert from 'node:assert/strict'
import { test } from 'node:test'
import { isContextReturnPath, withReturnContext } from '../src/utils/returnContext.ts'

test('nested warning to issue handoff preserves the complete task and microsecond return context', () => {
  const task = '/project-control/ledger?view=tasks&work_task_id=a&work_task_id=b&focus_task_id=b&source_offset=50&fact_cutoff=2026-10-01T10%3A12%3A13.123456Z'
  const warning = withReturnContext('/project-control/warnings?warning_id=w', task)
  const issue = new URL(withReturnContext('/issues?issue_id=i', warning), 'http://synthetic')
  const firstReturn = new URL(issue.searchParams.get('from')!, 'http://synthetic')
  assert.equal(firstReturn.searchParams.get('warning_id'), 'w')
  assert.equal(firstReturn.searchParams.get('from'), task)
  const secondReturn = new URL(firstReturn.searchParams.get('from')!, 'http://synthetic')
  assert.deepEqual(secondReturn.searchParams.getAll('work_task_id'), ['a', 'b'])
  assert.equal(secondReturn.searchParams.get('source_offset'), '50')
  assert.equal(secondReturn.searchParams.get('fact_cutoff'), '2026-10-01T10:12:13.123456Z')
})
test('cross-site and malformed return targets are excluded from application navigation', () => {
  for (const bad of ['https://example.com', '//example.com/issues', 'javascript:alert(1)', '/issues/unknown', '/images-bogus', 'issues']) {
    assert.equal(isContextReturnPath(bad), false)
    assert.equal(withReturnContext('/issues?issue_id=i', bad), '/issues?issue_id=i')
    assert.throws(() => withReturnContext(bad, '/issues'), /不是应用入口/)
  }
})
test('image and daily-log returns stay internal and preserve exact focused evidence', () => {
  const image = '/images?focus=synthetic%2Bid&from=%2Fissues%3Fissue_id%3Di'
  const log = new URL(withReturnContext('/daily-logs/synthetic-log', image), 'http://synthetic')
  assert.equal(log.searchParams.get('from'), image)
  assert.equal(isContextReturnPath(image), true)
  assert.equal(new URL(log.searchParams.get('from')!, 'http://synthetic').searchParams.get('focus'), 'synthetic+id')
})

test('workbench handoff returns to the exact queue and numeric cutoffs', () => {
  const from = '/dashboard?queue=association&record_id=r&as_of=2026-10-04&fact_cutoff=2026-10-05T09%3A00%3A00.123456Z'
  const review = new URL(withReturnContext('/review?focus=d', from), 'http://synthetic')
  assert.equal(review.searchParams.get('from'), from)
  assert.equal(isContextReturnPath('/dashboard-bogus'), false)
  assert.equal(isContextReturnPath('/dashboard/unknown'), false)
})
