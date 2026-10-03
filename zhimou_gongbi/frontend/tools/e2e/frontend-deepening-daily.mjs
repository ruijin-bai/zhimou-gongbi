/** Independent UI failure acceptance: real App, isolated local synthetic API transport only. */
import fs from 'node:fs'
import path from 'node:path'
import assert from 'node:assert/strict'
import { chromium } from 'playwright'

const base = process.env.ZHIMOU_UI_TEST_BASE || 'http://127.0.0.1:3918'
const target = new URL(base)
if (!['127.0.0.1', 'localhost'].includes(target.hostname) || target.port !== '3918') throw new Error('This test is restricted to isolated port 3918')
const out = path.resolve('output/playwright/frontend-deepening/daily-tests')
fs.mkdirSync(out, { recursive: true })
const results = { mode: 'real-app-synthetic-transport', base, isolation: { port: 3918, api: 'all intercepted', externalNetwork: 'aborted', serviceWorkers: 'blocked' }, started_at: new Date().toISOString(), cases: [] }
const browser = await chromium.launch()
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jS1EAAAAASUVORK5CYII=', 'base64')
const project = { id: 'syn-a', code: 'SYNTHETIC', name: '隔离故障验收项目', status: 'active', is_active: true }
const wp = { id: 'syn-wp', project_id: project.id, name: '测试分项', code: 'SYN-01', node_type: 'subdivision', status: 'active', parent_id: null }
const image = { id: 'syn-image', project_id: project.id, workpoint_id: wp.id, workpoint_name: wp.name, original_filename: '合成现场影像.png', file_type: 'png', file_size: '1 KB', capture_time: '2026-06-02T08:00:00', created_at: '2026-06-02T09:00:00', recognition_status: 'pending', uploaded_by: 'syn-user', capture_method: 'phone' }
const serverTemplate = { id: 'syn-log', project_id: project.id, workpoint_id: wp.id, workpoint_name: wp.name, construction_part: wp.name, date: '2026-06-02', status: 'draft', version: 1, updated_at: '2026-06-02T12:00:00Z', process: '服务器施工内容', completion: '服务器完成情况', issues: '无', personnel_count: 2, machinery_count: 1, quantity_done: 6, quantity_unit: 'm³', completion_percent: 20, daily_output_value: 600, image_count: 0, ready: true, missing: [], images: [], field_values: {}, statistics_ready: true }
const draft = { v: 1, logId: 'syn-log', serverUpdatedAt: serverTemplate.updated_at, values: { completion: '本地未保存的施工内容' }, savedAt: '2026-06-02T12:02:00Z' }

function deferred() { let resolve; const promise = new Promise(r => { resolve = r }); return { promise, resolve } }
function operationGate() { return { arrived: deferred(), release: deferred(), done: deferred() } }
async function bounded(promise, label) { let timeout; try { return await Promise.race([promise, new Promise((_, reject) => { timeout = setTimeout(() => reject(new Error(`Timed out waiting for ${label}`)), 15000) })]) } finally { clearTimeout(timeout) } }
const clone = value => structuredClone(value)

