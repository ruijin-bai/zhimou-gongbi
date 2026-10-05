import test from 'node:test'
import assert from 'node:assert/strict'
import { readImageAttempt, readImageDecision, writeImageAttempt, writeImageDecision, checkedImageRun, checkedImageDecision } from '../src/utils/imageClueAttempt.ts'
import type { ImageClueAttempt, ImageDecisionAttempt } from '../src/utils/imageClueAttempt.ts'
const scope = { project_id: 'project', image_id: 'image', request_id: 'stable', checks: ['visible_crack'] as const }
test('selected image and human decision keep original keys/body across reload without credentials or output', () => {
  const values = new Map<string, string>(), storage = { getItem: (key: string) => values.get(key) || null, setItem: (key: string, value: string) => values.set(key, value) }
  const attempt: ImageClueAttempt = { ownerId: 'actor', body: { ...scope, checks: ['visible_crack'] } }
  const decision: ImageDecisionAttempt = { ownerId: 'actor', projectId: 'project', imageId: 'image', runId: 'run', index: 0, body: { request_id: 'original-action', decision: 'reject', reason: '人工判断为接缝' } }
  writeImageAttempt(storage, attempt); writeImageDecision(storage, decision)
  assert.deepEqual(readImageAttempt(storage, 'actor', 'project', 'image'), attempt)
  assert.deepEqual(readImageDecision(storage, 'actor', 'project', 'image'), decision)
  for (const ids of [['other', 'project', 'image'], ['actor', 'other', 'image'], ['actor', 'project', 'other']]) {
    assert.equal(readImageAttempt(storage, ...ids as [string, string, string]), null)
    assert.equal(readImageDecision(storage, ...ids as [string, string, string]), null)
  }
  assert.equal([...values.values()].some(value => /token|clues|evidence_text|file_path/.test(value)), false)
})
test('foreign image, original actor/key, advisory output and immutable disposition root must match', () => {
  const attempt: ImageClueAttempt = { ownerId: 'actor', body: { ...scope, checks: ['visible_crack'] }, runId: 'run' }
  const run: any = { id: 'run', project_id: 'project', actor_id: 'actor', request_id: 'stable', capability: 'image_clues', state: 'succeeded', checks: ['visible_crack'], image: { id: 'image', sha256: 'sha' }, output: { advisory_only: true, observation_id: 'obs', image_sha256: 'sha', clues: [{ image_id: 'image', check: 'visible_crack' }] } }
  assert.equal(checkedImageRun(run, 'project', 'image', attempt), run)
  for (const change of [{ project_id: 'other' }, { actor_id: 'other' }, { request_id: 'different' }, { image: { id: 'other' } }, { output: { ...run.output, advisory_only: false } }, { output: { ...run.output, image_sha256: 'different' } }, { output: { ...run.output, clues: [{ image_id: 'other', check: 'visible_crack' }] } }]) assert.throws(() => checkedImageRun({ ...run, ...change }, 'project', 'image', attempt))
  const decision: ImageDecisionAttempt = { ownerId: 'actor', projectId: 'project', imageId: 'image', runId: 'root', index: 0, body: { request_id: 'original-action', decision: 'reject', reason: '原原因' } }
  const receipt: any = { run_id: 'root', clue_index: 0, actor_id: 'actor', request_id: 'original-action', decision: 'reject', reason: '原原因', issue_id: null }
  assert.equal(checkedImageDecision(receipt, decision), receipt)
  for (const change of [{ run_id: 'alias' }, { clue_index: 1 }, { actor_id: 'other' }, { request_id: 'new' }, { reason: '不同原因' }, { issue_id: 'invented' }]) assert.throws(() => checkedImageDecision({ ...receipt, ...change }, decision))
})
