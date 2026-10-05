import test from 'node:test'
import assert from 'node:assert/strict'
import { readClueAttempt, saveClueAttempt, checkedClueReceipt } from '../src/utils/clueActionAttempt.ts'
const attempt: any = { ownerId: 'manager', projectId: 'project', recordId: 'capture', itemId: 'item', mode: 'reject', body: { expected_record_version: 2, request_id: 'stable', reason: '现场复核为接缝' } }
test('reload retains original reason/version/key without token and rejects foreign or malformed context', () => {
  const values = new Map<string, string>(), storage = { getItem: (key: string) => values.get(key) || null, setItem: (key: string, value: string) => values.set(key, value) }
  saveClueAttempt(storage, attempt); assert.deepEqual(readClueAttempt(storage, 'manager', 'project'), attempt)
  assert.equal(readClueAttempt(storage, 'other', 'project'), null); assert.equal(readClueAttempt(storage, 'manager', 'other'), null)
  assert.ok(![...values.values()].join().includes('token'))
  for (const change of [{ mode: 'approve' }, { body: { ...attempt.body, expected_record_version: 0 } }, { body: { ...attempt.body, reason: ' ' } }]) {
    saveClueAttempt(storage, { ...attempt, ...change }); assert.equal(readClueAttempt(storage, 'manager', 'project'), null)
  }
})
test('only original request disposition proves human refusal receipt; no Issue or unchanged version accepted', () => {
  const item: any = { id: 'item', state: 'rejected_clue', issue_id: null, clue_disposition: { decision: 'rejected', actor_id: 'manager', request_id: 'stable', reason: attempt.body.reason } }
  const record: any = { id: 'capture', project_id: 'project', version: 3, items: [item] }
  assert.equal(checkedClueReceipt(record, attempt), item)
  for (const change of [{ id: 'other' }, { project_id: 'other' }, { version: 2 }, { items: [{ ...item, issue_id: 'issue' }] }, { items: [{ ...item, clue_disposition: { ...item.clue_disposition, actor_id: 'other' } }] }, { items: [{ ...item, clue_disposition: { ...item.clue_disposition, reason: 'changed' } }] }]) assert.throws(() => checkedClueReceipt({ ...record, ...change }, attempt))
})
