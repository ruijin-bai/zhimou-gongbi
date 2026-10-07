/** Synthetic intercepted transport only; never writes the running API. */
import { chromium } from 'playwright'
import assert from 'node:assert/strict'
const base = process.env.ZHIMOU_REGRESSION_BASE_URL || 'http://localhost:3000'
const browser = await chromium.launch()
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
const rows = [], errors = []
let actor = 'author', unavailable = false, active = { id: null, version: null, payload: { require_capture_time: false, required_daily_fields: [], timezone: 'Asia/Shanghai', cutoff: '18:00' } }
page.on('pageerror', e => errors.push(e.message))
await page.addInitScript(() => {
  localStorage.setItem('token', 'synthetic-rules')
  localStorage.setItem('user', JSON.stringify({ id: sessionStorage.getItem('rules-actor') || 'author', role: 'manager', full_name: '合成规则人员' }))
})
await page.route(url => url.pathname.startsWith('/api/'), async route => {
  const req = route.request(), path = new URL(req.url()).pathname.replace('/api/v1', '')
  const reply = data => route.fulfill({ json: { code: 200, data } })
  if (path === '/projects') return reply([{ id: 'project-a', name: '合成规则项目', code: 'SYN' }])
  if (path === '/workpoints') return reply([])
  if (path.startsWith('/collection-report-rules/')) {
    if (unavailable) return route.fulfill({ status: 503, json: { message: 'synthetic unavailable' } })
    if (req.method() === 'GET') return reply({ active, changes: rows })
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
    const row = { id: 'rules-a', author_id: actor, status: 'draft', version: 1, payload: body.payload, events: [] }
    rows.push(row); return reply(row)
  }
  if (req.method() !== 'GET') throw new Error(`Unexpected write ${path}`)
  return reply({})
})
async function open() {
  await page.goto(`${base}/settings/project`)
  await page.getByRole('button', { name: '采集与报告规则', exact: true }).click()
  await page.getByRole('button', { name: '正式规则草稿与审批 →', exact: true }).click()
}
try {
  await open()
  await page.getByLabel('上传必须显式填写拍摄时间').check()
  await page.getByLabel('日报要求现场影像').check()
  await page.getByLabel('变更原因／审批意见（驳回必填）').fill('合成规则变更')
  await page.getByRole('button', { name: '保存服务端草稿', exact: true }).click()
  await page.getByRole('button', { name: '提交审批', exact: true }).click()
  assert.equal(active.id, null)
  assert.equal(await page.getByRole('button', { name: '批准并生效', exact: true }).count(), 0)
  actor = 'reviewer'
  await page.evaluate(() => sessionStorage.setItem('rules-actor', 'reviewer'))
  await open()
  await page.getByRole('button', { name: '批准并生效', exact: true }).click()
  await page.getByText('当前口径：已批准', { exact: false }).waitFor()
  assert.equal(active.payload.require_capture_time, true)
  unavailable = true
  await page.getByRole('button', { name: '刷新服务与版本', exact: true }).click()
  await page.getByText('正式规则服务未就绪', { exact: false }).waitFor()
  assert.equal(await page.getByRole('button', { name: '保存服务端草稿', exact: true }).isDisabled(), true)
  assert.deepEqual(errors, [])
  console.log('PASS: server draft, independent approval, difference, active state and unavailable guard; intercepted transport only')
} finally { await browser.close() }
