import test from 'node:test'
import assert from 'node:assert/strict'
import { readManagementAttempt, writeManagementAttempt, checkedManagementRun, sameManagementSelection } from '../src/utils/managementAIAttempt.ts'
const scope = { project_id: 'project', as_of: '2026-10-04', fact_cutoff: '2026-10-05T07:00:00.123456Z', issue_id: null }
test('lost creation receipt retains only IDs and original cutoff across refresh; foreign contexts refused', () => {
  const values = new Map<string, string>(), storage = { getItem: (key: string) => values.get(key) || null, setItem: (key: string, value: string) => values.set(key, value) }
  const attempt = { ownerId: 'actor', body: { ...scope, request_id: 'stable' } }
  writeManagementAttempt(storage, attempt)
  assert.deepEqual(readManagementAttempt(storage, 'actor', { ...scope, fact_cutoff: '2026-10-05T08:00:00Z' }), attempt)
  assert.equal(readManagementAttempt(storage, 'other', scope), null)
  assert.equal(readManagementAttempt(storage, 'actor', { ...scope, issue_id: 'other' }), null)
  assert.equal(sameManagementSelection(scope, { ...scope, fact_cutoff: '2026-10-05T07:00:00.123457Z' }, true), false)
  assert.equal(sameManagementSelection(scope, { ...scope, fact_cutoff: '2026-10-05T08:00:00.123456+01:00' }, true), true)
  assert.equal([...values.values()].some(value => /token|claims|raw_text/.test(value)), false)
})
test('scope, actor, original key, advisory grounding and exact microsecond must all agree', () => {
  const attempt = { ownerId: 'actor', body: { ...scope, request_id: 'stable' }, runId: 'run' }
  const run: any = { id: 'run', project_id: 'project', actor_id: 'actor', request_id: 'stable', capability: 'management_explain', context_kind: 'management_snapshot', selection: scope, state: 'succeeded', output: { grounding: { ...scope, context_kind: 'management_snapshot', advisory_only: true, reference_validation: 'passed', quantitative_validation: 'passed' } } }
  assert.equal(checkedManagementRun(run, scope, attempt), run)
  for (const change of [{ actor_id: 'other' }, { capability: 'report_narrative' }, { request_id: 'new' }, { selection: { ...scope, issue_id: 'other' } }, { output: { grounding: { ...run.output.grounding, advisory_only: false } } }, { output: { grounding: { ...run.output.grounding, fact_cutoff: '2026-10-05T07:00:00.123457Z' } } }]) assert.throws(() => checkedManagementRun({ ...run, ...change }, scope, attempt))
})
