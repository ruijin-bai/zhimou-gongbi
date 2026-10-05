/** Same captured records -> approved ledger -> frozen report -> correction, native API/PG/UI. */
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { chromium } from 'playwright'
import { readFile, mkdir, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
const base = 'http://127.0.0.1:3160', api = `${base}/api/v1`
const fixture = JSON.parse(await readFile(resolve('../../.runtime/upgrade-ui.json'), 'utf8'))
const lineage = JSON.parse(await readFile(resolve('../../.runtime/upgrade-g1-lineage.json'), 'utf8'))
assert.equal(fixture.db_port, 55439); assert.match(fixture.database, /^upgrade_ui_[a-f0-9]+$/); assert.equal(lineage.database, fixture.database)
const output = resolve('../../output/playwright/upgrade-g1-mainline-real', new Date().toISOString().replace(/[:.]/g, '-'))
await mkdir(output, { recursive: true })
async function call(path, token, method = 'GET', body, expected = 200) {
  const response = await fetch(api + path, { method, headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) }, ...(body ? { body: JSON.stringify(body) } : {}) })
  const result = await response.json(); assert.equal(response.status, expected, `${path}: ${JSON.stringify(result)}`); return result.data
}
const logins = {}
for (const role of ['manager', 'technician', 'viewer']) logins[role] = await call('/auth/login', null, 'POST', { username: `upgrade-${role}`, password: 'isolated-test-only' })
const manager = logins.manager.access_token, author = logins.technician.access_token, viewer = logins.viewer.access_token
const results = [], errors = [], browser = await chromium.launch(), contexts = []
let oldCutoff = new Date().toISOString()
const query = cutoff => `project_id=${fixture.project_id}&as_of=2026-10-04&fact_cutoff=${encodeURIComponent(cutoff)}`
const value = report => report.value_report.period.amounts[0].amount
async function metrics(cutoff, amount, physical) {
  const result = await call(`/workbench?${query(cutoff)}`, viewer)
  assert.equal(result.modules.summary.data.cumulative_value[0].amount, amount)
  assert.equal(Number(result.modules.progress.data.actual_percent), physical)
  return result
}
async function pageFor(width) {
  const context = await browser.newContext({ viewport: { width, height: 1000 }, serviceWorkers: 'block' }); contexts.push(context)
  await context.addInitScript(({ login, projectId, base }) => {
    if (location.origin !== base || sessionStorage.getItem('isolated-init')) return
    localStorage.setItem('token', login.access_token); localStorage.setItem('user', JSON.stringify(login.user)); localStorage.setItem('currentProjectId', projectId); sessionStorage.setItem('isolated-init', '1')
  }, { login: logins.viewer, projectId: fixture.project_id, base })
  await context.route('**/*', route => new URL(route.request().url()).origin === base ? route.continue() : route.abort())
  const page = await context.newPage(); page.on('pageerror', e => errors.push(e.message)); return page
}
try {
  const existing = await call(`/reports/weekly?project_id=${fixture.project_id}`, manager)
  const frozenBefore = existing.find(report => report.status === 'submitted' && report.week_start === '2026-09-28')
  const before = frozenBefore ? await call(`/reports/weekly/${frozenBefore.id}`, manager) : await call(`/reports/weekly/generate?as_of=2026-10-04&fact_cutoff=${encodeURIComponent(oldCutoff)}`, manager, 'POST', { project_id: fixture.project_id, week_start: '2026-09-28', regenerate: true })
  const frozenCutoff = before.ledger_snapshot.scope.fact_cutoff
  oldCutoff = /(?:Z|[+-]\d{2}:\d{2})$/i.test(frozenCutoff) ? frozenCutoff : frozenCutoff + 'Z'
  await metrics(oldCutoff, '1200.00', 64)
  assert.equal(value(before), '1200.00'); assert.equal(Number(before.physical_progress.actual_percent), 64)
  const ids = []
  for (const source of lineage.captures) {
    const capture = await call(`/capture-records/${source.capture_id}`, author)
    assert.equal(capture.created_by, fixture.users.technician); assert.equal(capture.items[0].daily_log_id, source.daily_log_id)
    const entries = await call(`/ledger/tasks/${source.task_id}/entries?${query(oldCutoff)}`, manager)
    const entry = entries.items.find(item => item.source_log_id === source.daily_log_id)
    assert.ok(entry?.entry_id || entry?.id, 'approved entry must retain original daily id')
    const entryId = entry.entry_id || entry.id; ids.push(entryId)
    assert.equal(Number(entry.quantity), source.quantity)
    const frozenEntry = before.ledger_snapshot.records.find(row => row.source_kind === 'actual_entry' && row.source_id === entryId)
    assert.ok(frozenEntry); assert.ok(frozenEntry.data.release_key)
    assert.equal(frozenEntry.data.source_revision, source.approved_revision)
    assert.ok(before.ledger_snapshot.records.find(row => row.source_kind === 'daily_log' && row.source_id === source.daily_log_id))
    assert.ok(before.ledger_snapshot.records.find(row => row.source_kind === 'capture_revision' && row.data.record_id === source.capture_id))
  }
  const old = before.status === 'submitted' ? before : await call(`/reports/weekly/${before.id}/submit`, manager, 'POST', {})
  const frozen = JSON.stringify(old.ledger_snapshot)
  await call(`/reports/weekly/${old.id}`, manager, 'PATCH', { progress: 'submitted cannot be overwritten' }, 409)
  results.push({ name: 'same-native-capture-daily-revision-release-entries-64-percent-1200-frozen-report', passed: true, capture_ids: lineage.captures.map(c => c.capture_id), entry_ids: ids, report_id: old.id, fact_cutoff: oldCutoff })
  const target = lineage.captures[0]
  await call(`/daily-logs/${target.daily_log_id}/correct-approval`, viewer, 'POST', { reason: 'forbidden' }, 403)
  const withdrawn = await call(`/daily-logs/${target.daily_log_id}/correct-approval`, manager, 'POST', { reason: 'isolated human correction80to70; old approvals retained' })
  assert.equal(withdrawn.status, 'returned')
  await call(`/daily-logs/${target.daily_log_id}`, author, 'PATCH', { quantity_done: '70', quantity_unit: 'm3' })
  const resubmitted = await call(`/daily-logs/${target.daily_log_id}/submit`, author, 'POST', {})
  await call(`/daily-logs/${target.daily_log_id}/approve`, manager, 'POST', { expected_version: resubmitted.version })
  const newCutoff = new Date().toISOString()
  await metrics(newCutoff, '1100.00', 58); await metrics(oldCutoff, '1200.00', 64)
  const original = await call(`/reports/weekly/${old.id}`, manager)
  assert.equal(value(original), '1200.00'); assert.equal(JSON.stringify(original.ledger_snapshot), frozen)
  const updated = await call('/reports/weekly/generate?as_of=2026-10-04', manager, 'POST', { project_id: fixture.project_id, week_start: '2026-09-28', regenerate: true })
  assert.notEqual(updated.id, old.id); assert.equal(updated.revision_of_id, old.id)
  assert.equal(value(updated), '1100.00'); assert.equal(Number(updated.physical_progress.actual_percent), 58)
  assert.ok(updated.ledger_snapshot.correction?.correction_entry_ids.length)
  const approved = await call(`/reports/weekly/${updated.id}/submit`, manager, 'POST', {})
  assert.equal((await call(`/reports/weekly/${approved.id}/integrity?facts_only=true`, manager)).verdict, 'intact')
  const currentEntries = await call(`/ledger/tasks/${target.task_id}/entries?${query(newCutoff)}`, manager)
  assert.equal(currentEntries.items.length, 3)
  assert.deepEqual(currentEntries.items.map(item => Number(item.quantity)).sort((a,b) => a-b), [-80,70,80])
  results.push({ name: 'withdraw-correct-resubmit70-single-net-1100-58-old-cutoff1200-64-and-old-report-unchanged', passed: true, original_report_id: old.id, new_report_id: approved.id, new_fact_cutoff: newCutoff })
  for (const width of [1440, 390]) {
    const page = await pageFor(width)
    await page.goto(`${base}/project-control/reports?date=2026-10-04&focus=${old.id}`)
    await page.getByTestId('value-report-main').getByText('1,200.00 USD', { exact: true }).first().waitFor()
    await page.getByRole('button', { name: /^查看已重算修订 v/ }).waitFor()
    await page.screenshot({ path: resolve(output, `original-frozen-${width}.png`), fullPage: true, animations: 'disabled' })
    await page.goto(`${base}/project-control/reports?date=2026-10-04&focus=${approved.id}`)
    await page.getByTestId('value-report-main').getByText('1,100.00 USD', { exact: true }).first().waitFor()
    assert.equal(await page.getByRole('button', { name: '提交', exact: true }).count(), 0)
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false)
    await page.screenshot({ path: resolve(output, `corrected-frozen-${width}.png`), fullPage: true, animations: 'disabled' })
  }
  results.push({ name: 'same-original-and-corrected-frozen-reports-readonly-native-1440-390', passed: true })
  // Optional media branch is separate: it never gates either no-photo quantity report.
  const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/l9sAAAAASUVORK5CYII=', 'base64')
  const form = new FormData(); form.append('project_id', fixture.project_id); form.append('remark', 'isolated synthetic upload hash acceptance only'); form.append('idempotency_key', crypto.randomUUID()); form.append('files', new Blob([png], { type: 'image/png' }), 'isolated-pixel.png')
  const upload = await fetch(api + '/images/upload', { method: 'POST', headers: { Authorization: `Bearer ${author}` }, body: form })
  assert.equal(upload.status, 200, await upload.clone().text()); const image = (await upload.json()).data[0]
  const media = await fetch(api + `/images/${image.id}/file`, { headers: { Authorization: `Bearer ${manager}` } }); assert.equal(media.status, 200)
  const hash = bytes => createHash('sha256').update(bytes).digest('hex')
  assert.equal(hash(Buffer.from(await media.arrayBuffer())), hash(png))
  await call(`/images/${image.id}/file`, viewer, 'GET', null, 403)
  results.push({ name: 'actual-optional-file-upload-download-original-byte-hash-viewer403-no-mandatory-binding', passed: true, image_id: image.id, sha256: hash(png) })
  assert.deepEqual(errors, [])
} finally {
  await writeFile(resolve(output, 'results.json'), JSON.stringify({ database: fixture.database, project_id: fixture.project_id, results, pageErrors: errors, business_database_modified: false, real_model_used: false }, null, 2))
  await Promise.all(contexts.map(context => context.close())); await browser.close()
  console.log(JSON.stringify({ output, results, pageErrors: errors }))
}
