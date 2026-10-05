import test from 'node:test'
import assert from 'node:assert/strict'
import { reportWeekRangeOf, weekRangeOf } from '../src/utils/weekRange.ts'

test('Thursday close includes October1 and starts October2 next week', () => {
  for (const [day, start, end] of [
    ['2026-10-01', '2026-09-25', '2026-10-01'],
    ['2026-10-02', '2026-10-02', '2026-10-08'],
    ['2026-10-08', '2026-10-02', '2026-10-08'],
    ['2026-10-09', '2026-10-09', '2026-10-15'],
    ['2027-01-01', '2027-01-01', '2027-01-07'],
  ]) assert.deepEqual(reportWeekRangeOf(new Date(`${day}T12:00:00`), 3), [start, end])
  assert.deepEqual(reportWeekRangeOf(new Date('2026-10-02T12:00:00'), 3, -1), ['2026-09-25', '2026-10-01'])
})

test('reporting configuration does not change ISO planning or unconfigured projects', () => {
  const date = new Date('2026-10-02T12:00:00')
  assert.deepEqual(weekRangeOf(date), ['2026-09-28', '2026-10-04'])
  assert.deepEqual(reportWeekRangeOf(date), weekRangeOf(date))
  assert.deepEqual(reportWeekRangeOf(date, null), weekRangeOf(date))
  assert.deepEqual(reportWeekRangeOf(date, 6), weekRangeOf(date))
  for (const day of [-1, 7, 3.5, NaN]) assert.throws(() => reportWeekRangeOf(date, day), RangeError)
})
