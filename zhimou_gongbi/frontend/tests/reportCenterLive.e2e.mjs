/** Real report components with fully intercepted synthetic transport; never writes a business server. */
import { chromium } from 'playwright'
import assert from 'node:assert/strict'

const base = process.env.ZHIMOU_REGRESSION_BASE_URL || 'http://localhost:3000'
const browser = await chromium.launch()
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, serviceWorkers: 'block' })
const project = { id: 'report-project-a', name: '合成报告项目 A', code: 'AUDIT', daily_log_count: 1 }
const reads = [], writes = [], errors = []
const reports = { weekly: [], monthly: [] }
let failMonthly = false
let intact = false
page.on('pageerror', error => errors.push(error.message))
await page.addInitScript(() => {
  localStorage.setItem('token', 'synthetic-report-audit')
  localStorage.setItem('user', JSON.stringify({ id: 'synthetic-admin', role: 'admin', full_name: '合成验证员' }))
})
await page.route(url => url.pathname.startsWith('/api/'), async route => {
  const req = route.request(), url = new URL(req.url()), path = url.pathname.replace('/api/v1', '')
  const reply = data => route.fulfill({ json: { code: 200, message: 'synthetic only', data } })
  if (req.method() === 'GET') reads.push(url.pathname + url.search)
  else writes.push({ path, method: req.method(), body: req.postDataJSON() })
  if (path === '/projects') return reply([project])
  if (path === '/workpoints') return reply([])
  if (path === '/daily-logs') return reply({ items: [], total: 0 })
  if (path === '/daily-logs/status-counts') return reply({ draft: 0, submitted: 0 })
  const match = path.match(/^\/reports\/(weekly|monthly)(?:\/(.*))?$/)
  if (match) {
    const [, kind, suffix] = match
    if (!suffix) {
      if (kind === 'monthly' && failMonthly) return route.fulfill({ status: 503, json: { message: 'synthetic unavailable' } })
      return reply(reports[kind])
    }
    if (suffix === 'generate') {
      const body = req.postDataJSON()
      assert.equal(body.project_id, project.id)
      const record = { id: `${kind}-v1`, project_id: project.id, workpoint_id: null,
        week_start: body.week_start, month: body.month, status: 'draft', revision_number: 1,
        progress: '合成批准日报汇总', expected_days: 7, reported_days: 1, missing_dates: [],
        issues_breakdown: [], workpoint_breakdown: [], evidence_images: [] }
      reports[kind] = [record]
      return reply(record)
    }
    if (suffix.endsWith('/correction-impact')) return reply({ affected: false, corrections: [] })
    if (suffix.endsWith('/sources')) return reply({ items: [], frozen: false, source_state: 'captured', note: null })
    if (suffix.endsWith('/integrity')) return reply({ verdict: intact ? 'intact' : 'unverifiable', total_sources: intact ? 1 : 0, intact: intact ? 1 : 0, changed: [], unverifiable: [], limits: [] })
    if (suffix.endsWith('/submit')) { reports[kind][0].status = 'submitted'; return reply(reports[kind][0]) }
    if (req.method() === 'PATCH') { Object.assign(reports[kind][0], req.postDataJSON()); return reply(reports[kind][0]) }
  }
  if (req.method() !== 'GET') throw new Error(`Unexpected write ${req.method()} ${path}`)
  return reply({})
})

