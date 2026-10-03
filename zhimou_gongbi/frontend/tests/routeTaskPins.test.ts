import assert from 'node:assert/strict'
import { test } from 'node:test'
import { routeCatalogReady, routeMarkerStates, routeOverviewMatches, routePinColors, routePinLabels } from '../src/utils/routeTaskPins.ts'
import type { RouteCatalog, RouteTaskItem, RouteTaskOverview } from '../src/api/spatial.ts'

const projectId = 'synthetic-project'
const catalog: RouteCatalog = { schema_version: 1, catalog_id: 'synthetic-catalog', asset_sha256: 'b'.repeat(64), title: '合成资料', source: { file_name: 'synthetic.kml', sha256: 'a'.repeat(64), basis: 'synthetic' }, origin: { longitude: 0, latitude: 0 }, bounds: [0, 0, 10, 10], paths: [], limits: [], markers: [
  { id: 'point-a', name: '同桩号', point: [0, 0], chainage_m: 0, kind: 'chainage' },
  { id: 'point-b', name: '同桩号', point: [10, 10], chainage_m: 0, kind: 'chainage' },
] }
function item(state: RouteTaskItem['pin_state'] = 'attention'): RouteTaskItem {
  return { source_current: true, stale_reason: null, pin_state: state, binding: { id: 'synthetic-binding', project_id: projectId, work_task_id: 'task-a', catalog_id: catalog.catalog_id, asset_sha256: catalog.asset_sha256, source_sha256: catalog.source.sha256, marker_id: 'point-a', marker_snapshot: catalog.markers[0], route_label: '人工依据线路', confirmation_note: '合成核对', source_kind: 'synthetic', status: 'confirmed', active_slot: 1, version: 1, confirmed_by: 'synthetic-actor', confirmed_at: '2026-10-02T12:00:00' }, task_context: { work_task_id: 'task-a', project_id: projectId, workpoint_id: 'workpoint-a', process_code: 'synthetic-process', process_name: null, metric_code: 'quantity', unit: 'm', status: 'open', source_kind: 'synthetic', target_quantity: null, actuals: [], actual_total: null, evidence: { image_count: 0, daily_log_count: 0, has_evidence: false }, todos: [], data_gaps: [], report_hint: '' } }
}
const overview = (): RouteTaskOverview => ({ project_id: projectId, catalog_id: catalog.catalog_id, asset_sha256: catalog.asset_sha256, source_sha256: catalog.source.sha256, as_of: '2026-10-02', fact_cutoff: '2026-10-02T12:00:00', lifecycle_mode: 'current', items: [item()], notes: [], limited: false })

test('same chainage/name keeps distinct marker IDs and never invents another pin', () => {
  assert.deepEqual(routeMarkerStates(catalog, [item()], projectId), { 'point-a': 'attention' })
  assert.equal(routeMarkerStates(catalog, [item()], projectId)['point-b'], undefined)
})
test('stale, revoked, wrong project/task/source/asset and missing context cannot overlay', () => {
  const mutations = [
    (x: RouteTaskItem) => { x.source_current = false },
    (x: RouteTaskItem) => { x.binding.status = 'revoked'; x.binding.active_slot = null },
    (x: RouteTaskItem) => { x.binding.project_id = 'other' },
    (x: RouteTaskItem) => { x.binding.asset_sha256 = 'c'.repeat(64) },
    (x: RouteTaskItem) => { x.binding.source_sha256 = 'c'.repeat(64) },
    (x: RouteTaskItem) => { x.task_context = null },
    (x: RouteTaskItem) => { x.task_context!.project_id = 'other' },
    (x: RouteTaskItem) => { x.task_context!.work_task_id = 'other-task' },
    (x: RouteTaskItem) => { x.binding.marker_snapshot = catalog.markers[1] },
  ]
  for (const mutate of mutations) { const value = item(); mutate(value); assert.deepEqual(routeMarkerStates(catalog, [value], projectId), {}) }
})
test('multiple tasks on one marker use the highest server concern without green safety claims', () => {
  const values = [item('no_open_alert'), item('unavailable'), item('evidence_gap'), item('attention')]
  for (const list of [values, [...values].reverse()]) assert.deepEqual(routeMarkerStates(catalog, list, projectId), { 'point-a': 'attention' })
  assert.equal(routePinLabels.no_open_alert, '未查到关联未结预警')
  assert.equal(routePinColors.no_open_alert, '#8eb6d7')
})
test('overview validates explicit metadata and dates; default resolved dates are accepted', () => {
  assert.equal(routeCatalogReady(catalog), true)
  assert.equal(routeCatalogReady({ ...catalog, asset_sha256: '' }), false)
  assert.equal(routeOverviewMatches(overview(), projectId, catalog), true)
  assert.equal(routeOverviewMatches(overview(), projectId, catalog, { as_of: '2026-10-02', fact_cutoff: '2026-10-02' }), true)
  assert.equal(routeOverviewMatches(overview(), projectId, catalog, { fact_cutoff: '2026-10-02T12:00:00Z' }), true)
  assert.equal(routeOverviewMatches(overview(), projectId, catalog, { as_of: '2026-10-01' }), false)
  assert.equal(routeOverviewMatches({ ...overview(), asset_sha256: 'c'.repeat(64) }, projectId, catalog), false)
  const wrong = overview(); wrong.items[0].task_context!.project_id = 'other'
  assert.equal(routeOverviewMatches(wrong, projectId, catalog), false)
})
