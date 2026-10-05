import assert from 'node:assert/strict'
import { test } from 'node:test'
import { submitCapture } from '../src/mobile/captureFlow.ts'
import type { CaptureCreate, CaptureRecord, LocalCaptureDraft } from '../src/types/capture.ts'

const draft = (): LocalCaptureDraft => ({ id: 'local', schema: 1, ownerId: 'author', projectId: 'project', clientRecordId: 'stable-create-key',
  date: '2026-10-01', rawText: '', items: [{ kind: 'quantity_report', description: 'Fill', quantity: '0', unit: 'm3' }],
  imageIds: [], savedAt: '', status: 'local_draft' })
function receiver() {
  let record: CaptureRecord | null = null
  let creates = 0, submits = 0
  const api = {
    async byClientId() { if (!record) throw Object.assign(new Error('none'), { status: 404 }); return structuredClone(record) },
    async create(_token: string, body: CaptureCreate) {
      creates++
      record = { id: 'record', project_id: body.project_id, created_by: 'author', version: 1, status: 'draft',
        occurrence_date: body.occurrence_date, timezone: 'Africa/Lagos', raw_text: body.raw_text, image_ids: body.image_ids,
        source_kind: 'synthetic', items: body.items.map((item, i) => ({ ...item, id: `item${i}`, state: 'draft', daily_log_id: null, issue_id: null })) }
      return structuredClone(record)
    },
    async patch() { throw new Error('Unexpected patch') },
    async submit() {
      submits++
      record = { ...record!, version: 2, status: 'committed', items: record!.items.map(item => ({ ...item, state: 'pending_mapping' })) }
      return structuredClone(record)
    },
  }
  return { api, counts: () => ({ creates, submits }) }
}

test('one action accepts no-photo zero, persists stable keys before writes, and never stores token', async () => {
  const { api, counts } = receiver()
  const saves: LocalCaptureDraft[] = []
  const result = await submitCapture(draft(), 'not-stored-token', api, async value => { saves.push(value) }, () => true, () => 'stable-submit-key')
  assert.equal(result.status, 'accepted')
  assert.deepEqual(counts(), { creates: 1, submits: 1 })
  assert.equal(saves[0].createAttempt?.client_record_id, 'stable-create-key')
  assert.equal(saves.find(value => value.submitAttempt)?.submitAttempt?.body.request_id, 'stable-submit-key')
  assert.equal(saves[0].createAttempt?.items[0].quantity, '0')
  assert.deepEqual(saves[0].createAttempt?.image_ids, [])
  assert.ok(!JSON.stringify(saves).includes('not-stored-token'))
})

test('lost creation response queries same client receipt without creating a second record', async () => {
  const { api, counts } = receiver()
  let last = draft(), lose = true
  const create = api.create
  api.create = async (token, body) => { const record = await create(token, body); if (lose) { lose = false; throw new Error('response lost') } return record }
  const save = async (value: LocalCaptureDraft) => { last = value }
  await assert.rejects(submitCapture(last, 'token', api, save, () => true, () => 'request'), /lost/)
  assert.equal(last.status, 'pending_receipt')
  const result = await submitCapture(last, 'token', api, save, () => true, () => 'request')
  assert.equal(result.status, 'accepted')
  assert.deepEqual(counts(), { creates: 1, submits: 1 })
})

test('lost submission response replays immutable body and key after reload', async () => {
  const { api, counts } = receiver()
  let last = draft(), lose = true
  const submit = api.submit
  const bodies: unknown[] = []
  const wrapped = { ...api, submit: async (_token: string, _id: string, body: unknown) => {
    bodies.push(structuredClone(body)); const result = await submit()
    if (lose) { lose = false; throw new Error('response lost') } return result
  } }
  const save = async (value: LocalCaptureDraft) => { last = value }
  await assert.rejects(submitCapture(last, 'token', wrapped, save, () => true, () => 'persisted-key'), /lost/)
  assert.equal(last.status, 'pending_receipt')
  const loaded = JSON.parse(JSON.stringify(last)) as LocalCaptureDraft
  const result = await submitCapture(loaded, 'token', wrapped, save, () => true, () => 'different-key')
  assert.equal(result.status, 'accepted')
  assert.deepEqual(bodies[0], bodies[1])
  assert.equal(counts().creates, 1)
})

test('account/project switch during request cannot claim success or write foreign receipt', async () => {
  const { api } = receiver()
  let active = true
  const create = api.create
  api.create = async (token, body) => { const result = await create(token, body); active = false; return result }
  const saves: LocalCaptureDraft[] = []
  const result = await submitCapture(draft(), 'token', api, async value => { saves.push(value) }, () => active, () => 'key')
  assert.notEqual(result.status, 'accepted')
  assert.equal(saves.length, 1)
})

test('foreign server response is rejected and local storage failure does not falsely succeed', async () => {
  const { api } = receiver()
  const create = api.create
  api.create = async (token, body) => ({ ...await create(token, body), project_id: 'other-project' })
  await assert.rejects(submitCapture(draft(), 'token', api, async () => {}, () => true, () => 'key'), /项目不一致/)
  const clean = receiver()
  await assert.rejects(submitCapture(draft(), 'token', clean.api, async () => { throw new Error('storage failed') }, () => true, () => 'key'), /storage failed/)
  assert.deepEqual(clean.counts(), { creates: 0, submits: 0 })
})
