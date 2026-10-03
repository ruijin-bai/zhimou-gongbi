/** Actual App session isolation with synthetic identities and fail-closed API mocks. */
import assert from 'node:assert/strict'
import { chromium } from 'playwright'

const origin = new URL(process.env.ROUTE_TEST_ORIGIN || 'http://127.0.0.1:3174').origin
assert.ok(['127.0.0.1', 'localhost', '[::1]'].includes(new URL(origin).hostname), 'Only a local App origin is allowed')
const owner = { id: 'd835e63b-cb84-44c6-b6c6-2172c79c2b37', name: '合成线路所属项目', code: 'LEKKI-LOT1-LOT2', is_active: true }
const other = { id: '33333333-3333-4333-8333-333333333333', name: '合成新会话其他项目', code: 'SYNTHETIC-OTHER', is_active: true }
const actor = { id: 'synthetic-project-session-manager', role: 'manager', username: 'synthetic-project-session', full_name: '合成会话经理', project_ids: [owner.id] }
const oldToken = 'synthetic-project-session-old', newToken = 'synthetic-project-session-new'
const safeText = value => String(value).replaceAll(oldToken, '[old-session]').replaceAll(newToken, '[new-session]')
  .replaceAll('synthetic-project-session-password', '[synthetic-password]').replaceAll(actor.username, '[synthetic-user]').slice(0, 2000)
const catalog = {
  catalog_id: 'synthetic-session-route', asset_sha256: 'b'.repeat(64), schema_version: 1,
  title: '合成会话线路', source: { file_name: '合成会话线路.kml', sha256: 'a'.repeat(64), basis: '合成隔离验收点位' },
  origin: { longitude: 3.8, latitude: 6.4 }, bounds: [0, 0, 2000, 1000],
  paths: [{ id: 'synthetic-line', name: '合成线路', points: [[0, 0], [2000, 1000]] }],
  markers: [{ id: 'synthetic-marker', name: '合成K0+000', point: [0, 0], chainage_m: 0, kind: 'chainage' }],
  limits: ['仅合成验收，不是实际工程资料'],
}
const deferred = () => { let release; const promise = new Promise(resolve => { release = resolve }); return { promise, release, used: 0 } }
async function until(condition, message) {
  const started = Date.now()
  while (!condition()) {
    assert.ok(Date.now() - started < 10000, message)
    await new Promise(resolve => setTimeout(resolve, 25))
  }
}
const browser = await chromium.launch(), results = []

