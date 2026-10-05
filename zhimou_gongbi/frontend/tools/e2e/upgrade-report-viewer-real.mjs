/** Read-only role regression after upgrade-reports-real; actual isolated PG/API. */
import assert from 'node:assert/strict'
import { chromium } from 'playwright'
import { readFile, writeFile, mkdir } from 'node:fs/promises'
import { resolve } from 'node:path'
const base = 'http://127.0.0.1:3160'
const fixture = JSON.parse(await readFile(resolve('../../.runtime/upgrade-ui.json'), 'utf8'))
assert.equal(fixture.db_port, 55439); assert.match(fixture.database, /^upgrade_ui_[a-f0-9]+$/)
const response = await fetch(`${base}/api/v1/auth/login`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username: 'upgrade-viewer', password: 'isolated-test-only' }) })
assert.equal(response.status, 200); const login = (await response.json()).data
const listed = await fetch(`${base}/api/v1/reports/weekly?project_id=${fixture.project_id}`, { headers: { Authorization: `Bearer ${login.access_token}` } })
assert.equal(listed.status, 200); const report = (await listed.json()).data.find(r => r.status === 'submitted')
assert.ok(report?.value_report)
const output = resolve('../../output/playwright/upgrade-report-viewer-real', new Date().toISOString().replace(/[:.]/g, '-')); await mkdir(output, { recursive: true })
const browser = await chromium.launch(), context = await browser.newContext({ viewport: { width: 390, height: 1000 }, serviceWorkers: 'block' })
try {
  await context.addInitScript(({ login, project }) => { localStorage.setItem('token', login.access_token); localStorage.setItem('user', JSON.stringify(login.user)); localStorage.setItem('currentProjectId', project) }, { login, project: fixture.project_id })
  await context.route('**/*', route => new URL(route.request().url()).origin === base ? route.continue() : route.abort())
  const page = await context.newPage(), errors = []; page.on('pageerror', e => errors.push(e.message))
  await page.goto(`${base}/project-control/reports?date=${report.week_start}&focus=${report.id}`)
  await page.getByTestId('value-report-main').waitFor()
  await page.getByRole('tab', { name: '来源与可选附件', exact: true }).click()
  await page.getByText(/报告数字来源已核验/).waitFor()
  for (const name of ['提交', '保存草稿', '下载完整证据包（含 manifest）', '下载 Excel', '打开日报', '核对当前施工任务']) assert.equal(await page.getByRole('button', { name, exact: true }).count(), 0, name)
  assert.ok(!(await page.locator('body').textContent()).includes('PRIVATE raw input'))
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false)
  assert.deepEqual(errors, [])
  await page.screenshot({ path: resolve(output, 'viewer-sources-390.png'), fullPage: true })
  await writeFile(resolve(output, 'results.json'), JSON.stringify({ passed: 1, report_id: report.id, database: fixture.database, business_database_modified: false }, null, 2))
  console.log(JSON.stringify({ output, passed: 1 }))
} finally { await browser.close() }