try {
  await page.goto(`${base}/daily-logs?mode=demo&demo_kind=monthly`)
  await page.getByRole('button', { name: '真实报告 →', exact: true }).click()
  await page.getByRole('tab', { name: '施工月报', exact: true }).waitFor()
  assert.equal(await page.getByRole('tab', { name: '施工月报', exact: true }).getAttribute('aria-selected'), 'true')
  await page.getByText('本期尚无报告', { exact: true }).waitFor()
  assert.equal(writes.length, 0)
  await page.getByRole('tab', { name: '施工周报', exact: true }).click()
  await page.getByRole('button', { name: '生成本期草稿', exact: true }).click()
  await page.getByLabel('进展摘要', { exact: true }).waitFor()
  for (const width of [390, 860, 1280, 1440]) {
    await page.setViewportSize({ width, height: 1000 })
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `report overflow at ${width}`)
  }
  await page.getByLabel('进展摘要', { exact: true }).fill('人工核对后的合成正文')
  await page.getByRole('tab', { name: '施工月报', exact: true }).click()
  await page.getByRole('dialog', { name: '内容尚未保存', exact: true }).waitFor()
  await page.getByRole('button', { name: '继续编辑', exact: true }).click()
  assert.equal(await page.getByLabel('进展摘要', { exact: true }).inputValue(), '人工核对后的合成正文')
  await Promise.all([
    page.waitForResponse(response => response.url().includes('/reports/weekly') && response.request().method() === 'GET' && new URL(response.url()).pathname.endsWith('/weekly')),
    page.getByRole('button', { name: '保存草稿', exact: true }).click(),
  ])
  await page.getByLabel('进展摘要', { exact: true }).waitFor()
  const savedCount = writes.length
  await page.getByRole('button', { name: '提交', exact: true }).click()
  await page.getByText(/未提交：.*正文仍保留/).waitFor()
  assert.equal(writes.length, savedCount, 'unverifiable sources must not patch or submit')
  intact = true
  await page.getByRole('button', { name: '提交', exact: true }).click()
  await page.getByText('已提交 · 只读', { exact: true }).waitFor()
  assert.equal(await page.getByRole('button', { name: '提交', exact: true }).count(), 0)
  await page.getByRole('tab', { name: '施工月报', exact: true }).click()
  await page.getByText('本期尚无报告', { exact: true }).waitFor()
  assert.equal(writes.filter(r => r.path === '/reports/weekly/generate').length, 1)
  assert.equal(writes.filter(r => r.method === 'PATCH').length, 2)
  assert.equal(writes.filter(r => r.path.endsWith('/submit')).length, 1)

  await page.getByRole('button', { name: '生成本期草稿', exact: true }).click()
  await page.getByLabel('进展摘要', { exact: true }).waitFor()
  assert.equal(writes.filter(r => r.path === '/reports/monthly/generate').length, 1)
  assert.equal(await page.getByRole('tab', { name: '施工月报', exact: true }).getAttribute('aria-selected'), 'true')
  reports.monthly = []

  failMonthly = true
  await page.reload()
  await page.getByText('报告加载失败，请重试', { exact: true }).waitFor()
  failMonthly = false
  await page.getByRole('button', { name: '重试', exact: true }).click()
  await page.getByText('本期尚无报告', { exact: true }).waitFor()
  const before = reads.length
  await page.goto(`${base}/daily-logs?mode=real&period=monthly&project_id=foreign`)
  await page.getByText('链接中的项目与当前项目不一致。请先切换到对应项目，未读取其他项目的报告。', { exact: true }).waitFor()
  assert.equal(reads.slice(before).some(url => url.includes('/reports/')), false)
  await page.goto(`${base}/daily-logs?mode=real&workpoint_id=part-a`)
  await page.getByRole('tab', { name: '施工日报', exact: true }).waitFor()
  await page.waitForFunction(() => document.body.textContent.includes('共 0 条'))
  assert.ok(reads.some(url => url.includes('/daily-logs?') && url.includes('workpoint_id=part-a')))
  await page.addInitScript(() => localStorage.setItem('user', JSON.stringify({ id: 'synthetic-technician', role: 'technician', full_name: '合成技术员' })))
  const beforeTechnician = reads.length
  await page.goto(`${base}/daily-logs?mode=real&period=weekly`)
  await page.getByText('当前岗位可填写日报；周月报由项目管理或资料岗位查看。', { exact: false }).waitFor()
  assert.equal(reads.slice(beforeTechnician).some(url => url.includes('/reports/')), false)
  assert.equal(await page.getByRole('button', { name: '生成本期草稿', exact: true }).count(), 0)
  assert.deepEqual(errors, [])
  console.log('PASS: live sibling reports, matching demo handoff, generation/save API, dirty guard, retry, project mismatch isolation and scoped diary; all API intercepted')
} finally { await browser.close() }