async function session(options = {}) {
  const context = await browser.newContext({ serviceWorkers: 'block', viewport: { width: 1440, height: 1000 } })
  await context.addInitScript(({ origin, actor, owner, oldToken, newToken }) => {
    if (location.origin !== origin) return
    localStorage.setItem('token', oldToken)
    localStorage.setItem('user', JSON.stringify(actor))
    localStorage.setItem('currentProjectId', owner.id)
    window.__projectSessionCommits = []
    // Observe actual React commits before passive effects; this catches a stale
    // project snapshot even if an effect subsequently clears the DOM.
    window.__REACT_DEVTOOLS_GLOBAL_HOOK__ = {
      supportsFiber: true,
      renderers: new Map(),
      inject(renderer) {
        const id = this.renderers.size + 1
        this.renderers.set(id, renderer)
        return id
      },
      onScheduleFiberRoot: () => {},
      onCommitFiberUnmount: () => {},
      onCommitFiberRoot: (_renderer, root) => {
        let auth, project
        const stack = [root.current]
        while (stack.length) {
          const fiber = stack.pop(), value = fiber.memoizedProps?.value
          if (value?.login && value?.logout && 'token' in value) auth = value
          if (value?.setCurrentProject && Array.isArray(value.projects)) project = value
          if (fiber.sibling) stack.push(fiber.sibling)
          if (fiber.child) stack.push(fiber.child)
        }
        if (!auth || !project) return
        if (auth.token === oldToken && project.currentProject?.id === owner.id && !window.__oldProjectSetter) window.__oldProjectSetter = project.setCurrentProject
        window.__currentProjectSetter = project.setCurrentProject
        window.__projectSessionCommits.push({
          session: auth.token === newToken ? 'new' : auth.token === oldToken ? 'old' : 'none',
          projects: project.projects.map(item => item.id), current: project.currentProject?.id || null,
          currentName: project.currentProject?.name || null, currentCode: project.currentProject?.code || null,
          loading: project.loading,
        })
      },
    }
  }, { origin, actor, owner, oldToken, newToken })
  const state = { api: [], unexpected: [], errors: [], console: [], completedProjects: [], completedRoutes: [], projectPending: 0, routePending: 0 }
  await context.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url()), method = request.method()
    if (url.origin !== origin || url.pathname.startsWith('/spatial/')) {
      state.unexpected.push({ path: url.pathname, method, reason: 'external or public geometry' })
      return route.abort()
    }
    if (!url.pathname.startsWith('/api/')) return route.continue()
    const path = url.pathname.replace(/^\/api\/v1/, '')
    const authorization = request.headers().authorization
    const identity = authorization === `Bearer ${oldToken}` ? 'old' : authorization === `Bearer ${newToken}` ? 'new' : 'none'
    state.api.push({ path, method, identity, project_id: url.searchParams.get('project_id') })
    const reply = (data, status = 200) => route.fulfill({ status, contentType: 'application/json', headers: { 'Cache-Control': 'private, no-store' }, body: JSON.stringify({ code: status, message: 'synthetic project session replay', data }) })
    if (path === '/auth/login' && method === 'POST') {
      const submitted = request.postDataJSON()
      assert.ok(submitted?.username === actor.username && submitted?.password === 'synthetic-project-session-password' && Object.keys(submitted).length === 2, 'Only the declared synthetic login may enter the mock API')
      return reply({ access_token: newToken, user: { ...actor, project_ids: [other.id] } })
    }
    if (identity === 'none' || method !== 'GET') {
      state.unexpected.push({ path, method, identity })
      return route.abort()
    }
    if (path === '/projects') {
      state.projectPending++
      try {
        const gate = identity === 'old' ? options.oldProjectsGate : options.newProjectsGate
        if (gate) { gate.used++; await gate.promise }
        await reply(identity === 'old' ? [owner] : options.failNewProjects ? null : [other], identity === 'new' && options.failNewProjects ? 503 : 200)
        state.completedProjects.push(identity)
      } catch { /* A context can close an intentionally held mock request. */ }
      finally { state.projectPending-- }
      return
    }
    if (path === '/spatial/route') {
      const projectId = url.searchParams.get('project_id')
      if (identity !== 'old' || projectId !== owner.id) {
        state.unexpected.push({ path, method, identity, project_id: projectId, reason: 'new session must not request the old owner route or other geometry' })
        return route.abort()
      }
      state.routePending++
      try {
        if (options.oldRouteGate) { options.oldRouteGate.used++; await options.oldRouteGate.promise }
        await reply({ project_id: owner.id, catalog })
        state.completedRoutes.push(identity)
      } catch { /* The real RouteOverviewPage cancels obsolete requests. */ }
      finally { state.routePending-- }
      return
    }
    if (path === '/spatial/overview') {
      assert.equal(identity, 'old', 'New session cannot read former project task positions')
      assert.equal(url.searchParams.get('project_id'), owner.id)
      assert.equal(url.searchParams.get('catalog_id'), catalog.catalog_id)
      return reply({ project_id: owner.id, catalog_id: catalog.catalog_id,
        asset_sha256: catalog.asset_sha256, source_sha256: catalog.source.sha256,
        as_of: '2026-10-02', fact_cutoff: '2026-10-02T12:00:00', lifecycle_mode: 'current',
        items: [], notes: [], limited: false })
    }
    if (path === '/warnings/inbox/messages') return reply({ items: [], total: 0, unread: 0, page: 1, page_size: 20 })
    if (path === '/production-cockpit/summary' || path === '/production-cockpit/plans' || path === '/workpoints') {
      assert.equal(url.searchParams.get('project_id'), identity === 'old' ? owner.id : options.failNewProjects ? null : other.id, 'Plan landing must use the current authorized project')
      return path.endsWith('/summary') ? reply(null, 503) : reply([])
    }
    state.unexpected.push({ path, method, identity })
    return route.abort()
  })
  const page = await context.newPage()
  page.on('pageerror', error => state.errors.push(safeText(error.message)))
  page.on('console', message => {
    if (state.console.length < 30) state.console.push({ type: message.type(), text: safeText(message.text()) })
  })
  const current = { context, page, state, options, closed: false }
  try {
    await page.goto(`${origin}/project-control/route`)
    if (options.oldProjectsGate) {
      await until(() => options.oldProjectsGate.used > 0, 'Old project list must be pending before the route is rendered')
      assert.equal(await page.getByRole('heading', { name: '线路空间总览', exact: true }).count(), 0)
      assert.equal(state.api.filter(call => call.path.startsWith('/spatial/')).length, 0)
    } else await page.getByRole('heading', { name: '线路空间总览', exact: true }).waitFor()
    return current
  } catch (error) {
    current.startup = await diagnostics(current)
    error.session = current
    await context.close()
    current.closed = true
    throw error
  }
}
async function diagnostics(s) {
  const url = new URL(s.page.url())
  const summary = { url: safeText(url.origin + url.pathname) }
  try {
    const dom = await s.page.evaluate(() => ({
      title: document.title, root_exists: !!document.getElementById('root'),
      root_children: document.getElementById('root')?.childElementCount || 0,
      body_text_length: document.body?.innerText.length || 0,
      headings: Array.from(document.querySelectorAll('h1,h2,h3')).slice(0, 8).map(element => element.textContent?.slice(0, 160) || ''),
      alerts: Array.from(document.querySelectorAll('[role="alert"]')).slice(0, 5).map(element => element.textContent?.slice(0, 160) || ''),
      vite_error_overlay: !!document.querySelector('vite-error-overlay'),
    }))
    summary.dom = { ...dom, title: safeText(dom.title), headings: dom.headings.map(safeText), alerts: dom.alerts.map(safeText) }
  } catch (error) { summary.dom_error = safeText(error.message) }
  return summary
}
async function rotateCredential(s) {
  // Invoke the actual AuthProvider, following the existing full-App e2e pattern.
  // Every identity and credential in this fresh browser context is synthetic.
  await s.page.evaluate(async actor => {
    const root = document.getElementById('root')
    const key = Object.keys(root).find(key => key.startsWith('__reactContainer$'))
    const stack = [root[key].stateNode.current]
    while (stack.length) {
      const fiber = stack.pop(), value = fiber.memoizedProps?.value
      if (value?.login && value?.logout && value.user?.id === actor.id) {
        await value.login(actor.username, 'synthetic-project-session-password')
        return
      }
      if (fiber.sibling) stack.push(fiber.sibling)
      if (fiber.child) stack.push(fiber.child)
    }
    throw new Error('Actual AuthProvider with synthetic identity not found')
  }, actor)
  await until(() => s.state.api.some(call => call.path === '/projects' && call.identity === 'new'), 'Same ID with a new credential must reload the authorized project list')
}
async function commits(s) { return s.page.evaluate(() => window.__projectSessionCommits) }
async function assertIsolated(s) {
  assert.equal(await s.page.getByRole('heading', { name: '线路空间总览', exact: true }).count(), 0, 'The new identity must not see a global route heading while loading or using another project')
  assert.equal(await s.page.getByTestId('route-scene-canvas').count(), 0, 'Old route Canvas must disappear')
  assert.equal(await s.page.getByRole('button', { name: '线路空间总览', exact: true }).count(), 0, 'Old route navigation must disappear')
  assert.equal(await s.page.getByRole('list', { name: '资料点位列表' }).count(), 0)
  assert.equal(await s.page.getByRole('button', { name: '线路来源与示意边界' }).count(), 0)
  assert.equal(await s.page.getByText(/合成会话线路\.kml|合成K0\+000/).count(), 0)
  const fresh = (await commits(s)).filter(commit => commit.session === 'new')
  assert.ok(fresh.length, 'The actual App must commit the new credential')
  assert.ok(fresh.every(commit => !commit.projects.includes(owner.id) && commit.current !== owner.id), 'No new-credential commit may expose an old authorization snapshot')
  assert.equal(s.state.api.filter(call => call.path.startsWith('/spatial/') && call.identity === 'new').length, 0)
  assert.equal(s.state.api.filter(call => call.path.startsWith('/spatial/') && call.project_id === other.id).length, 0)
}
async function otherReady(s) {
  await s.page.waitForURL('**/project-control/plan')
  await s.page.getByRole('heading', { name: '周计划兑现', exact: true }).waitFor()
  await s.page.getByText('计划兑现数据暂不可用', { exact: true }).waitFor()
  await s.page.getByRole('combobox').filter({ hasText: other.name }).waitFor()
  await assertIsolated(s)
}
async function test(name, options, execute) {
  let s
  const start = Date.now()
  try {
    s = await session(options)
    await execute(s)
    assert.deepEqual(s.state.unexpected, [], 'All APIs must use explicit synthetic mocks')
    assert.deepEqual(s.state.errors, [], 'The actual App must have no runtime errors')
    results.push({ name, passed: true, elapsed_ms: Date.now() - start, api: s.state.api, commits: await commits(s) })
    console.log(`PASS ${name}`)
  } catch (error) {
    s ||= error.session
    const summary = s?.startup || (s && !s.closed ? await diagnostics(s) : undefined)
    results.push({ name, passed: false, error: safeText(error.message), api: s?.state.api, unexpected: s?.state.unexpected, errors: s?.state.errors, console: s?.state.console, page: summary })
    console.log(`FAIL ${name}: ${safeText(error.message)}`)
  } finally {
    for (const gate of [options.oldProjectsGate, options.newProjectsGate, options.oldRouteGate]) gate?.release()
    if (s && !s.closed) await s.context.close()
  }
}

