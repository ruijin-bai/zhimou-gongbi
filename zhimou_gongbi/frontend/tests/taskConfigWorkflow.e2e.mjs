/** Intercepted transport only: never writes the running business API. */
import { chromium } from 'playwright'
import assert from 'node:assert/strict'
const base = process.env.ZHIMOU_REGRESSION_BASE_URL || 'http://localhost:3000'
const browser = await chromium.launch()
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
const task = { id: 'task-a', project_id: 'project-a', workpoint_id: 'wp-a', process_code: 'SYN', process_name: '合成填筑', unit: 'm3', target_quantity: 100, unit_price: 2.5, currency: 'NGN', price_basis: '合成清单', status: 'open', plans: [] }
const rows = [], writes = [], errors = []
let actor = 'author'
let unavailable = false
page.on('pageerror', e => errors.push(e.message))
await page.addInitScript(() => {
  localStorage.setItem('token', 'synthetic-config')
  localStorage.setItem('user', JSON.stringify({ id: sessionStorage.getItem('config-actor') || 'author', role: 'manager', full_name: '合成配置人员' }))
})
await page.route(url => url.pathname.startsWith('/api/'), async route => {
  const req = route.request(), path = new URL(req.url()).pathname.replace('/api/v1', '')
  const reply = data => route.fulfill({ json: { code: 200, data } })
  if (req.method() !== 'GET') writes.push(path)
  if (path === '/projects') return reply([{ id: 'project-a', name: '合成项目', code: 'SYN' }])
  if (path === '/workpoints') return reply([{ id: 'wp-a', name: '合成部位', node_type: 'subdivision' }])
  if (path === '/p6/imports') return reply([])
  if (path === '/ledger/tasks') return reply({ items: [task] })
  if (path === '/ledger/task-center') return reply({ project_id: 'project-a', as_of: null, fact_cutoff: null, items: [{ ...task, work_task_id: task.id, actuals: [], todos: [], data_gaps: [], evidence: { image_count: 0, daily_log_count: 0 } }], summary: { task_count: 1 }, notes: [] })
  if (path.endsWith('/configuration-changes')) {
    if (unavailable) return route.fulfill({ status: 503, json: { message: 'synthetic unavailable' } })
    if (req.method() === 'GET') return reply(rows)
    const row = { id: 'change-a', task_id: task.id, author_id: actor, version: 1, status: 'draft', baseline: { task: { ...task }, mappings: [] }, payload: req.postDataJSON(), events: [] }
    rows.push(row); return reply(row)
  }
  if (path.endsWith('/transition')) {
    const body = req.postDataJSON(), row = rows[0]
    assert.equal(body.expected_version, row.version)
    row.version++
    row.status = { submit: 'submitted', reject: 'rejected', edit: 'draft', approve: 'applied' }[body.action]
    if (body.action === 'edit') row.payload = body.payload
    if (body.action === 'approve') Object.assign(task, row.payload.task)
    row.events.push({ action: body.action, actor_id: actor, at: '2026-10-07', detail: { note: body.note } })
    return reply(row)
  }
  if (req.method() !== 'GET') throw new Error(`Unexpected write ${path}`)
  return reply({})
})
try {
  await page.goto(`${base}/project-control/ledger?view=tasks`)
  await page.getByRole('button', { name: '配置任务', exact: true }).click()
  await page.getByLabel('单价（无依据留空）').fill('3.5')
  await page.getByLabel('本次修改原因').fill('合成修订')
  await page.getByRole('button', { name: '保存量价配置草稿', exact: true }).click()
  await page.getByRole('button', { name: '提交独立审批', exact: true }).click()
  assert.equal(task.unit_price, 2.5)
  assert.equal(await page.getByRole('button', { name: '批准并生效', exact: true }).count(), 0)
  await page.evaluate(() => sessionStorage.setItem('config-actor', 'reviewer'))
  actor = 'reviewer'
  await page.reload()
  await page.getByRole('button', { name: '配置任务', exact: true }).click()
  await page.getByLabel('审批意见（驳回必填）').fill('补充依据')
  await page.getByRole('button', { name: '驳回', exact: true }).click()
  await page.getByText('已驳回', { exact: false }).waitFor()
  await page.evaluate(() => sessionStorage.setItem('config-actor', 'author'))
  actor = 'author'
  await page.reload()
  await page.getByRole('button', { name: '配置任务', exact: true }).click()
  await page.getByRole('button', { name: '载入修订', exact: true }).click()
  await page.getByLabel('价格依据及版本').fill('合成清单修订依据')
  await page.getByRole('button', { name: '保存量价配置草稿', exact: true }).click()
  await page.getByRole('button', { name: '提交独立审批', exact: true }).click()
  await page.evaluate(() => sessionStorage.setItem('config-actor', 'reviewer'))
  actor = 'reviewer'
  await page.reload()
  await page.getByRole('button', { name: '配置任务', exact: true }).click()
  await page.getByRole('button', { name: '批准并生效', exact: true }).click()
  await page.getByRole('button', { name: '配置任务', exact: true }).waitFor()
  assert.equal(task.unit_price, 3.5)
  unavailable = true
  await page.reload()
  await page.getByRole('button', { name: '配置任务', exact: true }).click()
  await page.getByText('配置审批服务暂不可用', { exact: false }).waitFor()
  assert.equal(await page.getByRole('button', { name: '保存量价配置草稿', exact: true }).isDisabled(), true)
  assert.ok(writes.every(path => path.includes('configuration-changes')))
  assert.deepEqual(errors, [])
  console.log('PASS server draft UI, independent role actions, expected version, no legacy mutation; synthetic transport only')
} catch (error) { console.log(await page.locator('body').innerText()); console.log(errors); throw error } finally { await browser.close() }
