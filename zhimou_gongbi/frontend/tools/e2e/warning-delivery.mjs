/** Full App notification delivery UI: synthetic identity/API only, no actual send. */
import assert from 'node:assert/strict'
import { chromium } from 'playwright'

const origin = new URL(process.env.WARNING_DELIVERY_TEST_ORIGIN || 'http://127.0.0.1:3174').origin
assert.ok(['127.0.0.1', 'localhost', '[::1]'].includes(new URL(origin).hostname), 'Only a loopback App origin is allowed')
const projects = [
  { id: '55555555-5555-4555-8555-555555555555', code: 'SYNTHETIC-NOTIFY-A', name: '合成通知项目A', is_active: true },
  { id: '66666666-6666-4666-8666-666666666666', code: 'SYNTHETIC-NOTIFY-B', name: '合成通知项目B', is_active: true },
]
const actor = { id: 'synthetic-notification-manager', username: 'synthetic-notification-login', full_name: '合成通知经理', role: 'manager', project_ids: projects.map(item => item.id) }
const oldToken = 'synthetic-notification-old', newToken = 'synthetic-notification-new'
const safeText = value => String(value).replaceAll(oldToken, '[old-session]').replaceAll(newToken, '[new-session]')
  .replaceAll('synthetic-notification-password', '[synthetic-password]').replaceAll(actor.username, '[synthetic-user]').slice(0, 2000)
const warningId = '77777777-7777-4777-8777-777777777777'
const item = (id, changes = {}) => ({ id, warning_id: warningId, channel: 'webhook', recipient_ref: '合成项目网关别名', status: 'failed', attempt: 3, next_attempt_at: null, receipt: null, last_error: '合成终态失败，请核对网关', created_at: '2026-10-02T12:00:00', ...changes })
function payload(projectId, identity, state, options) {
  if (projectId === projects[1].id || identity === 'new') return {
    items: [], pending: 0, counts: { pending: 0, failed: 0, delivered: 1, retrying: 0 },
    channels: [{ channel: 'webhook', label: '项目通知网关', state: 'configured', target_count: 1 }], scheduler_enabled: false, total: 1, items_limit: 100,
  }
  const failed = item('synthetic-failed', { attempt: state.attempt, status: state.requeued ? 'pending' : 'failed', last_error: state.requeued ? null : '合成终态失败，请核对网关', next_attempt_at: state.requeued ? '2026-10-02T12:30:00' : null })
  const items = [failed,
    item('synthetic-delivered', { channel: 'in_app', recipient_ref: 'synthetic-user-id', status: 'delivered', attempt: 0, receipt: 'in_app:synthetic-delivered', last_error: null }),
    item('synthetic-legacy', { warning_id: null, recipient_ref: '合成旧通知别名' }),
    item('synthetic-unknown', { channel: 'synthetic-channel', status: 'pending', attempt: 1, next_attempt_at: '2026-10-02T12:30:00', last_error: null }),
  ]
  if (options.oldContract) return { items, pending: 137 }
  return { items, pending: 137, counts: { pending: 137, failed: state.requeued ? 5 : 6, delivered: 245, retrying: 11 },
    channels: [{ channel: 'webhook', label: '项目通知网关', state: options.channelState || 'disabled', target_count: 1 }],
    scheduler_enabled: false, total: 388, items_limit: 100 }
}
const deferred = () => { let release; const promise = new Promise(resolve => { release = resolve }); return { promise, release, used: 0 } }
async function until(condition, message) {
  const start = Date.now()
  while (!condition()) { assert.ok(Date.now() - start < 10000, message); await new Promise(resolve => setTimeout(resolve, 25)) }
}
const browser = await chromium.launch(), results = []

