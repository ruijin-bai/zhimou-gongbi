/** Real isolated API+PG, real App UI; no synthesized business API responses. */
import assert from 'node:assert/strict'
import { chromium } from 'playwright'
import { readFile, mkdir, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'

const base = 'http://127.0.0.1:3160', api = `${base}/api/v1`
const fixture = JSON.parse(await readFile(resolve('../../.runtime/upgrade-ui.json'), 'utf8'))
assert.equal(fixture.db_port, 55439)
const output = resolve('../../output/playwright/upgrade-capture-real', new Date().toISOString().replace(/[:.]/g, '-'))
await mkdir(output, { recursive: true })
async function call(path, token, method = 'GET', body) {
  const response = await fetch(api + path, { method, headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) }, ...(body ? { body: JSON.stringify(body) } : {}) })
  const result = await response.json()
  assert.equal(response.status, 200, `${path}: ${JSON.stringify(result)}`)
  return result.data
}
const author = await call('/auth/login', null, 'POST', { username: 'upgrade-technician', password: 'isolated-test-only' })
const manager = await call('/auth/login', null, 'POST', { username: 'upgrade-manager', password: 'isolated-test-only' })
const browser = await chromium.launch()
const results = []
async function session(width, role = author) {
  const context = await browser.newContext({ viewport: { width, height: 900 }, serviceWorkers: 'block' })
  await context.addInitScript(({ login, projectId, base }) => {
    if (location.origin !== base || sessionStorage.getItem('isolated-init')) return
    localStorage.setItem('token', login.access_token); localStorage.setItem('user', JSON.stringify(login.user))
    localStorage.setItem('zhimou:mobile:token', login.access_token); localStorage.setItem('zhimou:mobile:user', JSON.stringify(login.user))
    localStorage.setItem('zhimou:mobile:project', projectId)
    sessionStorage.setItem('isolated-init', 'true')
  }, { login: role, projectId: fixture.project_id, base })
  await context.route('**/*', route => new URL(route.request().url()).origin === base ? route.continue() : route.abort())
  const page = await context.newPage(), errors = []
  page.on('pageerror', error => errors.push(error.message))
  return { context, page, errors }
}
async function run(name, callback) {
  let error
  try { await callback() } catch (err) { error = err; console.log(`FAIL ${name}: ${err.message}`) }
  results.push({ name, passed: !error, error: error?.message })
  if (!error) console.log(`PASS ${name}`)
}
for (const width of [1440, 390]) await run(`one-click-no-photo-${width}`, async () => {
  const field = await session(width), review = await session(width, manager)
  try {
    await field.page.goto(`${base}${width === 390 ? '/mobile/' : '/daily-logs/new'}`)
    await field.page.getByRole('heading', { name: '现场简填', exact: true }).waitFor()
    await field.page.waitForFunction(task => document.querySelector('[aria-label="施工任务 1"]')?.value === task, fixture.task_id)
    await field.page.getByLabel('施工日期', { exact: true }).fill('2026-10-01')
    await field.page.getByLabel('现场情况 1', { exact: true }).fill(`隔离无图填筑 ${width}`)
    await field.page.getByLabel('完成工程量 1', { exact: true }).fill('80')
    const submitted = field.page.waitForResponse(response => response.url().includes('/capture-records/') && response.url().endsWith('/submit') && response.request().method() === 'POST')
    await field.page.getByRole('button', { name: '提交', exact: true }).click()
    const response = await submitted
    assert.equal(response.status(), 200, await response.text())
    const record = (await response.json()).data
    await field.page.getByText('服务端已受理', { exact: false }).waitFor()
    assert.equal(record.items[0].state, 'pending_review')
    const logId = record.items[0].daily_log_id
    assert.ok(logId)
    assert.deepEqual(record.image_ids, [])
    await review.page.goto(`${base}/review?focus=${logId}`)
    await review.page.getByTestId(`review-queue-item-${logId}`).waitFor()
    await review.page.getByRole('button', { name: /批准/ }).last().click()
    await review.page.getByText('日报已批准', { exact: true }).waitFor()
    const log = await call(`/daily-logs/${logId}`, manager.access_token)
    assert.equal(log.status, 'submitted')
    assert.equal(log.approved_by, fixture.users.manager)
    const rows = await call(`/ledger/tasks/${fixture.task_id}/entries?project_id=${fixture.project_id}`, manager.access_token)
    const entries = rows.items.filter(entry => entry.source_log_id === logId)
    assert.equal(entries.length, 1)
    assert.equal(Number(entries[0].quantity), 80)
    assert.deepEqual(entries[0].evidence_image_ids, [])
    await field.page.screenshot({ path: resolve(output, `accepted-${width}.png`), fullPage: true })
    await review.page.screenshot({ path: resolve(output, `approved-${width}.png`), fullPage: true })
    assert.deepEqual(field.errors, []); assert.deepEqual(review.errors, [])
  } finally { await field.context.close(); await review.context.close() }
})

