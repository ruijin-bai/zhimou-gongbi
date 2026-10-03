/** Actual App direct-route isolation; every business request is synthetic. */
import assert from 'node:assert/strict'
import { mkdir, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { chromium } from 'playwright'

const origin = new URL(process.env.ROUTE_TEST_ORIGIN || 'http://127.0.0.1:3000').origin
assert.ok(['127.0.0.1', 'localhost', '[::1]'].includes(new URL(origin).hostname), 'Only a local App origin is allowed')
const other = { id: '33333333-3333-4333-8333-333333333333', name: '合成其他业务项目', code: 'SYNTHETIC-OTHER', is_active: true }
const actor = { id: 'synthetic-navigation-manager', role: 'manager', username: 'synthetic-navigation', full_name: '合成经理', project_ids: [other.id] }
const directory = resolve('output/playwright/route-project-navigation', new Date().toISOString().replace(/[:.]/g, '-'))
await mkdir(directory, { recursive: true })
const browser = await chromium.launch(), results = []
const context = await browser.newContext({ serviceWorkers: 'block', viewport: { width: 1440, height: 1000 } })
const state = { api: [], unexpected: [], errors: [], geometry: [] }
await context.addInitScript(({ origin, actor, other }) => {
  if (location.origin !== origin) return
  localStorage.setItem('token', 'synthetic-navigation-token')
  localStorage.setItem('user', JSON.stringify(actor))
  localStorage.setItem('currentProjectId', other.id)
}, { origin, actor, other })
await context.route('**/*', async route => {
  const request = route.request(), url = new URL(request.url()), method = request.method()
  if (url.origin !== origin) { state.unexpected.push({ method, path: url.pathname, reason: 'external' }); return route.abort() }
  if (url.pathname.startsWith('/spatial/')) { state.geometry.push(url.pathname); return route.abort() }
  if (!url.pathname.startsWith('/api/')) return route.continue()
  const path = url.pathname.replace(/^\/api\/v1/, '')
  state.api.push({ path, method, project_id: url.searchParams.get('project_id') })
  if (method !== 'GET' || request.headers().authorization !== 'Bearer synthetic-navigation-token') { state.unexpected.push({ method, path }); return route.abort() }
  const reply = (data, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify({ code: status, message: 'synthetic navigation replay', data }) })
  if (path === '/projects') return reply([other])
  if (path === '/warnings/inbox/messages') return reply({ items: [], total: 0, unread: 0, page: 1, page_size: 20 })
  if (path === '/production-cockpit/summary' || path === '/production-cockpit/plans' || path === '/workpoints') {
    assert.equal(url.searchParams.get('project_id'), other.id, 'Plan landing must use the selected other project')
    return path.endsWith('/summary') ? reply(null, 503) : reply([])
  }
  state.unexpected.push({ method, path }); return route.abort()
})
const page = await context.newPage()
page.on('pageerror', error => state.errors.push(error.message))
page.setDefaultTimeout(10000)
try {
  await page.goto(`${origin}/project-control/route`)
  await page.getByRole('combobox').filter({ hasText: other.name }).waitFor()
  await page.waitForURL('**/project-control/plan', { timeout: 10000 })
  await page.getByRole('heading', { name: '周计划兑现', exact: true }).waitFor()
  await page.getByText('计划兑现数据暂不可用', { exact: true }).waitFor()
  await page.getByRole('combobox').filter({ hasText: other.name }).waitFor()
  assert.ok(state.api.some(call => call.path === '/production-cockpit/summary' && call.project_id === other.id), 'The redirect must complete actual plan rendering, rather than stop at Suspense')
  assert.equal(await page.getByRole('heading', { name: '线路空间总览', exact: true }).count(), 0, 'An unregistered project must never render the route heading')
  assert.equal(await page.getByRole('button', { name: '线路空间总览', exact: true }).count(), 0, 'An unregistered project must not have a route entry')
  assert.equal(await page.getByTestId('route-scene-canvas').count(), 0)
  assert.equal(state.api.filter(call => call.path.startsWith('/spatial/')).length, 0)
  assert.deepEqual(state.geometry, [])
  assert.deepEqual(state.unexpected, [], 'All requests require explicit synthetic mocks')
  assert.deepEqual(state.errors, [])
  results.push({ name: '其他项目直接URL回计划，标题/入口/几何/空间API均无', passed: true, api: state.api })
} catch (error) {
  results.push({ name: '其他项目直接URL回计划，标题/入口/几何/空间API均无', passed: false, error: error.message, path: new URL(page.url()).pathname, headings: await page.getByRole('heading').allTextContents(), api: state.api, unexpected: state.unexpected, errors: state.errors })
  process.exitCode = 1
} finally {
  await page.screenshot({ path: resolve(directory, 'direct-other.png'), fullPage: true })
  await writeFile(resolve(directory, 'results.json'), JSON.stringify({ scope: 'Actual App; synthetic project and identity only; fail-closed API interception; no real login or external requests', results }, null, 2))
  await context.close(); await browser.close()
  console.log(JSON.stringify({ directory, results }, null, 2))
}