async function session(options = {}) {
  const context = await browser.newContext({ serviceWorkers: 'block', viewport: { width: options.mobile ? 390 : 1440, height: options.mobile ? 844 : 1000 }, isMobile: !!options.mobile, hasTouch: !!options.mobile })
  const role = options.role || 'manager'
  const state = { api: [], unexpected: [], errors: [], console: [], attempt: 3, requeued: false, failOutbox: false, conflictOnce: !!options.conflictOnce, oldPending: 0, newPending: 0, requeues: [] }
  await context.addInitScript(({ origin, actor, projects, role, oldToken }) => {
    if (location.origin !== origin || sessionStorage.getItem('synthetic-delivery-init')) return
    localStorage.setItem('token', oldToken); localStorage.setItem('user', JSON.stringify({ ...actor, role }))
    localStorage.setItem('currentProjectId', projects[0].id)
    sessionStorage.setItem('synthetic-delivery-init', '1')
  }, { origin, actor, projects, role, oldToken })
  await context.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url()), method = request.method()
    if (url.origin !== origin || url.pathname.startsWith('/spatial/')) { state.unexpected.push({ path: url.pathname, method, reason: 'external or public geometry' }); return route.abort() }
    if (!url.pathname.startsWith('/api/')) return route.continue()
    const path = url.pathname.replace(/^\/api\/v1/, '')
    const authorization = request.headers().authorization
    const identity = authorization === `Bearer ${oldToken}` ? 'old' : authorization === `Bearer ${newToken}` ? 'new' : 'none'
    const projectId = url.searchParams.get('project_id')
    state.api.push({ path, method, identity, project_id: projectId })
    const reply = (data, status = 200, message = 'synthetic notification replay') => route.fulfill({ status, contentType: 'application/json', headers: { 'Cache-Control': 'private, no-store' }, body: JSON.stringify({ code: status, data, message }) })
    if (path === '/auth/login' && method === 'POST') {
      const submitted = request.postDataJSON()
      if (submitted?.username !== actor.username || submitted?.password !== 'synthetic-notification-password' || Object.keys(submitted).length !== 2) { state.unexpected.push({ path, method, reason: 'undeclared login' }); return route.abort() }
      return reply({ access_token: newToken, user: { ...actor, role, project_ids: [projects[1].id] } })
    }
    if (identity === 'none') { state.unexpected.push({ path, method, reason: 'undeclared session' }); return route.abort() }
    if (method === 'GET' && path === '/projects') return reply(identity === 'old' ? projects : [projects[1]])
    if (method === 'GET' && path === '/warnings/inbox/messages') return reply({ items: [], total: 0, unread: 0, page: 1, page_size: 20 })
    if (method === 'GET' && path === '/warnings') return reply({ items: [], total: 0, page: 1, page_size: 20, counts: { open: 0, acknowledged: 0, in_progress: 0, pending_review: 0, closed: 0, dismissed: 0, evidence_insufficient_open: 0 } })
    if (method === 'GET' && path === '/warnings/outbox/pending') {
      if (!['manager', 'admin'].includes(role) || !projects.some(project => project.id === projectId) || (identity === 'new' && projectId !== projects[1].id)) {
        state.unexpected.push({ path, method, project_id: projectId, reason: 'wrong role or current session project' }); return route.abort()
      }
      const old = identity === 'old' && projectId === projects[0].id
      if (old) state.oldPending++; else state.newPending++
      const captured = payload(projectId, identity, state, options), failed = state.failOutbox
      try {
        const gate = old ? options.oldGate : options.newGate
        if (gate) { gate.used++; await gate.promise }
        await reply(failed ? null : captured, failed ? 503 : 200, failed ? '合成通知读取暂不可用' : 'synthetic notification replay')
      } catch { /* Scope changes can cancel a former mock response. */ }
      finally { if (old) state.oldPending--; else state.newPending-- }
      return
    }
    if (method === 'POST' && path === '/warnings/outbox/synthetic-failed/retry') {
      if (!['manager', 'admin'].includes(role) || projectId !== projects[0].id || identity !== 'old') { state.unexpected.push({ path, method, project_id: projectId, reason: 'requeue scope violation' }); return route.abort() }
      const body = request.postDataJSON()
      state.requeues.push({ expected_attempt: body?.expected_attempt, note: body?.note, project_id: projectId })
      assert.ok(Number.isInteger(body?.expected_attempt) && body.expected_attempt >= 0 && typeof body?.note === 'string' && body.note.trim().length > 0 && body.note.length <= 500, 'A requeue needs the current attempt and a short reason')
      if (state.conflictOnce) { state.conflictOnce = false; state.attempt = 4; return reply(null, 409, '投递记录已更新') }
      assert.equal(body.expected_attempt, state.attempt, 'Requeue must use the refreshed attempt')
      state.requeued = true
      return reply(item('synthetic-failed', { status: 'pending', attempt: state.attempt, last_error: null, next_attempt_at: '2026-10-02T12:30:00' }))
    }
    if (method === 'GET' && (path === '/daily-logs' || path === '/images')) return reply({ items: [], total: 0, page: 1, page_size: 20 })
    if (method === 'GET' && path === '/daily-logs/report-candidates') return reply({ candidates: [], total: 0, filled_today: 0, target_date: '2026-10-02', plan_week: null, plan_week_note: '合成空队列' })
    state.unexpected.push({ path, method, identity }); return route.abort()
  })
  const page = await context.newPage()
  page.on('pageerror', error => state.errors.push(safeText(error.message)))
  page.on('console', message => { if (state.console.length < 20) state.console.push({ type: message.type(), text: safeText(message.text()) }) })
  const s = { context, page, state, options, closed: false }
  try {
    await page.goto(`${origin}/project-control/warnings`)
    if (role === 'technician') await page.waitForURL('**/dashboard')
    else await page.getByRole('heading', { name: '预警处置', exact: true }).waitFor()
    return s
  } catch (error) { error.session = s; throw error }
}
const panel = s => s.page.getByTestId('notification-delivery-panel')
async function ready(s, failure = false) { await panel(s).getByText(failure ? '失败 0' : '失败 6', { exact: true }).waitFor() }
async function expand(s) { await panel(s).getByRole('button', { name: /投递明细/ }).click() }
async function rotate(s) {
  await s.page.evaluate(async actor => {
    const root = document.getElementById('root'), key = Object.keys(root).find(value => value.startsWith('__reactContainer$'))
    const stack = [root[key].stateNode.current]
    while (stack.length) {
      const fiber = stack.pop(), value = fiber.memoizedProps?.value
      if (value?.login && value?.logout && value.user?.id === actor.id) { await value.login(actor.username, 'synthetic-notification-password'); return }
      if (fiber.sibling) stack.push(fiber.sibling)
      if (fiber.child) stack.push(fiber.child)
    }
    throw new Error('Synthetic actual AuthProvider not found')
  }, actor)
}
async function switchProject(s) {
  await s.page.getByRole('combobox').filter({ hasText: projects[0].name }).click()
  await s.page.getByRole('option', { name: projects[1].name, exact: true }).click()
}
async function noOldDetail(s) {
  assert.equal(await panel(s).getByText(/合成终态失败|合成旧通知别名|合成项目网关别名/).count(), 0, 'Prior project error and recipients must not be visible')
  assert.equal(await s.page.getByRole('dialog', { name: '重新排队', exact: true }).count(), 0, 'Prior retry draft must close on scope changes')
}
async function test(name, options, execute) {
  let s
  try {
    s = await session(options)
    await execute(s)
    assert.deepEqual(s.state.unexpected, [], 'All business APIs must be intercepted with explicit synthetic mocks')
    assert.deepEqual(s.state.errors, [], 'The actual App must have no runtime errors')
    results.push({ name, passed: true, api: s.state.api, requeues: s.state.requeues })
    console.log(`PASS ${name}`)
  } catch (error) {
    s ||= error.session
    const page = s && !s.page.isClosed() ? { path: new URL(s.page.url()).pathname, summary: safeText(await s.page.locator('body').innerText().catch(() => '')) } : undefined
    results.push({ name, passed: false, error: safeText(error.message), api: s?.state.api, unexpected: s?.state.unexpected, errors: s?.state.errors, console: s?.state.console, page })
    console.log(`FAIL ${name}: ${safeText(error.message)}`)
  } finally {
    for (const gate of [options.oldGate, options.newGate]) gate?.release()
    if (s) await s.context.close()
  }
}