async function session(role = 'technician', options = {}) {
  const context = await browser.newContext({ serviceWorkers: 'block', viewport: options.mobile ? { width: 390, height: 844 } : { width: 1440, height: 960 }, timezoneId: 'Africa/Lagos', ...(options.mobile ? { isMobile: true, hasTouch: true } : {}) })
  const user = { id: 'syn-user', username: 'synthetic-user', full_name: '隔离验收用户', role, project_id: project.id }
  await context.addInitScript(({ user, localDraft, origin }) => {
    if (location.origin !== origin) return
    localStorage.setItem('token', 'synthetic-ui-token'); localStorage.setItem('user', JSON.stringify(user)); localStorage.setItem('currentProjectId', 'syn-a')
    localStorage.setItem('zhimou:mobile:token', 'synthetic-ui-token'); localStorage.setItem('zhimou:mobile:user', JSON.stringify(user)); localStorage.setItem('zhimou:mobile:project', 'syn-a')
    localStorage.removeItem('zhimou.homeView')
    if (localDraft) localStorage.setItem('zhimou.dailyLogDraft.syn-log', JSON.stringify(localDraft))
  }, { user, localDraft: options.localDraft, origin: target.origin })
  const state = { writes: [], reads: [], errors: [], externalAborts: [], server: { ...clone(serverTemplate), ...(options.log || {}) }, failPatch: !!options.failPatch, serial: 0, uploads: 0, gates: options.gates || {}, unknownApi: [] }
  if (options.images) { state.server.images = [clone(image)]; state.server.image_count = 1 }
  const mutate = values => { Object.assign(state.server, values); state.server.version += 1; state.server.updated_at = `2026-06-02T12:00:${String(++state.serial).padStart(2, '0')}Z` }
  const gated = async key => {
    const gate = state.gates[key]
    if (gate) { gate.arrived.resolve(); await gate.release.promise }
    return gate
  }
  await context.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url()), p = url.pathname.replace('/api/v1', ''), method = request.method()
    if (url.origin !== target.origin) { state.externalAborts.push(url.origin); return route.abort() }
    if (!url.pathname.startsWith('/api/')) return route.continue()
    if (method === 'GET') state.reads.push(p)
    else if (!['HEAD', 'OPTIONS'].includes(method)) { let payload; try { payload = request.postDataJSON() } catch { payload = 'synthetic multipart' } state.writes.push({ path: p, method, payload }) }
    const json = data => route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, data, message: 'ok' }) })
    if (p === '/projects') return json([project])
    if (p === '/workpoints') return json([wp])
    if (p === '/workpoints/tree') return json([{ ...wp, children: [] }])
    if (p === '/daily-logs/report-candidates') return json({ target_date: '2026-06-02', total: 1, filled_today: 0, plan_week_note: '', candidates: [{ workpoint_id: wp.id, name: wp.name, code: wp.code, source: 'week_plan', source_label: '合成候选', filled_today: false, reported_yesterday: true, quantity_unit: 'm³', ...(options.suggested ? { suggested_daily_quantity: 9 } : {}) }] })
    if (p === '/daily-logs/status-counts') return json({ all: 1, draft: 1, submitted: 0, pending_review: 0, returned: 0 })
    if (p === '/daily-logs' && method === 'GET') return json({ items: [state.server], total: 1, page: 1, page_size: 25 })
    if (p === '/daily-logs' && method === 'POST') { mutate(request.postDataJSON()); return json(state.server) }
    if (p === '/daily-logs/syn-log/readiness') return json({ ready: true, missing: [], image_count: state.server.images.length, statistics_ready: true })
    if (p === '/daily-logs/syn-log/versions') return json([])
    if (p === '/daily-logs/syn-log' && method === 'GET') return json(state.server)
    if (p === '/daily-logs/syn-log' && method === 'PATCH') {
      const gate = await gated('patch')
      if (state.failPatch) { await route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ code: 500, message: '保存失败（合成故障）' }) }); gate?.done.resolve(); return }
      mutate(request.postDataJSON()); await json(state.server); gate?.done.resolve(); return
    }
    if (p === '/daily-logs/syn-log/submit') { mutate({ status: 'pending_review' }); return json(state.server) }
    if (p === '/daily-logs/syn-log/copy-from-previous') { const gate = await gated('copy'); mutate({ process: '复制的常用工序内容' }); await json({ copied_fields: ['process'], source_date: '2026-06-01', log: state.server }); gate?.done.resolve(); return }
    if (p === '/daily-logs/syn-log/images' && method === 'POST') { const gate = await gated('bind'); mutate({ images: [clone(image)], image_count: 1 }); await json({}); gate?.done.resolve(); return }
    if (p === '/daily-logs/syn-log/images/syn-image' && method === 'DELETE') { const gate = await gated('unbind'); mutate({ images: [], image_count: 0 }); await json({}); gate?.done.resolve(); return }
    if (p === '/recognition/recognize-batch') { const gate = await gated('recognize'); mutate({ images: state.server.images.map(item => ({ ...item, recognition_status: 'recognized' })) }); await json([]); gate?.done.resolve(); return }
    if (p === '/images/upload' && method === 'POST') { const gate = await gated('upload'); state.uploads += 1; await json([{ ...image, id: options.mobile ? `syn-mobile-image-${state.uploads}` : image.id }]); gate?.done.resolve(); return }
    if (p === '/images/uploaders') return json([{ id: user.id, name: user.full_name }])
    if (p === '/images') return json({ items: [{ ...image, ...(url.searchParams.get('unassigned') === 'true' ? { workpoint_id: null } : {}) }], total: 1, page: 1, page_size: 20 })
    if (p.endsWith('/thumbnail') || p.endsWith('/file')) return route.fulfill({ contentType: 'image/png', body: png })
    if (p.endsWith('/related-logs')) return json([])
    if (p.startsWith('/images/')) return json(image)
    if (p.startsWith('/ai-observations/')) return json([])
    if (p.includes('/dashboard/kpi')) return json({ pending_review_count: 0, active_workpoints: 1, total_workpoints: 1, total_images: state.uploads })
    if (p.includes('/issues/stats')) return json({ active: 0, overdue: 0 })
    if (p === '/reports/weekly' || p === '/reports/monthly') return json([])
    if (p.includes('multi-project')) return json([])
    state.unknownApi.push({ path: p, method })
    return json({ items: [], total: 0 })
  })
  context.on('page', page => page.on('pageerror', error => state.errors.push(error.message)))
  const page = await context.newPage()
  page.setDefaultTimeout(15000)
  return { context, page, state, user }
}
async function gotoDaily(s) { await s.page.goto(`${base}/daily-logs/syn-log`); await s.page.locator('[data-testid="daily-workbench"]').waitFor() }
const completion = s => s.page.getByRole('textbox', { name: '完成情况', exact: true, includeHidden: true })
async function waitUnlocked(s) { await s.page.waitForFunction(() => { const input = document.querySelector('[aria-label="完成情况"]'); return input && !input.disabled }) }
async function assertLocked(s) {
  assert.ok(await s.page.locator('[data-testid="daily-workbench"] input:visible, [data-testid="daily-workbench"] textarea:visible').evaluateAll(inputs => inputs.length > 0 && inputs.every(input => input.disabled)), 'all visible editor fields must lock during mutation')
  for (const pattern of [/^保存草稿$|^保存中…$/, /^提交复核$|^提交中…$/, /^上传照片$/, /^从影像库选$/]) {
    const button = s.page.getByRole('button', { name: pattern, includeHidden: true }).first()
    assert.equal(await button.isDisabled(), true, `${pattern} must lock`)
  }
  const unbind = s.page.getByRole('button', { name: '解除影像绑定', exact: true, includeHidden: true })
  if (await unbind.count()) assert.equal(await unbind.first().isDisabled(), true)
  const recognize = s.page.getByRole('button', { name: /^识别 .*张待识别影像$|^重新识别影像$|^识别处理中…$/, includeHidden: true })
  if (await recognize.count()) assert.equal(await recognize.first().isDisabled(), true)
  const more = s.page.getByRole('button', { name: '记录操作', exact: true })
  if (await more.count()) {
    await more.click()
    assert.equal(await s.page.getByRole('menuitem', { name: '复制上一条常用内容', exact: true }).isDisabled(), true)
    await s.page.keyboard.press('Escape')
    await s.page.getByRole('menu').waitFor({ state: 'hidden' })
  }
}
async function triggerMutation(s, operation) {
  if (operation === 'upload') { await s.page.locator('[data-testid="daily-workbench"] input[type="file"]').setInputFiles({ name: 'daily-synthetic.png', mimeType: 'image/png', buffer: png }); return }
  if (operation === 'bind') {
    await s.page.getByRole('button', { name: '从影像库选', exact: true }).click()
    const dialog = s.page.getByRole('dialog').filter({ hasText: '从影像库选择' })
    await dialog.locator('img').first().click()
    await dialog.getByRole('button', { name: '绑定 1 张', exact: true }).click(); return
  }
  if (operation === 'copy') { await s.page.getByRole('button', { name: '记录操作', exact: true }).click(); await s.page.getByRole('menuitem', { name: '复制上一条常用内容', exact: true }).click(); return }
  if (operation === 'unbind') { await s.page.getByRole('button', { name: '解除影像绑定', exact: true }).click(); return }
  await s.page.getByRole('button', { name: /^识别 1 张待识别影像$/ }).click()
}
async function record(id, s, error) {
  for (const gate of Object.values(s.state.gates)) gate.release.resolve()
  const passed = !error && s.state.errors.length === 0
  if (passed) for (const suffix of ['-failure.png', '-failure-ui.txt', '-failure-fields.json']) fs.rmSync(path.join(out, `${id}${suffix}`), { force: true })
  await s.page.screenshot({ path: path.join(out, `${id}${passed ? '' : '-failure'}.png`), fullPage: false }).catch(() => {})
  if (!passed) {
    fs.writeFileSync(path.join(out, `${id}-failure-ui.txt`), await s.page.locator('body').innerText().catch(() => 'Page unavailable'))
    fs.writeFileSync(path.join(out, `${id}-failure-fields.json`), JSON.stringify(await s.page.evaluate(() => ({ route: history.state, fields: Array.from(document.querySelectorAll('input, textarea')).map(input => ({ label: input.getAttribute('aria-label'), value: input.value, disabled: input.disabled })) })).catch(() => ({})), null, 2))
  }
  results.cases.push({ id, passed, error: error?.stack || (s.state.errors.length ? `Browser errors: ${s.state.errors.join('; ')}` : undefined), browserErrors: s.state.errors, writes: s.state.writes, readCount: s.state.reads.length, externalAborts: s.state.externalAborts, unknownApi: s.state.unknownApi })
  console.log(`${passed ? 'PASS' : 'FAIL'} ${id}${error ? `: ${error.message}` : ''}`)
  await s.context.close()
}
async function run(id, options, action) { if (process.env.ZHIMOU_UI_CASES && !process.env.ZHIMOU_UI_CASES.split(',').includes(id)) return; const s = await session(options.role || 'technician', options); let failure; try { await action(s); assert.deepEqual(s.state.errors, []); assert.deepEqual(s.state.unknownApi, [], 'every API request must have an explicit synthetic fixture') } catch (error) { failure = error } await record(id, s, failure) }

