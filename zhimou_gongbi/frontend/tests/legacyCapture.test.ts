import assert from 'node:assert/strict'
import { test } from 'node:test'
import { adaptLegacy, legacyDraft } from '../src/mobile/legacyCapture.ts'
const owner = 'owner', project = 'project'
const last = { workpointId: 'point', date: '2026-10-01', taskId: '' }
const item = { v: 1, ownerId: owner, projectId: project, ...last, status: 'draft', imageIds: [], values: { process: '填筑', completion: '现场情况', quantity_done: '0', quantity_unit: 'm3' } }
const key = `zhimou:mobile:daily:${JSON.stringify([owner, project, last.workpointId, last.date, ''])}`
function read(source = item) { return (name: string) => name === key ? JSON.stringify(source) : name === `zhimou:mobile:daily-last:${JSON.stringify([owner, project])}` ? JSON.stringify(last) : null }

test('known v1 offline draft automatically adapts without fake task, photo, resources or zero fill', () => {
  const found = legacyDraft(owner, project, read()), before = JSON.stringify(found)
  const draft = adaptLegacy(found, [], () => 'new-id')!
  assert.equal(draft.items[0].quantity, '0')
  assert.equal(draft.items[0].work_task_id, null)
  assert.equal(draft.date, '2026-10-01')
  assert.deepEqual(draft.imageIds, [])
  assert.equal(draft.legacyKey, key)
  assert.equal(JSON.stringify(found), before)
})
test('missing quantity stays unknown and does not become zero', () => {
  const draft = adaptLegacy(legacyDraft(owner, project, read({ ...item, values: { ...item.values, quantity_done: '' } })), [], () => 'new')!
  assert.equal(draft.items[0].kind, 'activity_note')
  assert.equal(draft.items[0].quantity, null)
})
test('already received or server-backed legacy record never makes a duplicate new capture', () => {
  const found = legacyDraft(owner, project, read())!
  const captured = adaptLegacy(found, [], () => 'new')!
  assert.equal(adaptLegacy(found, [{ ...captured, status: 'accepted' }], () => 'other'), null)
  assert.equal(adaptLegacy({ ...found, item: { ...found.item, logId: 'existing-server-log' } }, [], () => 'other'), null)
})
test('foreign owner/project and unknown schema stay private and unchanged', () => {
  assert.equal(legacyDraft(owner, project, read({ ...item, ownerId: 'other' })), null)
  assert.equal(legacyDraft(owner, project, read({ ...item, projectId: 'other' })), null)
  assert.equal(legacyDraft(owner, project, read({ ...item, v: 7 })), null)
})