try {
  await test('01 完整统计超过100且终态失败可见，投递与已读分开', {}, async s => {
    await ready(s)
    for (const text of ['待发 137', '失败 6', '已投递 245', '重试中 11']) await panel(s).getByText(text, { exact: true }).waitFor()
    await panel(s).getByText('配置状态不代表已发送；已投递不代表收件人已读。', { exact: true }).waitFor()
    assert.equal(await panel(s).getByRole('listitem').count(), 0, 'Details start collapsed')
    await expand(s)
    await panel(s).getByText('明细仅显示最近 100 条；上方统计覆盖当前项目完整队列。', { exact: true }).waitFor()
    const delivered = s.page.getByTestId('delivery-synthetic-delivered')
    await delivered.getByText('站内通知', { exact: true }).waitFor()
    await delivered.getByText('投递回执：in_app:synthetic-delivered', { exact: true }).waitFor()
    assert.equal(await delivered.getByRole('button').count(), 0, 'Delivered in-app records have no send action')
    assert.equal(await delivered.getByText('已读', { exact: true }).count(), 0)
    const legacy = s.page.getByTestId('delivery-synthetic-legacy')
    assert.equal(await legacy.getByRole('button', { name: '重新排队', exact: true }).count(), 0)
    await legacy.getByText('该通知未关联预警，不能从此页重新排队。', { exact: true }).waitFor()
    await s.page.getByTestId('delivery-synthetic-unknown').getByText('synthetic-channel', { exact: true }).waitFor()
  })
  await test('02 禁用配置和关闭调度可见，重排不立即发送', {}, async s => {
    await ready(s)
    await panel(s).getByText('项目通知网关 · 未启用 · 目标 1', { exact: true }).waitFor()
    await panel(s).getByText('后台自动投递未启用，排队后等待后台投递。', { exact: true }).waitFor()
    await expand(s)
    await s.page.getByTestId('delivery-synthetic-failed').getByRole('button', { name: '重新排队', exact: true }).click()
    const dialog = s.page.getByRole('dialog', { name: '重新排队', exact: true })
    await dialog.getByText('外部渠道尚未启用或未正确配置，重新排队后也不会发送。', { exact: true }).waitFor()
    assert.ok(await dialog.getByRole('button', { name: '确认重新排队', exact: true }).isDisabled())
    await dialog.getByLabel('重排原因').fill('合成重排原因')
    await dialog.getByRole('button', { name: '确认重新排队', exact: true }).click()
    await s.page.getByText('已重新排队，等待后台投递；本次操作没有立即发送。', { exact: true }).waitFor()
    await panel(s).getByText('失败 5', { exact: true }).waitFor()
    assert.equal(s.state.requeues.length, 1)
    assert.ok(s.state.api.filter(call => call.method === 'POST').every(call => call.path.endsWith('/retry')), 'Only queueing occurs; no dispatch/send API is allowed')
  })
  await test('03 刷新失败明确暂不可用，旧失败明细清空后可刷新恢复', {}, async s => {
    await ready(s); await expand(s)
    s.state.failOutbox = true
    await s.page.getByRole('button', { name: '刷新', exact: true }).click()
    await panel(s).getByText('通知投递暂不可用：合成通知读取暂不可用', { exact: true }).waitFor()
    assert.equal(await panel(s).getByText('待发 0', { exact: true }).count(), 0)
    assert.equal(await panel(s).getByText(/合成终态失败/).count(), 0)
    s.state.failOutbox = false
    await panel(s).getByRole('button', { name: '刷新通知', exact: true }).click()
    await ready(s)
  })
  await test('04 409保留原因并刷新尝试次数，重交仅排队', { conflictOnce: true }, async s => {
    await ready(s); await expand(s)
    await s.page.getByTestId('delivery-synthetic-failed').getByRole('button', { name: '重新排队', exact: true }).click()
    const dialog = s.page.getByRole('dialog', { name: '重新排队', exact: true })
    await dialog.getByLabel('重排原因').fill('合成冲突后仍保留的原因')
    await dialog.getByRole('button', { name: '确认重新排队', exact: true }).click()
    await dialog.getByText(/投递记录已更新.*输入已保留/).waitFor()
    await s.page.getByTestId('delivery-synthetic-failed').getByText('尝试 4 次', { exact: true }).waitFor()
    assert.equal(await dialog.getByLabel('重排原因').inputValue(), '合成冲突后仍保留的原因')
    await dialog.getByRole('button', { name: '确认重新排队', exact: true }).click()
    await s.page.getByText('已重新排队，等待后台投递；本次操作没有立即发送。', { exact: true }).waitFor()
    assert.deepEqual(s.state.requeues.map(value => value.expected_attempt), [3, 4])
    assert.ok(s.state.requeues.every(value => value.note === '合成冲突后仍保留的原因'))
  })
  const projectOld = deferred(), projectNew = deferred()
  await test('05 项目切换加载期间无旧明细，晚到回包不能恢复', { oldGate: projectOld, newGate: projectNew }, async s => {
    await until(() => projectOld.used > 0, 'Old project outbox must be pending')
    await switchProject(s)
    await until(() => projectNew.used > 0, 'New project outbox must be pending')
    await panel(s).getByText('核对当前项目通知投递…', { exact: true }).waitFor()
    await noOldDetail(s)
    projectNew.release(); await ready(s, true)
    projectOld.release(); await until(() => s.state.oldPending === 0, 'Old project response must settle')
    await s.page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
    await ready(s, true); await noOldDetail(s)
  })
  const tokenOld = deferred(), tokenNew = deferred()
  await test('06 同ID新token隔离旧回包和当前项目', { oldGate: tokenOld, newGate: tokenNew }, async s => {
    await until(() => tokenOld.used > 0, 'Old session outbox must be pending')
    await rotate(s)
    await until(() => tokenNew.used > 0, 'New session authorization must fetch its outbox')
    await panel(s).getByText('核对当前项目通知投递…', { exact: true }).waitFor(); await noOldDetail(s)
    tokenNew.release(); await ready(s, true)
    tokenOld.release(); await until(() => s.state.oldPending === 0, 'Old credential response must settle')
    await s.page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
    await ready(s, true); await noOldDetail(s)
    assert.ok(s.state.api.filter(call => call.path === '/warnings/outbox/pending' && call.identity === 'new').every(call => call.project_id === projects[1].id))
  })
  await test('07 新账号凭据切换关闭旧重排草稿', {}, async s => {
    await ready(s); await expand(s)
    await s.page.getByTestId('delivery-synthetic-failed').getByRole('button', { name: '重新排队', exact: true }).click()
    await s.page.getByRole('dialog', { name: '重新排队', exact: true }).getByLabel('重排原因').fill('合成旧会话备注')
    await rotate(s); await ready(s, true); await noOldDetail(s)
    assert.equal(await s.page.getByText('合成旧会话备注', { exact: true }).count(), 0)
    assert.equal(s.state.requeues.length, 0)
  })
  await test('08 技术员无通知投递API或面板', { role: 'technician' }, async s => {
    await s.page.getByRole('button', { name: '记录今日施工', exact: true }).waitFor()
    assert.equal(await panel(s).count(), 0)
    assert.equal(s.state.api.filter(call => call.path.startsWith('/warnings/outbox')).length, 0)
  })
  await test('09 390px完整明细和重排对话框不溢出', { mobile: true }, async s => {
    await ready(s); await expand(s)
    const fit = async () => {
      const dimensions = await s.page.evaluate(() => ({ viewport: innerWidth, width: document.documentElement.scrollWidth }))
      assert.ok(dimensions.width <= dimensions.viewport + 1, 'Notification panel must fit the mobile viewport')
    }
    await fit()
    await s.page.getByTestId('delivery-synthetic-failed').getByRole('button', { name: '重新排队', exact: true }).click()
    await s.page.getByRole('dialog', { name: '重新排队', exact: true }).getByLabel('重排原因').fill('合成移动端原因')
    await fit()
  })
  await test('10 旧契约缺统计渠道时明确未知，不猜零值', { oldContract: true }, async s => {
    await panel(s).getByText('待发 137', { exact: true }).waitFor()
    await panel(s).getByText('完整投递统计信息未获取；待发之外的数量尚不明确。', { exact: true }).waitFor()
    await panel(s).getByText('外部渠道信息未获取。', { exact: true }).waitFor()
    for (const label of ['失败 —', '已投递 —', '重试中 —']) await panel(s).getByText(label, { exact: true }).waitFor()
    assert.equal(await panel(s).getByText('失败 0', { exact: true }).count(), 0)
  })
  for (const [state, label] of [['not_configured', '待配置'], ['invalid', '配置无效'], ['configured', '已配置']]) {
    await test(`11 ${state}渠道状态可见且不冒称已发送`, { channelState: state }, async s => {
      await ready(s)
      await panel(s).getByText(`项目通知网关 · ${label} · 目标 1`, { exact: true }).waitFor()
      await panel(s).getByText('配置状态不代表已发送；已投递不代表收件人已读。', { exact: true }).waitFor()
      assert.equal(s.state.requeues.length, 0)
    })
  }
} finally {
  await browser.close()
  const passed = results.filter(result => result.passed).length
  console.log(JSON.stringify({ scope: 'Actual App with explicit synthetic project/auth/warning/outbox mocks; no live API, originals, external send or dispatch', passed, total: results.length, results }, null, 2))
  if (passed !== 13 || results.length !== 13) process.exitCode = 1
}
