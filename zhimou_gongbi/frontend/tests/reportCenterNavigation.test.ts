import assert from 'node:assert/strict'
import { test } from 'node:test'
import { reportCenterKind, reportCenterParams } from '../src/utils/reportCenterNavigation.ts'

test('switch period preserves engineering context but drops object-specific and simulated state', () => {
  const params = new URLSearchParams('mode=demo&demo_kind=daily&focus=diary-a&status=returned&date=2026-10-06&project_id=p&workpoint_id=w&from=%2Fimages')
  const next = reportCenterParams(params, 'weekly')
  assert.equal(next.get('mode'), 'real')
  assert.equal(reportCenterKind(next), 'weekly')
  for (const key of ['date', 'project_id', 'workpoint_id', 'from']) assert.equal(next.get(key), params.get(key))
  for (const key of ['focus', 'status', 'demo_kind']) assert.equal(next.has(key), false)
  assert.equal(params.get('mode'), 'demo')
})

test('weekly/monthly are siblings and invalid periods cannot select an unsupported report type', () => {
  assert.equal(reportCenterKind(new URLSearchParams()), 'daily')
  assert.equal(reportCenterKind(new URLSearchParams('period=yearly')), 'daily')
  for (const kind of ['daily', 'weekly', 'monthly'] as const) {
    assert.equal(reportCenterKind(reportCenterParams(new URLSearchParams(), kind)), kind)
  }
})
