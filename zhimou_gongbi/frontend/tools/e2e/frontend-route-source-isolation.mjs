/** Actual protected geometry with isolated identities/transports; never call live APIs. */
import { chromium } from 'playwright'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFile, writeFile, mkdir } from 'node:fs/promises'
import { resolve } from 'node:path'

const origin = process.env.ROUTE_TEST_ORIGIN || 'http://127.0.0.1:3174'
const output = resolve('output/playwright/route-source-isolation', new Date().toISOString().replace(/[:.]/g, '-'))
await mkdir(output, { recursive: true })
const raw = await readFile('../backend/app/data/spatial/lekki-route.json')
const asset = JSON.parse(raw)
const catalog = { ...asset, catalog_id: 'lekki-overall', asset_sha256: createHash('sha256').update(raw).digest('hex') }
assert.equal(catalog.asset_sha256, '975ce790a19aa55cfdc898075658ae72a2d8fa3c9ffe12061b44f592cb8f87a7')
const projects = [
  { id: 'd835e63b-cb84-44c6-b6c6-2172c79c2b37', name: '莱基线路所属项目（隔离验证）', code: 'LEKKI-LOT1-LOT2', status: 'active' },
  { id: '33333333-3333-4333-8333-333333333333', name: '其他项目（隔离验证）', code: 'SOURCE-QA-OTHER', status: 'active' },
]
const browser = await chromium.launch(), results = []
try {
  for (const width of [1440, 390]) for (const project of projects) {
    const context = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : 1000 }, serviceWorkers: 'block' })
    const unexpected = [], errors = [], calls = []
    await context.addInitScript(({ project, origin }) => {
      if (location.origin !== origin) return
      localStorage.setItem('token', 'synthetic-protected-source-token')
      localStorage.setItem('user', JSON.stringify({ id: 'synthetic-source-inspector', role: 'admin', username: 'synthetic-source-inspector', project_ids: [project.id] }))
      localStorage.setItem('currentProjectId', project.id)
    }, { project, origin })
    await context.route('**/*', async route => {
      const url = new URL(route.request().url())
      if (url.origin !== origin || url.pathname === '/spatial/lekki-route.json') { unexpected.push(url.pathname); return route.abort() }
      if (!url.pathname.startsWith('/api/')) return route.continue()
      const path = url.pathname.replace(/^\/api\/v1/, '')
      calls.push({ path, project_id: url.searchParams.get('project_id') })
      let data
      if (route.request().method() === 'GET' && path === '/projects') data = projects
      else if (route.request().method() === 'GET' && path === '/warnings/inbox/messages') data = { items: [], total: 0, unread: 0, page: 1, page_size: 20 }
      else if (route.request().method() === 'GET' && path === '/spatial/route') {
        assert.equal(url.searchParams.get('project_id'), project.id)
        data = { project_id: project.id, catalog: project.id === projects[0].id ? catalog : null }
      } else { unexpected.push(path); return route.abort() }
      return route.fulfill({ status: 200, contentType: 'application/json', headers: { 'Cache-Control': 'private, no-store' }, body: JSON.stringify({ code: 200, data }) })
    })
    try {
      const page = await context.newPage()
      page.on('pageerror', error => errors.push(error.message))
      await page.goto(origin + '/project-control/route')
      await page.getByRole('heading', { name: '线路空间总览', exact: true }).waitFor()
      const own = project.id === projects[0].id
      if (own) {
        await page.getByTestId('route-scene-canvas').waitFor()
        assert.equal(await page.getByRole('list', { name: '资料点位列表' }).getByRole('button').count(), 128)
        const marker = asset.markers[Math.floor(asset.markers.length / 2)]
        await page.getByLabel('查找桩号或点位').fill(marker.name)
        await page.getByRole('list', { name: '资料点位列表' }).getByRole('button').first().click()
        await page.getByTestId('route-marker-detail').getByText('来源原名：' + marker.name, { exact: true }).waitFor()
        await page.getByRole('button', { name: '线路来源与示意边界' }).click()
        await page.getByText('来源文件：最新总体合并.kml', { exact: true }).waitFor()
      } else {
        await page.getByText('当前项目尚未配置线路资料。', { exact: true }).waitFor()
        assert.equal(await page.getByTestId('route-scene-canvas').count(), 0)
        assert.equal(await page.getByText(/最新总体合并|莱基|CH12\+150/).count(), 0)
        assert.equal(await page.getByRole('button', { name: '线路来源与示意边界' }).count(), 0)
        assert.equal(await page.getByRole('button', { name: '线路空间总览', exact: true }).count(), 0)
        assert.equal(calls.filter(call => call.path === '/spatial/route').length, 0)
      }
      const size = await page.evaluate(() => ({ viewport: innerWidth, content: document.documentElement.scrollWidth }))
      assert.ok(size.content <= size.viewport + 1, JSON.stringify(size))
      assert.deepEqual(unexpected, []); assert.deepEqual(errors, [])
      await page.screenshot({ path: resolve(output, `${own ? 'owner' : 'other'}-${width}.png`), fullPage: true, animations: 'disabled' })
      results.push({ width, own, passed: true, api_calls: calls, unexpected, errors })
    } finally { await context.close() }
  }
} finally {
  await browser.close()
  const summary = { scope: 'Actual source-derived geometry and actual App/Canvas; isolated identities and mocked project-scoped API; not live deployment', source_sha256: catalog.source.sha256, asset_sha256: catalog.asset_sha256, passed: results.length, results, output }
  await writeFile(resolve(output, 'summary.json'), JSON.stringify(summary, null, 2))
  console.log(JSON.stringify(summary))
}
