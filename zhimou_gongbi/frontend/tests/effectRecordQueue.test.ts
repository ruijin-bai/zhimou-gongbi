import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { EffectMeasurement, EffectStudy, EffectReview } from '../src/api/effects.ts'
import { effectQueueCounts, effectReviewState, selectEffectRecords } from '../src/utils/effectRecordQueue.ts'
const study = { protocol_sha256: 'protocol', quality_sha256: 'quality', quality_criteria: ['完整'] } as EffectStudy
const row = (id: string, changes: Partial<EffectMeasurement> = {}): EffectMeasurement => ({ id, revision: 2, operator_id: 'operator', current_revision: true, pair_id: '同组', method: 'manual', attempt_status: 'completed', measurement_sha256: `sha-${id}`, protocol_sha256: 'protocol', quality_sha256: 'quality', quality_review: null, ...changes } as EffectMeasurement)
const review = (record: EffectMeasurement, changes: Partial<EffectReview> = {}): EffectReview => ({ measurement_id: record.id, measurement_revision: record.revision, measurement_sha256: record.measurement_sha256, reviewed_by: 'reviewer', quality_result: 'accepted', criteria_results: { 完整: true }, ...changes } as EffectReview)
const name = (id: string) => id === 'operator' ? '王工' : id
const selection = { history: true, filter: 'all' as const, pair: '', query: '' }

test('unreviewed, wrong ID/revision/hash, self review and changed protocol remain pending', () => {
  const r = row('one'); assert.equal(effectReviewState(r, study), 'pending')
  for (const change of [{ measurement_id: 'another' }, { measurement_revision: 1 }, { measurement_sha256: 'old' }, { reviewed_by: r.operator_id }]) assert.equal(effectReviewState({ ...r, quality_review: review(r, change) }, study), 'pending')
  assert.equal(effectReviewState({ ...r, protocol_sha256: 'other', quality_review: review(r) }, study), 'pending')
  assert.equal(effectReviewState({ ...r, quality_sha256: 'other', quality_review: review(r) }, study), 'pending')
})
test('accepted requires every frozen criterion, otherwise insufficient; exact negative reviews stay distinct', () => {
  const r = row('one'); assert.equal(effectReviewState({ ...r, quality_review: review(r) }, study), 'accepted')
  for (const criteria_results of [{}, { 完整: null }, { 完整: false }]) assert.equal(effectReviewState({ ...r, quality_review: review(r, { criteria_results }) }, study), 'insufficient')
  for (const quality_result of ['needs_revision', 'rejected', 'insufficient'] as const) assert.equal(effectReviewState({ ...r, quality_review: review(r, { quality_result }) }, study), quality_result)
})
test('current counts keep failed/refused/not_run and do not count old accepted revision as current', () => {
  const accepted = row('accepted'); accepted.quality_review = review(accepted)
  const follow = row('follow'); follow.quality_review = review(follow, { quality_result: 'needs_revision' })
  const old = { ...accepted, id: 'old', current_revision: false }
  const rows = [accepted, follow, row('failed', { attempt_status: 'failed' }), row('refused', { attempt_status: 'refused' }), row('not-run', { attempt_status: 'not_run' }), old]
  assert.deepEqual(effectQueueCounts(rows, study), { current: 5, pending: 3, follow_up: 1, accepted: 1, unsuccessful: 3, historical: 1 })
  assert.equal(selectEffectRecords(rows, study, { ...selection, filter: 'unsuccessful' }, name).length, 3)
})
test('filters locate exact pair and participant without mutation or dropping unknown time/cost', () => {
  const rows = [row('a', { pair_id: '组A', active_minutes: null, actual_cost: null }), row('b', { pair_id: '组AB' })], original = structuredClone(rows)
  assert.deepEqual(selectEffectRecords(rows, study, { ...selection, pair: '组A', query: ' 王工 ' }, name).map(r => r.id), ['a'])
  assert.equal(selectEffectRecords(rows, study, { ...selection, query: '未匹配' }, name).length, 0)
  assert.deepEqual(rows, original)
})
test('history is retained for all-record readback, status filters deliberately use current revisions', () => {
  const old = row('old', { current_revision: false }), current = row('new')
  const rows = [old, current]
  assert.deepEqual(selectEffectRecords(rows, study, selection, name), rows)
  assert.deepEqual(selectEffectRecords(rows, study, { ...selection, history: false }, name), [current])
  assert.deepEqual(selectEffectRecords(rows, study, { ...selection, filter: 'pending' }, name), [current])
})