await run('offline-refresh-unmatched-note-and-lost-submit-response', async () => {
  const s = await session(390)
  try {
    await s.page.goto(`${base}/mobile/`)
    await s.page.getByRole('heading', { name: '现场简填', exact: true }).waitFor()
    await s.page.getByLabel('施工任务 1', { exact: true }).selectOption('')
    await s.context.setOffline(true)
    await s.page.getByLabel('现场情况 1', { exact: true }).fill('隔离离线情况记录，雨停后检查')
    await s.page.getByRole('button', { name: '保存本机草稿', exact: true }).click()
    await s.page.getByRole('status').filter({ hasText: '本机已保存' }).waitFor()
    assert.equal(await s.page.getByText('服务端已受理', { exact: false }).count(), 0)
    await s.context.setOffline(false)
    await s.page.reload()
    await s.page.getByLabel('现场情况 1', { exact: true }).waitFor()
    assert.equal(await s.page.getByLabel('现场情况 1', { exact: true }).inputValue(), '隔离离线情况记录，雨停后检查')
    const requestBodies = []
    let firstId
    await s.page.route('**/capture-records/*/submit', async route => {
      requestBodies.push(route.request().postDataJSON())
      const response = await route.fetch()
      assert.equal(response.status(), 200)
      firstId = (await response.json()).data.id
      await route.abort('failed') // Backend committed; the response is lost in transit.
    })
    await s.page.getByRole('button', { name: '提交', exact: true }).click()
    await s.page.getByText('受理回执待确认，请重试核对', { exact: false }).waitFor()
    await s.page.getByRole('alert').filter({ hasText: '网络不可用' }).waitFor()
    await s.page.unroute('**/capture-records/*/submit')
    s.page.on('request', req => { if (req.url().endsWith('/submit') && req.method() === 'POST') requestBodies.push(req.postDataJSON()) })
    await s.page.reload()
    await s.page.getByRole('button', { name: '重试并核对回执', exact: true }).click()
    await s.page.getByText('服务端已受理', { exact: false }).waitFor()
    assert.deepEqual(requestBodies[0], requestBodies[1])
    const record = await call(`/capture-records/${firstId}`, author.access_token)
    assert.equal(record.items[0].state, 'submitted_note')
    assert.equal(record.items[0].daily_log_id, null)
    assert.equal(record.items[0].quantity, null)
    const revisions = await call(`/capture-records/${firstId}/revisions`, author.access_token)
    assert.equal(revisions.filter(row => row.action === 'submit').length, 1)
    await s.page.screenshot({ path: resolve(output, 'offline-retried-note.png'), fullPage: true })
    assert.deepEqual(s.errors, [])
  } finally { await s.context.close() }
})
await run('legacy-draft-and-idb-v2-upload-queue-preserved', async () => {
  const s = await session(390)
  try {
    const tasks = await call(`/ledger/tasks?project_id=${fixture.project_id}`, author.access_token)
    const point = tasks.items.find(task => task.id === fixture.task_id).workpoint_id
    const last = { workpointId: point, date: '2026-10-01', taskId: '' }
    const key = `zhimou:mobile:daily:${JSON.stringify([author.user.id, fixture.project_id, point, last.date, ''])}`
    const legacy = { v: 1, ownerId: author.user.id, projectId: fixture.project_id, ...last, status: 'draft', savedAt: new Date().toISOString(), imageIds: [],
      values: { process: '旧草稿填筑', completion: '旧草稿零量情况', quantity_done: '0', quantity_unit: 'm3', personnel_count: '6', machinery_count: '' } }
    await s.context.addInitScript(({ last, legacy, key, owner, project }) => {
      if (sessionStorage.getItem('legacy-fixture')) return
      localStorage.setItem(`zhimou:mobile:daily-last:${JSON.stringify([owner, project])}`, JSON.stringify(last))
      localStorage.setItem(key, JSON.stringify(legacy))
      sessionStorage.setItem('legacy-fixture', 'true')
    }, { last, legacy, key, owner: author.user.id, project: fixture.project_id })
    await s.page.goto(`${base}/robots.txt`)
    await s.page.evaluate(async () => {
      await new Promise((resolve, reject) => {
        const request = indexedDB.open('zhimou-mobile-capture', 2)
        request.onupgradeneeded = () => { const store = request.result.createObjectStore('upload-queue', { keyPath: 'id' }); store.createIndex('ownerId', 'ownerId') }
        request.onerror = () => reject(request.error)
        request.onsuccess = () => {
          const db = request.result, tx = db.transaction('upload-queue', 'readwrite')
          tx.objectStore('upload-queue').put({ id: 'isolated-old-queue', ownerId: 'isolated-other-owner', projectId: 'isolated-other-project', files: [], status: 'pending' })
          tx.oncomplete = () => { db.close(); resolve() }; tx.onerror = () => reject(tx.error)
        }
      })
    })
    await s.page.goto(`${base}/mobile/`)
    await s.page.getByLabel('现场情况 1', { exact: true }).waitFor()
    assert.match(await s.page.getByLabel('现场情况 1', { exact: true }).inputValue(), /旧草稿零量情况/)
    assert.equal(await s.page.getByLabel('完成工程量 1', { exact: true }).inputValue(), '0')
    assert.equal(await s.page.getByLabel('施工任务 1', { exact: true }).inputValue(), '')
    await s.page.getByRole('button', { name: '提交', exact: true }).click()
    await s.page.getByText('已受理 · 后台待关联', { exact: true }).waitFor()
    const preserved = await s.page.evaluate(async key => {
      const original = JSON.parse(localStorage.getItem(key))
      const queued = await new Promise((resolve, reject) => {
        const request = indexedDB.open('zhimou-mobile-capture', 3)
        request.onsuccess = () => {
          const db = request.result, tx = db.transaction('upload-queue'), get = tx.objectStore('upload-queue').get('isolated-old-queue')
          tx.oncomplete = () => { db.close(); resolve(get.result) }; tx.onerror = () => reject(tx.error)
        }; request.onerror = () => reject(request.error)
      })
      return { original, queued }
    }, key)
    assert.deepEqual(preserved.original.values, legacy.values)
    assert.ok(preserved.original.captureRecordId)
    assert.equal(preserved.queued.ownerId, 'isolated-other-owner')
    const record = await call(`/capture-records/${preserved.original.captureRecordId}`, author.access_token)
    assert.equal(JSON.parse(record.raw_text).fields.personnel_count, '6')
    assert.equal(record.items[0].quantity, '0.000')
    await s.page.reload()
    await s.page.getByLabel('现场情况 1', { exact: true }).waitFor()
    assert.equal(await s.page.getByLabel('现场情况 1', { exact: true }).inputValue(), '')
    await s.page.screenshot({ path: resolve(output, 'legacy-preserved.png'), fullPage: true })
    assert.deepEqual(s.errors, [])
  } finally { await s.context.close() }
})
await browser.close()
await writeFile(resolve(output, 'results.json'), JSON.stringify({ fixture: { database: fixture.database, port: 55439 }, results, limits: 'Synthetic inputs against real isolated App/API/PG; not business or field timing acceptance; service worker disabled for dev build' }, null, 2))
console.log(`Results: ${output}`)
if (results.some(result => !result.passed)) process.exitCode = 1