try {
  await test('01 正常所属项目仍显示线路和菜单', {}, async s => {
    await s.page.getByTestId('route-scene-canvas').waitFor()
    assert.ok(await s.page.getByRole('button', { name: '线路空间总览', exact: true }).count() >= 1)
    assert.ok(s.state.api.some(call => call.path === '/spatial/route' && call.identity === 'old' && call.project_id === owner.id))
  })
  const newProjectsGate = deferred()
  await test('02 同ID新token立即隔离旧项目并重新加载其他项目', { newProjectsGate }, async s => {
    await s.page.getByTestId('route-scene-canvas').waitFor()
    await rotateCredential(s)
    await until(() => newProjectsGate.used > 0, 'New project response must be held for the render-time check')
    await assertIsolated(s)
    const fresh = (await commits(s)).filter(commit => commit.session === 'new')
    assert.deepEqual(fresh[0].projects, [], 'The first commit must hide the old list before passive effects')
    assert.equal(fresh[0].current, null)
    newProjectsGate.release()
    await otherReady(s)
  })
  const oldProjectsGate = deferred()
  await test('03 同ID旧projects晚回不能恢复旧授权', { oldProjectsGate }, async s => {
    await until(() => oldProjectsGate.used > 0, 'Old project list must be pending')
    await rotateCredential(s)
    await otherReady(s)
    oldProjectsGate.release()
    await until(() => s.state.projectPending === 0, 'Both project responses must settle')
    await s.page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
    await otherReady(s)
    assert.equal(s.state.api.filter(call => call.path === '/spatial/route').length, 0)
  })
  const oldRouteGate = deferred()
  await test('04 新列表失败清空项目，旧线路晚回不能恢复', { failNewProjects: true, oldRouteGate }, async s => {
    await until(() => oldRouteGate.used > 0, 'Old route response must be pending')
    await rotateCredential(s)
    await s.page.getByRole('combobox').filter({ hasText: '未分配项目，请联系管理员' }).waitFor()
    await s.page.waitForURL('**/project-control/plan')
    await s.page.getByRole('heading', { name: '周计划兑现', exact: true }).waitFor()
    await s.page.getByText('计划兑现数据暂不可用', { exact: true }).waitFor()
    await assertIsolated(s)
    oldRouteGate.release()
    await until(() => s.state.routePending === 0 && s.state.projectPending === 0, 'Held route and failed project list must settle')
    await s.page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
    await assertIsolated(s)
    const latest = (await commits(s)).at(-1)
    assert.deepEqual(latest.projects, []); assert.equal(latest.current, null); assert.equal(latest.loading, false)
    assert.equal(await s.page.evaluate(() => localStorage.getItem('currentProjectId')), null)
  })
  await test('05 过期回调和非授权项目不能改变当前项目', {}, async s => {
    await s.page.getByTestId('route-scene-canvas').waitFor()
    await rotateCredential(s)
    await otherReady(s)
    await s.page.evaluate(({ owner, other }) => {
      window.__oldProjectSetter(owner)
      window.__currentProjectSetter(owner)
      window.__currentProjectSetter({ ...other, name: owner.name, code: owner.code })
    }, { owner, other })
    await s.page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
    await otherReady(s)
    const latest = (await commits(s)).at(-1)
    assert.equal(latest.current, other.id); assert.equal(latest.currentName, other.name); assert.equal(latest.currentCode, other.code)
    assert.equal(await s.page.evaluate(() => localStorage.getItem('currentProjectId')), other.id)
  })
} finally {
  await browser.close()
  const passed = results.filter(result => result.passed).length
  console.log(JSON.stringify({ scope: 'Actual App; synthetic same-ID credentials, project lists and route only; no live APIs, originals or external calls', passed, total: results.length, results }, null, 2))
  if (passed !== 5 || results.length !== 5) process.exitCode = 1
}
