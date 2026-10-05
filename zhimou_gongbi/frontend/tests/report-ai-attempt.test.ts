import test from 'node:test'
import assert from 'node:assert/strict'
import { reportAttemptKey, readReportAttempt, writeReportAttempt, checkedReportRun } from '../src/utils/reportAIAttempt.ts'
import type { ReportAIAttempt } from '../src/utils/reportAIAttempt'
import type { ReportAIRun } from '../src/api/reportAIRuns'
const attempt: ReportAIAttempt = { ownerId: 'owner', body: { project_id: 'project', report_kind: 'weekly', report_id: 'report', expected_version: 1, request_id: 'request' } }
const run: ReportAIRun = { id: 'run', actor_id: 'owner', project_id: 'project', capability: 'report_narrative', request_id: 'request', state: 'queued' }
test('durable scoped metadata replays original key/version and stores no report body or credentials', () => {
  const values = new Map<string, string>()
  const storage = { getItem: (key: string) => values.get(key) || null, setItem: (key: string, value: string) => { values.set(key, value) } }
  writeReportAttempt(storage, attempt)
  assert.deepEqual(readReportAttempt(storage, 'owner', 'weekly', 'report'), attempt)
  for (const [owner, kind, report] of [['other', 'weekly', 'report'], ['owner', 'monthly', 'report'], ['owner', 'weekly', 'other']]) assert.equal(readReportAttempt(storage, owner, kind, report), null)
  assert.deepEqual(Object.keys(JSON.parse(values.get(reportAttemptKey('owner', 'weekly', 'report'))!)).sort(), ['body', 'ownerId'])
  assert.throws(() => writeReportAttempt({ setItem: () => { throw new Error('storage unavailable') } }, attempt), /storage unavailable/)
  storage.setItem(reportAttemptKey('owner', 'weekly', 'report'), '{damaged')
  assert.equal(readReportAttempt(storage, 'owner', 'weekly', 'report'), null)
})
test('foreign account/project/capability/request and changed run ID cannot be adopted', () => {
  assert.equal(checkedReportRun(run, attempt), run)
  for (const bad of [{ ...run, actor_id: 'other' }, { ...run, project_id: 'other' }, { ...run, capability: 'capture_extract' }, { ...run, request_id: 'other' }]) assert.throws(() => checkedReportRun(bad, attempt))
  assert.throws(() => checkedReportRun(run, { ...attempt, runId: 'old' }))
})