try {
  for (const readonly of [{ id: 'approved-does-not-adopt-local-draft', role: 'technician', status: 'submitted' }, { id: 'documenter-does-not-adopt-local-draft', role: 'documenter', status: 'draft' }]) {
    await run(readonly.id, { role: readonly.role, localDraft: draft, log: { status: readonly.status } }, async s => {
      await gotoDaily(s); await s.page.getByText('服务器完成情况', { exact: true }).waitFor()
      assert.equal(await s.page.getByText('本地未保存的施工内容', { exact: true }).count(), 0)
      assert.equal(await s.page.getByRole('button', { name: '恢复', exact: true }).count(), 0)
      assert.equal(await s.page.getByRole('button', { name: /^保存草稿$|^提交复核$|^上传照片$/ }).count(), 0)
      assert.equal(s.state.writes.length, 0)
    })
  }
  await run('recoverable-explicit-restore', { localDraft: draft }, async s => {
    await gotoDaily(s); await s.page.getByRole('button', { name: '恢复', exact: true }).waitFor()
    assert.equal(await completion(s).inputValue(), serverTemplate.completion, 'recoverable draft must not be silently applied')
    assert.equal(await completion(s).isDisabled(), true)
    await s.page.getByRole('button', { name: '恢复', exact: true }).click()
    assert.equal(await completion(s).inputValue(), draft.values.completion)
    await s.page.getByText(/有未保存的修改/).waitFor(); assert.equal(s.state.writes.length, 0)
  })
  await run('recoverable-discard-server-values', { localDraft: draft }, async s => {
    await gotoDaily(s); await s.page.getByRole('button', { name: '丢弃草稿', exact: true }).click()
    assert.equal(await completion(s).inputValue(), serverTemplate.completion)
    assert.equal(await completion(s).isDisabled(), false)
    assert.equal(await s.page.evaluate(() => localStorage.getItem('zhimou.dailyLogDraft.syn-log')), null)
    await s.page.getByText(/内容已保存/).waitFor(); assert.equal(s.state.writes.length, 0)
  })
  await run('dirty-sidebar-cancel-preserves-editor', {}, async s => {
    await gotoDaily(s); await completion(s).fill('离开前尚未保存的施工事实')
    await s.page.getByText(/有未保存的修改/).waitFor()
    await s.page.getByRole('button', { name: '影像证据', exact: true }).click()
    const dialog = s.page.getByRole('dialog').filter({ hasText: '内容尚未保存' }); await dialog.waitFor()
    await dialog.getByRole('button', { name: '继续编辑', exact: true }).click()
    assert.equal(new URL(s.page.url()).pathname, '/daily-logs/syn-log')
    assert.equal(await completion(s).inputValue(), '离开前尚未保存的施工事实'); assert.equal(s.state.writes.length, 0)
  })
  await run('patch-failure-locks-and-prevents-submit', { failPatch: true, gates: { patch: operationGate() } }, async s => {
    await gotoDaily(s); await completion(s).fill('保存失败时必须保留的人工内容')
    await s.page.getByRole('button', { name: '提交复核', exact: true }).click()
    const gate = s.state.gates.patch; await bounded(gate.arrived.promise, 'PATCH request'); await assertLocked(s)
    await s.page.screenshot({ path: path.join(out, 'patch-busy-lock.png') })
    gate.release.resolve(); await bounded(gate.done.promise, 'failed PATCH response')
    await s.page.getByText('保存失败（合成故障）', { exact: true }).waitFor()
    await waitUnlocked(s); assert.equal(await completion(s).inputValue(), '保存失败时必须保留的人工内容')
    assert.equal(s.state.writes.filter(write => write.path.endsWith('/submit')).length, 0)
    assert.equal(new URL(s.page.url()).pathname, '/daily-logs/syn-log')
    await s.page.screenshot({ path: path.join(out, 'patch-failure-retains-content.png') })
    s.state.failPatch = false; delete s.state.gates.patch
    await s.page.getByRole('button', { name: '提交复核', exact: true }).click(); await s.page.waitForURL('**/dashboard')
    assert.deepEqual(s.state.writes.filter(write => write.path.includes('/daily-logs/')).map(write => write.method === 'PATCH' ? 'PATCH' : write.path.split('/').at(-1)), ['PATCH', 'PATCH', 'submit'])
    assert.equal(s.state.server.completion, '保存失败时必须保留的人工内容')
  })
  for (const operation of ['upload', 'bind', 'copy', 'unbind', 'recognize']) {
    await run(`${operation}-locks-all-actions-after-presave`, { images: ['unbind', 'recognize'].includes(operation), gates: { [operation]: operationGate() } }, async s => {
      await gotoDaily(s); await completion(s).fill(`${operation}之前的人工施工事实`)
      await triggerMutation(s, operation)
      const gate = s.state.gates[operation]; await bounded(gate.arrived.promise, `${operation} request`)
      assert.equal(s.state.writes[0]?.method, 'PATCH', 'dirty content must save before mutation')
      assert.equal(s.state.writes[0]?.payload.completion, `${operation}之前的人工施工事实`)
      await assertLocked(s)
      await s.page.screenshot({ path: path.join(out, `${operation}-busy-lock.png`) })
      if (operation !== 'bind') {
        await s.page.getByRole('button', { name: '影像证据', exact: true }).click()
        const dialog = s.page.getByRole('dialog').filter({ hasText: '操作正在处理中' }); await dialog.waitFor()
        assert.equal(await dialog.getByRole('button', { name: '不保存离开', exact: true }).isDisabled(), true)
        await dialog.getByRole('button', { name: '继续编辑', exact: true }).click()
      } else {
        const confirm = s.page.getByRole('dialog').filter({ hasText: '从影像库选择' }).getByRole('button', { name: '绑定 1 张', exact: true })
        assert.equal(await confirm.isDisabled(), true)
      }
      gate.release.resolve(); await bounded(gate.done.promise, `${operation} response`); await waitUnlocked(s)
      assert.equal(await completion(s).inputValue(), `${operation}之前的人工施工事实`)
      assert.equal(s.state.writes.filter(write => write.method === 'PATCH').length, 1, 'no concurrent extra save should occur')
    })
    await run(`${operation}-presave-failure-aborts-mutation`, { images: ['unbind', 'recognize'].includes(operation), failPatch: true, gates: { patch: operationGate() } }, async s => {
      await gotoDaily(s); await completion(s).fill(`${operation}预保存失败后保留的事实`)
      await triggerMutation(s, operation)
      const gate = s.state.gates.patch; await bounded(gate.arrived.promise, 'pre-save PATCH request'); gate.release.resolve(); await bounded(gate.done.promise, 'pre-save failed response')
      await s.page.getByText('保存失败（合成故障）', { exact: true }).waitFor()
      assert.equal(await completion(s).inputValue(), `${operation}预保存失败后保留的事实`)
      assert.deepEqual(s.state.writes.map(write => `${write.method} ${write.path}`), ['PATCH /daily-logs/syn-log'])
    })
  }
  await run('suggested-quantity-is-dirty-and-saved-before-submit', { suggested: true, log: { quantity_done: null, quantity_unit: null } }, async s => {
    await s.page.goto(`${base}/daily-logs/new?date=2026-06-02`)
    await s.page.getByRole('button', { name: /合成候选.*测试分项/ }).click()
    await s.page.getByRole('button', { name: '创建并填写', exact: true }).click(); await s.page.waitForURL('**/daily-logs/syn-log')
    await s.page.getByText(/有未保存的修改/).waitFor(); assert.equal(await s.page.getByLabel('完成工程量', { exact: true }).inputValue(), '9')
    await s.page.getByRole('button', { name: '提交复核', exact: true }).click(); await s.page.waitForURL('**/dashboard')
    const relevant = s.state.writes.filter(write => write.path.startsWith('/daily-logs'))
    assert.deepEqual(relevant.map(write => write.method === 'PATCH' ? 'PATCH' : write.path.endsWith('/submit') ? 'submit' : 'create'), ['create', 'PATCH', 'submit'])
    assert.equal(relevant[1].payload.quantity_done, 9); assert.equal(relevant[1].payload.quantity_unit, 'm³')
  })
  await run('image-uploader-pending-leave-prompt-cancel', {}, async s => {
    await s.page.goto(`${base}/images?view=upload`); await s.page.locator('[data-testid="candidate-chip"]').first().click()
    await s.page.locator('#file-input').setInputFiles({ name: 'pending-synthetic.png', mimeType: 'image/png', buffer: png })
    await s.page.getByRole('button', { name: '返回证据查询', exact: false }).click()
    const dialog = s.page.getByRole('dialog').filter({ hasText: '本批还有未上传或结果未确认的文件' }); await dialog.waitFor()
    await dialog.getByRole('button', { name: '继续编辑', exact: true }).click()
    assert.equal(await s.page.locator('#file-input').evaluate(input => input.files.length), 1)
    await s.page.getByRole('button', { name: '上传 1 个文件', exact: true }).waitFor(); assert.equal(s.state.writes.length, 0)
  })
  await run('image-uploader-upload-blocks-leave-and-completes-handoff', { gates: { upload: operationGate() } }, async s => {
    await s.page.goto(`${base}/images?view=upload`); await s.page.locator('[data-testid="candidate-chip"]').first().click()
    await s.page.locator('#file-input').setInputFiles({ name: 'uploading-synthetic.png', mimeType: 'image/png', buffer: png })
    await s.page.getByRole('button', { name: '上传 1 个文件', exact: true }).click()
    const gate = s.state.gates.upload; await bounded(gate.arrived.promise, 'image-center upload request')
    await s.page.getByRole('button', { name: '返回证据查询', exact: false }).click()
    const dialog = s.page.getByRole('dialog').filter({ hasText: '本批上传仍在处理中' }); await dialog.waitFor()
    assert.equal(await dialog.getByRole('button', { name: '不保存离开', exact: true }).isDisabled(), true)
    await dialog.getByRole('button', { name: '继续编辑', exact: true }).click(); gate.release.resolve(); await bounded(gate.done.promise, 'image-center upload response')
    const handoff = s.page.getByRole('button', { name: '填写本批日报', exact: true }); await handoff.waitFor()
    assert.equal(await s.page.getByLabel('本次日报日期').inputValue(), '2026-06-02')
    await handoff.click(); await s.page.waitForURL('**/daily-logs/new?*')
    assert.equal(new URL(s.page.url()).searchParams.get('images'), image.id)
    assert.equal(new URL(s.page.url()).searchParams.get('date'), '2026-06-02')
    assert.equal(await s.page.getByRole('dialog').count(), 0)
    assert.equal(s.state.writes.filter(write => write.path === '/daily-logs').length, 0)
  })
  await run('mobile-documenter-hides-capture-sync-and-claim', { role: 'documenter', mobile: true }, async s => {
    await s.page.goto(`${base}/dashboard`)
    await s.page.evaluate(async ({ project, wp }) => {
      const database = await new Promise((resolve, reject) => { const open = indexedDB.open('zhimou-mobile-capture', 2); open.onupgradeneeded = () => { if (!open.result.objectStoreNames.contains('upload-queue')) open.result.createObjectStore('upload-queue', { keyPath: 'id' }) }; open.onsuccess = () => resolve(open.result); open.onerror = () => reject(open.error) })
      await new Promise((resolve, reject) => { const tx = database.transaction('upload-queue', 'readwrite'); tx.objectStore('upload-queue').put({ id: 'synthetic-legacy-queue', createdAt: '2026-06-02T09:00:00Z', ownerId: '', ownerName: '', projectId: project.id, projectName: project.name, workpointId: wp.id, workpointPath: wp.name, clientRecordId: 'synthetic-legacy-queue', captureTime: '2026-06-02T08:00:00Z', reportDate: '2026-06-02', remark: '', location: null, files: [{ blob: new Blob(['synthetic image'], { type: 'image/png' }), name: 'legacy-synthetic.png', type: 'image/png', size: 15, lastModified: 1 }], status: 'pending' }); tx.oncomplete = resolve; tx.onerror = () => reject(tx.error) }); database.close()
    }, { project, wp })
    await s.page.goto(`${base}/mobile/`); await s.page.getByRole('button', { name: /^待上传/ }).click()
    await s.page.getByText('待确认归属', { exact: true }).waitFor()
    assert.equal(await s.page.getByRole('button', { name: /^采集|打开相机|从相册选择|全部续传|归属到当前账号|移除本机数据/ }).count(), 0)
    assert.equal(s.state.writes.length, 0)
  })
  await run('mobile-handoff-opens-new-tab-and-keeps-new-photos', { mobile: true }, async s => {
    await s.page.goto(`${base}/mobile/`); await s.page.locator('.candidate-chip').first().click()
    await s.page.locator('input[type="datetime-local"]').fill('2026-06-02T08:00')
    await s.page.locator('input[type="file"][multiple]').setInputFiles({ name: 'first-synthetic.png', mimeType: 'image/png', buffer: png })
    await s.page.getByRole('button', { name: '提交到影像库', exact: true }).click()
    const link = s.page.getByRole('link', { name: '填写本批日报（网页）', exact: true }); await link.waitFor()
    await s.page.locator('input[type="file"][multiple]').setInputFiles({ name: 'next-unsubmitted-synthetic.png', mimeType: 'image/png', buffer: png })
    await s.page.locator('.preview-grid img').first().waitFor()
    const retainedPreview = await s.page.locator('.preview-grid img').first().getAttribute('src')
    assert.match(retainedPreview, /^blob:/)
    assert.equal(await link.getAttribute('target'), '_blank'); assert.match(await link.getAttribute('rel'), /noopener/)
    const pageUrl = s.page.url(), popup = s.page.waitForEvent('popup'); await link.click(); const newPage = await popup; await newPage.waitForLoadState('domcontentloaded')
    assert.equal(s.page.url(), pageUrl); assert.equal(await s.page.locator('.preview-grid img').count(), 1)
    assert.equal(await s.page.locator('.preview-grid img').first().getAttribute('src'), retainedPreview, 'the pending photo must remain in the same live capture draft')
    assert.equal(await s.page.getByRole('button', { name: '提交到影像库', exact: true }).isEnabled(), true)
    assert.equal(new URL(newPage.url()).searchParams.get('images'), 'syn-mobile-image-1')
    assert.equal(s.state.writes.filter(write => write.path === '/daily-logs').length, 0)
    await newPage.close()
  })
} finally {
  results.finished_at = new Date().toISOString(); results.passed = results.cases.filter(item => item.passed).length; results.failed = results.cases.length - results.passed
  fs.writeFileSync(path.join(out, 'result.json'), JSON.stringify(results, null, 2)); console.log(JSON.stringify({ cases: results.cases.length, passed: results.passed, failed: results.failed, evidence: out }))
  if (results.failed) process.exitCode = 1
  await browser.close()
}
