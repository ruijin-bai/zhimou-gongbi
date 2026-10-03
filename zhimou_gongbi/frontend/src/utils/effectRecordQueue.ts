import type { EffectMeasurement, EffectStudy } from '../api/effects'

export type EffectReviewState = 'pending' | 'accepted' | 'needs_revision' | 'rejected' | 'insufficient'
export type EffectQueueFilter = 'all' | 'pending' | 'follow_up' | 'accepted' | 'unsuccessful'
export const effectReviewLabels: Record<EffectReviewState, string> = { pending: '尚未有效独立复核', accepted: '质量条件全部通过', needs_revision: '需要修订', rejected: '未通过', insufficient: '依据不足' }
/** Display only: an unrelated, stale or self review cannot label this exact record as passed. */
export function effectReviewState(row: EffectMeasurement, study: EffectStudy): EffectReviewState {
  const review = row.quality_review
  if (!review || review.measurement_id !== row.id || review.measurement_revision !== row.revision || review.measurement_sha256 !== row.measurement_sha256 || review.reviewed_by === row.operator_id
    || row.protocol_sha256 !== study.protocol_sha256 || row.quality_sha256 !== study.quality_sha256) return 'pending'
  if (review.quality_result === 'accepted' && (!study.quality_criteria.length || study.quality_criteria.some(criterion => review.criteria_results[criterion] !== true))) return 'insufficient'
  return review.quality_result
}
export function effectQueueCounts(records: EffectMeasurement[], study: EffectStudy) {
  const current = records.filter(row => row.current_revision)
  const counts = { current: current.length, pending: 0, follow_up: 0, accepted: 0, unsuccessful: 0, historical: records.length - current.length }
  for (const row of current) {
    const state = effectReviewState(row, study)
    if (state === 'pending') counts.pending++
    else if (state === 'accepted') counts.accepted++
    else counts.follow_up++
    if (row.attempt_status !== 'completed') counts.unsuccessful++
  }
  return counts
}
export interface EffectQueueSelection { history: boolean; filter: EffectQueueFilter; pair: string; query: string }
export function selectEffectRecords(records: EffectMeasurement[], study: EffectStudy, selection: EffectQueueSelection, participantName: (id: string) => string) {
  const query = selection.query.trim().toLocaleLowerCase()
  return records.filter(row => {
    if (!row.current_revision && (!selection.history || selection.filter !== 'all')) return false
    if (selection.pair && row.pair_id !== selection.pair) return false
    if (query && !`${row.pair_id} ${participantName(row.operator_id)} ${row.method === 'manual' ? '人工方法' : '使用智眸工笔'}`.toLocaleLowerCase().includes(query)) return false
    const state = effectReviewState(row, study)
    return selection.filter === 'all' || selection.filter === 'pending' && state === 'pending' || selection.filter === 'follow_up' && ['needs_revision', 'rejected', 'insufficient'].includes(state)
      || selection.filter === 'accepted' && state === 'accepted' || selection.filter === 'unsuccessful' && row.attempt_status !== 'completed'
  })
}
