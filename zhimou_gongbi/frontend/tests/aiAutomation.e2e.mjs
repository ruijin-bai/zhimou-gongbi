/** Intercepted synthetic API only; never invokes real models or business writes. */
import { chromium } from 'playwright'
import assert from 'node:assert/strict'
const base = process.env.ZHIMOU_REGRESSION_BASE_URL || 'http://localhost:3000'
const browser = await chromium.launch()
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
const rows = [], errors = [], writes = []
let actor = 'author', unavailable = false
let active = { id: null, version: null, payload: { recognition_enabled: true, daily_draft_enabled: true, report_ai_enabled: true, batch_limit: 20, max_attempts: 5 } }
page.on('pageerror', e => errors.push(e.message))
await page.addInitScript(() => {
  localStorage.setItem('token', 'synthetic-automation')
  localStorage.setItem('user', JSON.stringify({ id: sessionStorage.getItem('automation-actor') || 'author', role: 'manager', full_name: '合成策略人员' }))
})
await page.route(url => url.pathname.startsWith('/api/'), async route => {
  const req = route.request(), path = new URL(req.url()).pathname.replace('/api/v1', '')
  const reply = data => route.fulfill({ json: { code: 200, data } })
  if (path === '/projects') return reply([{ id: 'project-a', name: '合成策略项目', code: 'SYN' }])
  if (path === '/workpoints') return reply([])
  if (path.startsWith('/ai-automation/')) {
    if (unavailable) return route.fulfill({ status: 503, json: { message: 'synthetic unavailable' } })
    if (req.method() === 'GET') return reply({ active, changes: rows, service: { available: false }, connection_tested: false, jobs: [], scheduler: { enabled: false, last_run: null }, automation_jobs: [{ id: 'synthetic-failed-trigger', kind: 'weekly', status: 'failed', attempts: 3, failure_code: 'execution_failed_review_evidence' }] })
    writes.push(path)
    const body = req.postDataJSON()
    if (path.endsWith('/transition')) {
      const row = rows[0]
      assert.equal(body.expected_version, row.version)
      row.version++
      row.status = { submit: 'submitted', reject: 'rejected', edit: 'draft', approve: 'applied' }[body.action]
      if (body.action === 'edit') row.payload = body.payload
      if (body.action === 'approve') active = { id: row.id, version: row.version, payload: row.payload }
      row.events.push({ action: body.action, at: '2026-10-07', note: body.note })
      return reply(row)
    }
    const row = { id: 'automation-a', author_id: actor, version: 1, status: 'draft', payload: body.payload, events: [] }
    rows.push(row); return reply(row)
  }
  if (req.method() !== 'GET') throw new Error(`Unexpected write ${path}`)
  return reply({})
})
async function open() {
  await page.goto(`${base}/settings/project`)
  await page.getByRole('button', { name: 'AI与自动化', exact: true }).click()
  await page.getByRole('button', { name: '正式AI策略与运行记录 →', exact: true }).click()
}
try {
  await open()
  await page.getByText('有自动任务失败或需人工处理', { exact: false }).waitFor()
  await page.getByText('未启用，自动任务不执行', { exact: false }).waitFor()
  await page.getByLabel('后台自动调度（另需部署启用）', { exact: true }).check()
  await page.getByLabel('资料到达整理日报草稿', { exact: true }).check()
  await page.getByLabel('截止时间生成已结束周／月草稿', { exact: true }).check()
  await page.getByLabel('影像AI观察', { exact: true }).uncheck()
  await page.getByLabel('批量影像上限（1—20）').fill('3')
  await page.getByLabel('变更原因／审批意见（驳回必填）').fill('合成暂停策略')
  await page.getByRole('button', { name: '保存AI策略服务端草稿', exact: true }).click()
  await page.getByRole('button', { name: '提交AI策略审批', exact: true }).click()
  assert.equal(active.id, null)
  assert.equal(await page.getByRole('button', { name: '批准AI策略并生效', exact: true }).count(), 0)
  actor = 'reviewer'
  await page.evaluate(() => sessionStorage.setItem('automation-actor', 'reviewer'))
  await open()
  await page.getByRole('button', { name: '批准AI策略并生效', exact: true }).click()
  await page.getByText('当前策略：已批准', { exact: false }).waitFor()
  assert.equal(active.payload.recognition_enabled, false)
  assert.equal(active.payload.scheduler_enabled, true)
  assert.equal(active.payload.arrival_enabled, true)
  assert.equal(active.payload.scheduled_reports_enabled, true)
  await page.getByText('暂无识别尝试', { exact: false }).waitFor()
  unavailable = true
  await page.getByRole('button', { name: '刷新策略与运行记录', exact: true }).click()
  await page.getByText('正式AI策略服务未就绪', { exact: false }).waitFor()
  assert.equal(await page.getByRole('button', { name: '保存AI策略服务端草稿', exact: true }).isDisabled(), true)
  unavailable = false
  await page.getByRole('button', { name: '刷新策略与运行记录', exact: true }).click()
  await page.getByLabel('变更原因／审批意见（驳回必填）').fill('尚未保存')
  page.once('dialog', dialog => dialog.dismiss())
  await page.getByRole('button', { name: '关闭正式AI配置', exact: true }).click()
  await page.getByRole('button', { name: '关闭正式AI配置', exact: true }).waitFor()
  page.once('dialog', dialog => dialog.accept())
  await page.getByRole('button', { name: '关闭正式AI配置', exact: true }).click()
  assert.deepEqual(errors, [])
  assert.equal(writes.length, 3)
  console.log('PASS: draft, independent approval, active pause, unavailable guard, unsaved close guard; no real model calls or business writes')
} finally { await browser.close() }
