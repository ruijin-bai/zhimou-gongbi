/** Original authorized workbook→real isolated API, preview only, no source/DB mutation. */
import assert from 'node:assert/strict'
import { readFile, writeFile, mkdir } from 'node:fs/promises'
import { createHash } from 'node:crypto'
import { resolve, basename } from 'node:path'

const fixture = JSON.parse(await readFile(resolve('../../.runtime/upgrade-ui.json'), 'utf8'))
assert.equal(fixture.db_port, 55439)
assert.match(fixture.database, /^upgrade_ui_[a-f0-9]+$/)
const api = 'http://127.0.0.1:3160/api/v1'
const source = 'D:/桌面/CHEC/P00-莱基疏港路★/产值计算/产值计算表更正7.20/产值计算表7.22.xlsx'
const original = await readFile(source), sha = createHash('sha256').update(original).digest('hex')
const output = resolve('../../output/upgrade/history-api-preview.json')
async function call(path, token, method = 'GET', body) {
  const response = await fetch(api + path, { method, headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) }, ...(body ? { body: JSON.stringify(body) } : {}) })
  assert.equal(response.status, 200)
  return (await response.json()).data
}
const manager = await call('/auth/login', null, 'POST', { username: 'upgrade-manager', password: 'isolated-test-only' })
const viewer = await call('/auth/login', null, 'POST', { username: 'upgrade-viewer', password: 'isolated-test-only' })
const entryPath = `/ledger/tasks/${fixture.task_id}/entries?project_id=${fixture.project_id}`
const before = await call(entryPath, manager.access_token)
const form = new FormData()
form.set('project_id', fixture.project_id); form.set('file', new Blob([original]), basename(source))
const response = await fetch(api + '/historical-values/preview', { method: 'POST', headers: { Authorization: `Bearer ${manager.access_token}` }, body: form })
const result = await response.json()
assert.equal(response.status, 200, JSON.stringify(result))
const preview = result.data
assert.equal(preview.source_sha256, sha); assert.equal(preview.mode, 'preview_only'); assert.equal(preview.database_rows_created, 0)
assert.equal(preview.business_database_modified, false)
const lot1 = preview.sheets.find(s => s.sheet === 'LOT1'), lot2 = preview.sheets.find(s => s.sheet === 'LOT2')
assert.equal(lot1.opening_preview.amount, '13221832.95'); assert.equal(lot2.opening_preview.amount, '2987691.49')
assert.equal(lot1.opening_preview.cutoff_date, '2026-10-02')
assert.equal(lot1.row_reconciliation_differences.filter(r => r.source_row === 28 || r.source_key === 'LOT1:28').length, 2)
assert.equal(lot1.periods.at(-1).cumulative_vs_period_cent_delta, '-321562.50')
assert.ok(lot2.periods.every(p => p.cumulative_vs_period_cent_delta === null || p.cumulative_vs_period_cent_delta === '0.00'))
assert.deepEqual(await call(entryPath, manager.access_token), before)
assert.equal(createHash('sha256').update(await readFile(source)).digest('hex'), sha)
const denied = await fetch(api + '/historical-values/preview', { method: 'POST', headers: { Authorization: `Bearer ${viewer.access_token}` }, body: form })
assert.equal(denied.status, 403)
await mkdir(resolve('../../output/upgrade'), { recursive: true })
const receipt = { database: fixture.database, source_sha256: sha, source_unchanged: true, database_rows_created: 0,
  preview_passed: true, viewer_upload_denied: true, business_database_modified: false,
  sheets: preview.sheets.map(s => ({ sheet: s.sheet, opening_amount: s.opening_preview.amount, cutoff_date: s.opening_preview.cutoff_date,
    periods: s.periods.length, items: s.items.length, gaps: s.gaps, row_reconciliation_differences: s.row_reconciliation_differences })) }
await writeFile(output, JSON.stringify(receipt, null, 2))
console.log(JSON.stringify({ output, preview_passed: true, database_rows_created: 0, source_unchanged: true, viewer_upload_denied: true }))
