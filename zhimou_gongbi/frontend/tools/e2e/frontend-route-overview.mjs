/** Project-scoped spatial overview full-App replay: synthetic routes only; no env, model, map or live API. */
import assert from 'node:assert/strict'
import { access, mkdir, writeFile } from 'node:fs/promises'
import { createHash } from 'node:crypto'
import { resolve } from 'node:path'
import { chromium } from 'playwright'

const origin = process.env.ROUTE_TEST_ORIGIN || 'http://127.0.0.1:3174'
await access(resolve('src/components/route/RouteScene.tsx'))
const output = resolve('output/playwright/route-overview-tests', new Date().toISOString().replace(/[:.]/g, '-'))
await mkdir(output, { recursive: true })
const projects = [
  { id: 'd835e63b-cb84-44c6-b6c6-2172c79c2b37', name: '合成业务项目 A', code: 'LEKKI-LOT1-LOT2', status: 'active' },
  { id: '33333333-3333-4333-8333-333333333333', name: '合成其他业务项目 B', code: 'SB', status: 'active' },
]
const actor = { id: 'route-synthetic-manager', role: 'manager', username: 'synthetic-route-manager', full_name: '合成经理', project_ids: projects.map(p => p.id) }
const rotatedActor = { ...actor, id: 'route-synthetic-manager-b', username: 'synthetic-route-account-b', full_name: '合成新账号 B', project_ids: [projects[1].id] }
const data = {
  catalog_id: 'synthetic-project-a-route', asset_sha256: 'b'.repeat(64),
  schema_version: 1, title: '合成路线资料（仅用于隔离验收）',
  source: { file_name: '合成线路资料.kml', sha256: 'a'.repeat(64), basis: '合成点位，非真实工程坐标' },
  origin: { longitude: 3.8, latitude: 6.4 },
  paths: [{ id: 'synthetic-route-1', name: '合成路线', points: [[0, 0], [1800, 900], [4200, 1500], [6200, 2800]] }],
  markers: [
    { id: 'synthetic-point-0', name: 'K0+000 起点', point: [0, 0], chainage_m: 0, kind: 'chainage' },
    { id: 'synthetic-point-1', name: 'K2+000 核对点', point: [1800, 900], chainage_m: 2000, kind: 'chainage' },
    { id: 'synthetic-point-2', name: 'K6+800 终点', point: [6200, 2800], chainage_m: 6800, kind: 'chainage' },
  ], bounds: [0, 0, 6200, 2800], limits: ['线路来自合成验收资料；高度为立体示意，不能用于测绘或验收。'],
}
const deferred = () => { let release; const promise = new Promise(r => { release = r }); return { promise, release, used: false } }
async function until(condition, message, timeout = 10000) {
  const start = Date.now()
  while (!condition()) { assert.ok(Date.now() - start < timeout, message); await new Promise(resolve => setTimeout(resolve, 25)) }
}
const browser = await chromium.launch()
const sessions = [], results = []
const caseFilter = process.env.ROUTE_OVERVIEW_TEST_FILTER || ''
async function session(options = {}) {
  const visibleProjects = options.noProject ? [] : options.projects || projects
  const initialProjectId = options.initialProjectId || projects[0].id
  const context = await browser.newContext({ serviceWorkers: 'block', viewport: { width: options.mobile ? 390 : 1440, height: options.mobile ? 844 : 1000 }, hasTouch: !!options.mobile, isMobile: !!options.mobile, reducedMotion: options.reducedMotion ? 'reduce' : 'no-preference' })
  await context.addInitScript(({ actor, projects, origin, role, initialProjectId }) => {
    if(location.origin !== origin || sessionStorage.getItem('synthetic-route-initialized')) return
    localStorage.setItem('token', 'synthetic-route-token'); localStorage.setItem('user', JSON.stringify({ ...actor, role, project_ids: projects.map(p => p.id) }));
    if(projects.length) localStorage.setItem('currentProjectId', initialProjectId)
    else localStorage.removeItem('currentProjectId')
    sessionStorage.setItem('synthetic-route-initialized', '1')
  }, { actor, projects: visibleProjects, origin, role: options.role || actor.role, initialProjectId })
  const fixture = options.structure ? { ...data, markers: [...data.markers, { id: 'synthetic-structure', name: '合成跨线桥（验收点）', point: [4200, 1500], chainage_m: null, kind: 'structure' }] } : data
  const state = { api: [], unmatched: [], external: [], pageErrors: [], staticAssetRequests: 0, allowRoute: !options.failRoute, closed: false, completedRouteRequests: [], routeInFlight: 0, projectInFlight: 0, completedProjectRequests: [] }
  await context.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url()), method = request.method()
    if(url.origin !== origin) { state.external.push(url.origin); return route.abort() }
    if(url.pathname.startsWith('/spatial/')) {
      state.staticAssetRequests++
      state.unmatched.push({ path: url.pathname, method, reason: 'Public route geometry must never be requested' })
      return route.abort()
    }
    if(!url.pathname.startsWith('/api/')) return route.continue()
    const path = url.pathname.replace(/^\/api\/v1/, '')
    const newIdentity = request.headers().authorization === 'Bearer synthetic-route-token-b'
    const authorizedProjects = newIdentity && !options.sameAccount ? [projects[1]] : visibleProjects
    state.api.push({ path, method, project_id: url.searchParams.get('project_id'), authenticated: ['Bearer synthetic-route-token', 'Bearer synthetic-route-token-b'].includes(request.headers().authorization), identity: newIdentity ? 'synthetic-b' : 'synthetic-a' })
    const reply = result => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ code: 200, message: 'synthetic spatial replay', data: result }) })
    if(path === '/auth/login' && method === 'POST') {
      assert.deepEqual(request.postDataJSON(), { username: rotatedActor.username, password: 'synthetic-route-password' }, 'Only explicitly synthetic credentials may enter this mock Auth API')
      return reply({ access_token: 'synthetic-route-token-b', user: { ...(options.sameAccount ? actor : rotatedActor), role: options.role || actor.role } })
    }
    if(method !== 'GET') { state.unmatched.push({ path, method }); return route.abort() }
    if(path === '/projects') {
      state.projectInFlight++
      try {
        const gate = newIdentity ? options.newProjectsGate : options.projectsGate
        if(gate) { gate.used = true; await gate.promise }
        await reply(authorizedProjects)
        state.completedProjectRequests.push({ identity: newIdentity ? 'synthetic-b' : 'synthetic-a' })
      } catch { /* Account changes can cancel a previous project-list request. */ }
      finally { state.projectInFlight-- }
      return
    }
    if(path === '/spatial/route') {
      const projectId = url.searchParams.get('project_id')
      assert.ok(authorizedProjects.some(project => project.id === projectId), 'Route request must use the selected project authorized for this identity')
      assert.ok(['Bearer synthetic-route-token', 'Bearer synthetic-route-token-b'].includes(request.headers().authorization), 'Route catalog must be fetched through authenticated API')
      state.routeInFlight++
      try {
        if(options.routeGate && projectId === projects[0].id && !(options.sameAccount && newIdentity)) { options.routeGate.used = true; await options.routeGate.promise }
        const status = state.allowRoute ? 200 : 503
        const currentFixture = options.sameAccount && newIdentity ? { ...fixture, source: { ...fixture.source, file_name: '合成新会话线路.kml' } } : fixture
        const result = { project_id: options.wrongProject ? projects[1].id : projectId, catalog: projectId === projects[0].id ? (options.malformed ? { schema_version: 1 } : currentFixture) : null }
        await route.fulfill({ status, contentType: 'application/json', body: JSON.stringify({ code: status, message: status === 200 ? 'synthetic project-scoped route' : '线路资料暂时无法加载，请重试。', data: status === 200 ? result : null }) })
        state.completedRouteRequests.push({ project_id: projectId, status })
      } catch { /* StrictMode/scope changes may abort a former project request. */ }
      finally { state.routeInFlight-- }
      return
    }
    if(path === '/spatial/overview') {
      assert.equal(url.searchParams.get('project_id'), projects[0].id, 'Only owner task positions may be requested')
      assert.ok(authorizedProjects.some(project => project.id === projects[0].id), 'Task positions require current identity project access')
      assert.equal(url.searchParams.get('catalog_id'), fixture.catalog_id)
      return reply({ project_id: projects[0].id, catalog_id: fixture.catalog_id,
        asset_sha256: fixture.asset_sha256, source_sha256: fixture.source.sha256,
        as_of: '2026-10-02', fact_cutoff: '2026-10-02T12:00:00', lifecycle_mode: 'current',
        items: [], notes: [], limited: false })
    }
    if(path === '/warnings/inbox/messages') return reply({ items: [], total: 0, unread: 0, page: 1, page_size: 20 })
    if(path === '/production-cockpit/summary' || path === '/production-cockpit/plans') {
      assert.ok(authorizedProjects.some(project => project.id === url.searchParams.get('project_id')) || (!authorizedProjects.length && !url.searchParams.get('project_id')), 'Plan landing requests must retain the selected authorized project')
      if(path.endsWith('/summary')) return route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ code: 503, message: '合成计划数据暂不可用', data: null }) })
      return reply([])
    }
    if(path === '/p6/imports') return reply([])
    if(path === '/workpoints' || path === '/workpoints/tree') return reply([])
    if(path === '/warnings') return reply({ items: [], total: 0, page: 1, page_size: 20, counts: { open: 0, acknowledged: 0, in_progress: 0, pending_review: 0, closed: 0, dismissed: 0 } })
    if(path === '/warnings/outbox/pending') return reply({ pending: 0, items: [] })
    if(path === '/images') return reply({ items: [], total: 0, page: 1, page_size: 20 })
    if(path === '/images/uploaders') return reply([])
    state.unmatched.push({ path, method }); await route.abort()
  })
  const page = await context.newPage()
  page.on('pageerror', error => state.pageErrors.push(error.message))
  const value = { context, page, state, options }
  sessions.push(value)
  await page.goto(`${origin}/project-control/route`)
  if(options.projectsGate) {
    await until(() => options.projectsGate.used, 'Project list must remain pending before route registration is resolved')
    await assertRouteUnavailable(page)
    return value
  }
  const selected = visibleProjects.find(project => project.id === initialProjectId)
  if(!selected || selected.id !== projects[0].id || selected.code !== projects[0].code || selected.is_active === false) {
    await assertPlanRedirect(page)
    return value
  }
  await page.getByRole('heading', { level: 1, name: '线路空间总览', exact: true }).waitFor()
  if(options.failRoute || options.malformed || options.wrongProject) await page.getByRole('alert').waitFor()
  else if(!options.routeGate) await page.getByTestId('route-scene-canvas').waitFor()
  return value
}
async function clean(s) {
  assert.deepEqual(s.state.unmatched, [], 'All API calls must be explicit mock routes')
  assert.deepEqual(s.state.external, [], 'No external request allowed')
  assert.deepEqual(s.state.pageErrors, [], 'Full App must have no runtime errors')
  assert.equal(s.state.staticAssetRequests, 0, 'Removed public asset must never be fetched as a fallback')
  s.state.closed = true; await s.context.close()
}
async function switchProject(page, project) {
  await page.getByRole('combobox').filter({ hasText: /合成.*项目/ }).click()
  await page.getByRole('option', { name: project.name, exact: true }).click()
  await page.getByRole('combobox').filter({ hasText: project.name }).waitFor()
}
async function assertNoRouteData(page) {
  assert.equal(await page.getByTestId('route-scene-canvas').count(), 0, 'Another project must never render the owner project scene')
  assert.equal(await page.getByTestId('route-marker-detail').count(), 0, 'Prior owner project details must be cleared')
  assert.equal(await page.getByRole('list', { name: '资料点位列表' }).count(), 0, 'Owner project points must not leak into the list')
  assert.equal(await page.getByRole('button', { name: '线路来源与示意边界' }).count(), 0, 'Owner source information must not leak')
  assert.equal(await page.getByText(/合成线路资料\.kml|K2\+000 核对点|莱基疏港路/).count(), 0, 'Another project must not show any owner route source or name')
}
async function assertRouteUnavailable(page) {
  await assertNoRouteData(page)
  assert.equal(await page.getByRole('heading', { name: '线路空间总览', exact: true }).count(), 0, 'An unresolved or unregistered project must not render a global route heading')
  assert.equal(await page.getByRole('button', { name: '线路空间总览', exact: true }).count(), 0, 'An unresolved or unregistered project must not expose the route entry')
}
async function assertPlanRedirect(page) {
  await page.waitForURL('**/project-control/plan')
  await page.getByRole('heading', { name: '周计划兑现', exact: true }).waitFor()
  await page.getByText('计划兑现数据暂不可用', { exact: true }).waitFor()
  await assertRouteUnavailable(page)
}
async function rotateAccount(s) {
  // Exercise the real AuthProvider login without reading storage or credentials.
  // This BrowserContext and its Auth API contain only synthetic identities.
  await s.page.evaluate(async ({ originalId, username }) => {
    const root = document.getElementById('root')
    const key = Object.keys(root).find(key => key.startsWith('__reactContainer$'))
    const host = root[key], stack = [host.stateNode.current]
    while(stack.length) {
      const fiber = stack.pop(), value = fiber.memoizedProps?.value
      if(value?.login && value?.logout && value?.user?.id === originalId) {
        await value.login(username, 'synthetic-route-password')
        return
      }
      if(fiber.sibling) stack.push(fiber.sibling)
      if(fiber.child) stack.push(fiber.child)
    }
    throw new Error('Real AuthProvider with synthetic original identity not found')
  }, { originalId: actor.id, username: rotatedActor.username })
  await s.page.getByText(s.options.sameAccount ? actor.full_name : rotatedActor.full_name, { exact: true }).waitFor()
}
async function capture(page, name) {
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: resolve(output, name), fullPage: true, animations: 'disabled' })
}
const canvasHash = async page => createHash('sha256').update(await page.getByTestId('route-scene-canvas').screenshot({ animations: 'disabled' })).digest('hex')
const markerPosition = (page, point) => page.evaluate(async point => {
  const { projectPoint } = await import('/src/utils/routeSceneGeometry.ts')
  const canvas = document.querySelector('[data-testid="route-scene-canvas"]')
  const rect = canvas.getBoundingClientRect(), view = JSON.parse(canvas.getAttribute('data-scene-view'))
  const projected = projectPoint(point, view, rect.width, rect.height, 18 / view.scale)
  return { x: projected.x, y: projected.y }
}, point)
async function test(name, execute) {
  if(caseFilter && !name.includes(caseFilter)) return
  const start = Date.now()
  try { await execute(); results.push({ name, passed: true, elapsed_ms: Date.now() - start }); console.log(`PASS ${name}`) }
  catch(error) { results.push({ name, passed: false, error: error.message, elapsed_ms: Date.now() - start }); console.log(`FAIL ${name}: ${error.message}`) }
}
try {
  await test('01 全App入口、资料口径、折叠出处与米制点位详情', async () => {
    const s = await session(), { page } = s
    assert.ok(await page.getByRole('button', { name: '线路空间总览', exact: true }).count() >= 1)
    await page.getByText('资料线路', { exact: true }).waitFor()
    await page.getByText('当前定位 0 项 · 旧资料定位 0 项', { exact: true }).waitFor()
    assert.equal(await page.getByText(/文件 SHA-256/).isVisible(), false)
    await page.getByRole('list', { name: '资料点位列表' }).getByRole('button', { name: /K2\+000 核对点/ }).click()
    const detail = page.getByTestId('route-marker-detail')
    await detail.getByText('来源原名：K2+000 核对点', { exact: true }).waitFor()
    await detail.getByText('桩号：K2+000', { exact: true }).waitFor()
    await detail.getByText('相对资料参考点：东向 1,800 m，北向 900 m。', { exact: true }).waitFor()
    await page.getByRole('button', { name: '线路来源与示意边界' }).click()
    await page.getByText('来源文件：合成线路资料.kml', { exact: true }).waitFor()
    await page.getByText(`文件 SHA-256：${'a'.repeat(64)}`, { exact: true }).waitFor()
    await page.getByRole('button', { name: '线路来源与示意边界' }).click()
    assert.ok(s.state.api.every(e => ['/projects', '/warnings/inbox/messages', '/spatial/route', '/spatial/overview'].includes(e.path)))
    assert.ok(s.state.api.filter(e => e.path === '/spatial/route').every(e => e.project_id === projects[0].id && e.authenticated))
    await capture(page, 'route-desktop.png'); await clean(s)
  })
  await test('02 桩号搜索与结构物筛选，不造缺失结构物点位', async () => {
    const s = await session(), { page } = s, list = page.getByRole('list', { name: '资料点位列表' })
    await page.getByLabel('查找桩号或点位').fill('K2+000')
    assert.equal(await list.getByRole('button').count(), 1)
    await page.getByLabel('查找桩号或点位').fill('不存在的点位')
    await page.getByText('没有符合条件的资料点位。', { exact: true }).waitFor()
    await page.getByLabel('查找桩号或点位').fill('')
    await page.getByRole('combobox', { name: '点位类型' }).click()
    await page.getByRole('option', { name: '结构物', exact: true }).click()
    assert.equal(await list.getByRole('button').count(), 0)
    assert.equal(await page.getByText('没有符合条件的资料点位。', { exact: true }).count(), 1)
    await clean(s)
    const structured = await session({ structure: true })
    await structured.page.getByRole('combobox', { name: '点位类型' }).click()
    await structured.page.getByRole('option', { name: '结构物', exact: true }).click()
    await structured.page.getByRole('list', { name: '资料点位列表' }).getByRole('button', { name: /合成跨线桥/ }).click()
    await structured.page.getByTestId('route-marker-detail').getByText('桩号：桩号未标注', { exact: true }).waitFor()
    await clean(structured)
  })
  await test('03 放大缩小、俯视立体及巡航实际改变场景', async () => {
    const s = await session(), { page } = s
    const original = await canvasHash(page)
    await page.getByRole('button', { name: '放大', exact: true }).click()
    assert.notEqual(await canvasHash(page), original, 'Zoom must redraw actual scene')
    await page.getByRole('button', { name: '缩小', exact: true }).click()
    await page.getByRole('button', { name: '俯视', exact: true }).click()
    const top = await canvasHash(page)
    await page.getByRole('button', { name: '立体', exact: true }).click()
    assert.notEqual(await canvasHash(page), top, 'View mode must redraw scene')
    await page.getByRole('button', { name: '开始巡航', exact: true }).click()
    await page.getByRole('button', { name: '停止巡航', exact: true }).waitFor()
    const firstView = await page.getByTestId('route-scene-canvas').getAttribute('data-scene-view')
    const first = await canvasHash(page)
    await page.waitForFunction(initial => Math.abs(JSON.parse(document.querySelector('[data-testid="route-scene-canvas"]').getAttribute('data-scene-view')).yaw - JSON.parse(initial).yaw) > .01, firstView, { timeout: 3000 })
    let second = first
    for(let i = 0; i < 10 && second === first; i++) { await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))); second = await canvasHash(page) }
    assert.notEqual(second, first, `Cruise must rotate actual scene; before=${firstView}; after=${await page.getByTestId('route-scene-canvas').getAttribute('data-scene-view')}`)
    await page.getByRole('button', { name: '停止巡航', exact: true }).click()
    await page.getByRole('button', { name: '全线', exact: true }).click()
    await clean(s)
  })
  await test('03b 实际Canvas点位命中与拖动旋转，无伪造DOM标记', async () => {
    const s = await session(), { page } = s, canvas = page.getByTestId('route-scene-canvas')
    const position = await markerPosition(page, data.markers[1].point)
    await canvas.click({ position })
    await page.getByTestId('route-marker-detail').getByText('来源原名：K2+000 核对点', { exact: true }).waitFor()
    const before = JSON.parse(await canvas.getAttribute('data-scene-view')), box = await canvas.boundingBox()
    await page.mouse.move(box.x + box.width * .6, box.y + box.height * .75)
    await page.mouse.down(); await page.mouse.move(box.x + box.width * .6 + 48, box.y + box.height * .75 - 20, { steps: 8 }); await page.mouse.up()
    const after = JSON.parse(await canvas.getAttribute('data-scene-view'))
    assert.notEqual(after.yaw, before.yaw, 'Real pointer drag must change orbit')
    await capture(page, 'route-canvas-selected.png'); await clean(s)
  })
  await test('04 数据加载占位、失败重试及不完整格式明确报错', async () => {
    const gate = deferred(), loading = await session({ routeGate: gate })
    await until(() => gate.used, 'Project-authenticated route must be requested')
    await loading.page.getByText('正在加载线路资料…', { exact: true }).waitFor()
    gate.release(); await loading.page.getByTestId('route-scene-canvas').waitFor(); await clean(loading)
    const failed = await session({ failRoute: true })
    await failed.page.getByText('线路资料暂时无法加载，请重试。', { exact: true }).waitFor()
    failed.state.allowRoute = true
    await failed.page.getByRole('button', { name: '重新加载', exact: true }).click()
    await failed.page.getByTestId('route-scene-canvas').waitFor(); await clean(failed)
    const malformed = await session({ malformed: true })
    await malformed.page.getByText('线路资料格式不完整，请核对来源文件。', { exact: true }).waitFor()
    await clean(malformed)
  })
  await test('05 切换其他项目立即清除线路，返回所属项目重新加载并重置搜索与详情', async () => {
    const s = await session({ structure: true }), { page } = s
    await page.getByRole('list', { name: '资料点位列表' }).getByRole('button', { name: /K2\+000 核对点/ }).click()
    await page.getByLabel('查找桩号或点位').fill('合成跨线桥')
    await page.getByRole('combobox', { name: '点位类型' }).click()
    await page.getByRole('option', { name: '结构物', exact: true }).click()
    await switchProject(page, projects[1])
    await assertPlanRedirect(page)
    assert.equal(await page.getByRole('button', { name: '线路空间总览', exact: true }).count(), 0, 'Other projects must not show the route navigation entry')
    assert.equal(s.state.api.filter(e => e.path.startsWith('/spatial/') && e.project_id === projects[1].id).length, 0, 'Other projects must not request any spatial API')
    await capture(page, 'route-other-project.png')
    const previousRequests = s.state.api.filter(e => e.path === '/spatial/route' && e.project_id === projects[0].id).length
    await switchProject(page, projects[0])
    assert.equal(new URL(page.url()).pathname, '/project-control/plan', 'Returning to the owner project must keep the current plan page')
    assert.equal(s.state.api.filter(e => e.path === '/spatial/route' && e.project_id === projects[0].id).length, previousRequests, 'Project selection alone must not fetch owner geometry')
    await page.getByRole('button', { name: '线路空间总览', exact: true }).click()
    await page.getByTestId('route-scene-canvas').waitFor()
    assert.equal(await page.getByLabel('查找桩号或点位').inputValue(), '', 'Search must reset when changing project')
    assert.equal(await page.getByRole('combobox', { name: '点位类型' }).textContent(), '全部点位', 'Point filter must reset when changing project')
    assert.equal(await page.getByRole('list', { name: '资料点位列表' }).getByRole('button').count(), 4)
    assert.equal(await page.getByTestId('route-marker-detail').count(), 0, 'Prior selection must not survive project changes')
    assert.ok(s.state.api.filter(e => e.path === '/spatial/route' && e.project_id === projects[0].id).length > previousRequests, 'Returning to owner project must fetch its own route again')
    assert.ok(s.state.api.every(e => ['/projects', '/warnings/inbox/messages', '/spatial/route', '/spatial/overview', '/production-cockpit/summary', '/production-cockpit/plans', '/workpoints'].includes(e.path)))
    assert.ok(s.state.api.every(e => e.method === 'GET'))
    await clean(s)
  })
  await test('05b 所属项目迟到响应不得回流到其他项目', async () => {
    const gate = deferred(), s = await session({ routeGate: gate }), { page } = s
    await until(() => gate.used, 'Owner route request must be in flight before switching')
    await page.getByText('正在加载线路资料…', { exact: true }).waitFor()
    await switchProject(page, projects[1])
    await assertPlanRedirect(page)
    gate.release()
    await until(() => s.state.routeInFlight === 0, 'Delayed owner route requests must settle after release')
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
    await assertPlanRedirect(page)
    assert.equal(s.state.api.filter(e => e.path.startsWith('/spatial/') && e.project_id === projects[1].id).length, 0)
    await capture(page, 'route-late-owner-rejected.png'); await clean(s)
  })
  await test('05c 其他项目和管理员直接URL均回计划，无项目不请求任何线路', async () => {
    for(const role of ['manager', 'admin']) {
      const s = await session({ role, initialProjectId: projects[1].id })
      await assertPlanRedirect(s.page)
      assert.equal(await s.page.getByRole('button', { name: '线路空间总览', exact: true }).count(), 0)
      assert.equal(s.state.api.filter(e => e.path.startsWith('/spatial/')).length, 0)
      await clean(s)
    }
    const empty = await session({ noProject: true })
    await assertPlanRedirect(empty.page)
    assert.equal(empty.state.api.filter(e => e.path.startsWith('/spatial/')).length, 0, 'No selected project means no spatial API request')
    await capture(empty.page, 'route-no-project.png'); await clean(empty)
  })
  await test('05d 返回错误项目的线路响应必须拒绝，不渲染场景或来源', async () => {
    const s = await session({ wrongProject: true })
    await s.page.getByText('线路资料与当前项目不一致，请重新加载。', { exact: true }).waitFor()
    await assertNoRouteData(s.page)
    await clean(s)
  })
  await test('05e 真实AuthProvider切换合成账号时先清空来源，新账号不得看见旧线路', async () => {
    const newProjectsGate = deferred(), s = await session({ newProjectsGate }), { page } = s
    await page.getByRole('list', { name: '资料点位列表' }).getByRole('button', { name: /K2\+000 核对点/ }).click()
    await page.getByRole('button', { name: '线路来源与示意边界' }).click()
    await page.getByText('来源文件：合成线路资料.kml', { exact: true }).waitFor()
    await rotateAccount(s)
    await until(() => newProjectsGate.used, 'New identity project list must be loaded through the actual provider')
    await assertRouteUnavailable(page)
    newProjectsGate.release()
    await assertPlanRedirect(page)
    assert.equal(s.state.api.filter(e => e.path.startsWith('/spatial/') && e.identity === 'synthetic-b').length, 0)
    assert.equal(await page.getByRole('button', { name: '线路空间总览', exact: true }).count(), 0)
    await capture(page, 'route-account-isolation.png'); await clean(s)
  })
  await test('05f 旧账号迟到projects响应不得覆盖新账号项目或恢复线路页面', async () => {
    const projectsGate = deferred(), s = await session({ projectsGate }), { page } = s
    await until(() => projectsGate.used, 'Original identity project-list request must be pending')
    await rotateAccount(s)
    await assertPlanRedirect(page)
    projectsGate.release()
    await until(() => s.state.projectInFlight === 0, 'Delayed original identity project-list requests must settle')
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
    await assertPlanRedirect(page)
    assert.equal(await page.getByRole('combobox').filter({ hasText: projects[1].name }).count(), 1, 'New account must keep its authorized selected project')
    assert.equal(await page.getByText(projects[0].name, { exact: true }).count(), 0, 'Old project list must not reappear after account switch')
    assert.equal(s.state.api.filter(e => e.path.startsWith('/spatial/')).length, 0, 'Neither old authorization nor unregistered new projects may request route data')
    await capture(page, 'route-late-old-projects-rejected.png'); await clean(s)
  })
  await test('05g 同名项目、复用编号和停用项目不获得莱基入口或线路请求', async () => {
    for (const project of [
      { ...projects[0], id: projects[1].id },
      { ...projects[0], code: 'OTHER-CODE' },
      { ...projects[0], is_active: false },
    ]) {
      const s = await session({ role: 'admin', projects: [project], initialProjectId: project.id })
      await assertPlanRedirect(s.page)
      assert.equal(await s.page.getByRole('button', { name: '线路空间总览', exact: true }).count(), 0)
      assert.equal(s.state.api.filter(e => e.path.startsWith('/spatial/')).length, 0)
      await clean(s)
    }
  })
  await test('05h 同账号重新登录的新凭据重载线路，旧会话迟到资料不能覆盖', async () => {
    const gate = deferred(), s = await session({ sameAccount: true, routeGate: gate }), { page } = s
    await until(() => gate.used, 'Old synthetic session route request must be pending')
    await rotateAccount(s)
    await until(() => s.state.api.some(e => e.path === '/spatial/route' && e.identity === 'synthetic-b'), 'New token for the same user/project must issue a new route request')
    await page.getByTestId('route-scene-canvas').waitFor()
    await page.getByRole('button', { name: '线路来源与示意边界' }).click()
    await page.getByText('来源文件：合成新会话线路.kml', { exact: true }).waitFor()
    gate.release()
    await until(() => s.state.routeInFlight === 0, 'Old session route requests must finish after release')
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
    await page.getByText('来源文件：合成新会话线路.kml', { exact: true }).waitFor()
    assert.equal(await page.getByText('来源文件：合成线路资料.kml', { exact: true }).count(), 0)
    await capture(page, 'route-same-account-session-isolation.png'); await clean(s)
  })
  await test('06 未确认位置不提供任务深链或重复通用按钮', async () => {
    const s = await session(), { page } = s
    await page.getByText('当前定位 0 项 · 旧资料定位 0 项', { exact: true }).waitFor()
    await page.getByRole('list', { name: '资料点位列表' }).getByRole('button', { name: /K2\+000 核对点/ }).click()
    await page.getByText('此点位尚无当前资料的已确认施工任务。', { exact: true }).waitFor()
    assert.equal(await page.getByTestId('route-task-detail').count(), 0)
    assert.equal(await page.getByRole('button', { name: 'P6关键节点研判', exact: true }).count(), 0)
    assert.equal(await page.getByText(/尚未确认空间绑定/).count(), 0)
    assert.ok(s.state.api.every(e => !['/p6/imports', '/warnings', '/images', '/spatial/tasks'].includes(e.path)), 'Unconfirmed locations cannot imply task evidence, plan or responsibility links')
    // Confirmed task deep-links and destination APIs are independently exercised
    // by route-task-bindings.mjs cases 10-12 with fixed IDs and fact cutoffs.
    await clean(s)
  })
  await test('07 390px全App空间页、来源与点位详情无横向溢出', async () => {
    const s = await session({ mobile: true }), { page } = s
    const widths = await page.evaluate(() => ({ viewport: innerWidth, content: document.documentElement.scrollWidth }))
    assert.ok(widths.content <= widths.viewport + 1, JSON.stringify(widths))
    const canvas = page.getByTestId('route-scene-canvas'), position = await markerPosition(page, data.markers[1].point), box = await canvas.boundingBox()
    await page.touchscreen.tap(box.x + position.x, box.y + position.y)
    await page.getByTestId('route-marker-detail').getByText('来源原名：K2+000 核对点', { exact: true }).waitFor()
    await page.getByRole('button', { name: '线路来源与示意边界' }).click()
    const expanded = await page.evaluate(() => ({ viewport: innerWidth, content: document.documentElement.scrollWidth }))
    assert.ok(expanded.content <= expanded.viewport + 1, JSON.stringify(expanded))
    await page.getByRole('button', { name: '线路来源与示意边界' }).click()
    await capture(page, 'route-mobile-390.png'); await clean(s)
  })
  await test('08 项目经理与管理员均能进入，减少动效偏好禁巡航', async () => {
    for(const role of ['project_manager', 'admin']) {
      const s = await session({ role, reducedMotion: true }), { page } = s
      await page.getByTestId('route-scene-canvas').waitFor()
      assert.equal(await page.getByRole('button', { name: '开始巡航', exact: true }).isEnabled(), false)
      await clean(s)
    }
  })
} finally {
  for(const s of sessions) if(!s.state.closed) { s.state.closed = true; s.options.routeGate?.release(); s.options.projectsGate?.release(); s.options.newProjectsGate?.release(); await s.context.close() }
  await browser.close()
  const passed = results.filter(r => r.passed).length
  const summary = { evidence_scope: 'Full actual App and actual RouteScene; authenticated synthetic owner catalog; unregistered projects redirect to the actual plan page with a deliberate synthetic summary 503; no public asset, live business API, real business binding or engineering measurement', origin, case_filter: caseFilter || null, passed, failed: results.length - passed, case_groups: results.length, session_count: sessions.length, results, unmatched_api: sessions.flatMap(s => s.state.unmatched), external_requests: sessions.flatMap(s => s.state.external), static_asset_requests: sessions.reduce((total, s) => total + s.state.staticAssetRequests, 0), route_api_requests: sessions.flatMap(s => s.state.api.filter(e => e.path === '/spatial/route')), output }
  await writeFile(resolve(output, 'summary.json'), JSON.stringify(summary, null, 2), 'utf8')
  console.log(JSON.stringify({ passed, failed: summary.failed, output }))
  if(summary.failed || summary.unmatched_api.length || summary.external_requests.length) process.exitCode = 1
}
