/** C03 real React app, synthetic API receiver only; never forwards business API. */
import fs from 'node:fs'
import path from 'node:path'
import assert from 'node:assert/strict'
import { chromium } from 'playwright'

const base = process.env.ZHIMOU_UI_TEST_BASE || 'http://127.0.0.1:3174'
const origin = new URL(base)
if (!['127.0.0.1', 'localhost'].includes(origin.hostname) || !['3174', '3111'].includes(origin.port)) throw new Error('Only isolated root test ports 3174/3111 permitted')
const out = path.resolve('../../output/playwright/evidence-review-tests', new Date().toISOString().replace(/[:.]/g, '-'))
fs.mkdirSync(out, { recursive: true })
const results = { mode: 'real-app-synthetic-all-api', base, external: 'aborted', started_at: new Date().toISOString(), cases: [] }
const browser = await chromium.launch()
const project = { id: 'syn-a', code: 'SYN-C03', name: '合成证据核查项目', is_active: true, status: 'active' }
const wp = { id: 'syn-wp', project_id: project.id, name: '合成基坑', code: 'SYN-WP', node_type: 'subdivision', status: 'active', parent_id: null }
const log = { id: 'syn-log', project_id: project.id, workpoint_id: wp.id, workpoint_name: wp.name, work_task_id: 'syn-task', construction_part: wp.name, date: '2026-10-01', status: 'draft', version: 2, updated_at: '2026-10-01T12:00:00Z', process: '合成开挖', completion: '人工保存的完成说明', next_day_plan: '人工原计划', issues: '无', personnel_count: 2, machinery_count: 1, quantity_done: 6, quantity_unit: 'm³', image_count: 0, images: [], field_values: {}, statistics_ready: true }
const frozen = (id, data, version = 2) => ({ source_kind: 'daily_log', source_id: id, source_version: version, content_sha256: 'a'.repeat(64), authority: 'saved_declaration', data })
const cite = (source, field) => ({ source_kind: source.source_kind, source_id: source.source_id, source_version: source.source_version, content_sha256: source.content_sha256, field_path: field, value: source.data[field] })
function review(extra = {}) {
  const current = frozen(log.id, { ...log }), previous = frozen('syn-history', { ...log, id: 'syn-history', date: '2026-09-30', status: 'submitted', version: 3 }, 3)
  return { id: 'syn-review', daily_log_id: log.id, log_version: 2, work_task_id: log.work_task_id, context_sha256: 'b'.repeat(64), current_match: true, model_status: 'unavailable', model_note: '模型未配置或不可用；本次仅有规则检查，未生成AI疑点。', created_at: '2026-10-01T12:10:00', prompt_version: 'evidence-review-v1', context_snapshot: { as_of: log.date, fact_cutoff: '2026-10-01T12:10:00', sources: [current, previous], truncated: false }, findings: [{ code: 'image_missing', origin: 'rule', severity: 'warning', title: '本条日报没有影像依据', detail: '记录内容不能替代现场照片。', citations: [cite(current, 'completion')], suggestion: { field: 'next_day_plan', text: '补拍当日部位全景并人工核对完成情况。' } }, { code: 'history_reference', origin: 'rule', severity: 'info', title: '查看同任务批准历史', detail: '合成测试引用导航。', citations: [cite(previous, 'date')], suggestion: null }], ...extra }
}
const photos = ['11111111-1111-4111-8111-111111111111', '22222222-2222-4222-8222-222222222222'].map((id, index) => ({ id, project_id: project.id, workpoint_id: wp.id, workpoint_name: wp.name, original_filename: `合成联合图${index + 1}.png`, capture_time: index ? null : '2026-10-01T08:00:00', recognition_status: 'pending', source_kind: 'synthetic' }))
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jS1EAAAAASUVORK5CYII=', 'base64')
function jointReview(extra = {}) {
  const current = frozen(log.id, { ...log, image_ids: photos.map(image => image.id), image_count: 2 })
  const inputs = photos.map(image => ({ source_kind: 'image_input', source_id: image.id, source_version: 'c'.repeat(64), content_sha256: 'd'.repeat(64), authority: 'unconfirmed_image_bytes_at_call', data: { image_id: image.id, byte_sha256: 'c'.repeat(64), recorded_sha256: null, capture_time: image.capture_time, capture_date_basis: image.capture_time ? 'recorded_capture_time' : 'daily_log_binding_unverified', source_kind: 'synthetic' } }))
  const baseReview = review()
  return { ...baseReview, review_mode: 'joint_images', model_status: 'completed', model_note: '联合原图核查完成，影像疑点仍须人工核对。', provider: 'synthetic-only', model_name: 'synthetic-joint-model', context_snapshot: { ...baseReview.context_snapshot, review_mode: 'joint_images', record_context_sha256: 'e'.repeat(64), sources: [current, ...inputs] }, findings: [{ code: 'ai_1', origin: 'ai', severity: 'warning', evidence_basis: 'mixed', title: '完成说明还缺近景依据', detail: '图件不能说明沟槽边坡是否已修整，需补充现场依据。', citations: [cite(inputs[1], 'capture_time'), cite(current, 'completion')], suggestion: { field: 'next_day_plan', text: '补拍沟槽边坡近景并核对完成描述。' } }], ...extra }
}
const gate = () => { let release; const promise = new Promise(r => { release = r }); return { promise, release } }
async function bounded(promise) { let timeout; try { await Promise.race([promise, new Promise((_, reject) => { timeout = setTimeout(() => reject(new Error('Expected synthetic request absent')), 12000) })]) } finally { clearTimeout(timeout) } }
async function session(options = {}) {
  const context = await browser.newContext({ serviceWorkers: 'block', viewport: options.phone ? { width: 390, height: 844 } : { width: 1440, height: 960 }, timezoneId: 'Africa/Lagos' })
  await context.addInitScript(({ role }) => {
    localStorage.setItem('token', 'synthetic-evidence-token'); localStorage.setItem('user', JSON.stringify({ id: 'syn-user', username: 'synthetic', full_name: '合成核查用户', role, project_id: 'syn-a' })); localStorage.setItem('currentProjectId', 'syn-a')
  }, { role: options.role || 'technician' })
  const state = { server: structuredClone(log), reviews: options.reviews || (options.history ? [review(options.history)] : []), writes: [], unexpected: [], errors: [], external: [], arrived: gate(), release: gate(), gets: 0 }
  if (options.mode === 'joint_images') { state.server.image_count = 2; state.server.images = photos }
  if (options.jointHistory) state.reviews = [jointReview(options.jointHistory)]
  await context.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url()), p = url.pathname.replace('/api/v1', ''), method = req.method()
    if (url.origin !== origin.origin) { state.external.push(url.origin); return route.abort() }
    if (!url.pathname.startsWith('/api/')) return route.continue()
    const payload = !['GET', 'HEAD', 'OPTIONS'].includes(method) ? req.postDataJSON() : null
    if (payload) state.writes.push({ path: p, method, payload })
    const json = data => route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, data, message: 'synthetic' }) })
    const fail = (message, status = 500) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify({ code: status, message }) })
    if (p === '/projects') return json([project])
    if (p === '/warnings/inbox/messages' && method === 'GET') return json({ items: [], total: 0, unread: 0, page: 1, page_size: 20 })
    if (/^\/images\/[^/]+\/(thumbnail|file)$/.test(p)) return route.fulfill({ contentType: 'image/png', body: png })
    if (p === '/workpoints' || p === '/workpoints/tree') return json([{ ...wp, children: [] }])
    if (p === '/ledger/tasks') return json({ items: [{ id: log.work_task_id, project_id: project.id, workpoint_id: wp.id, process_code: 'EXC', process_name: log.process, metric_code: 'quantity', unit: 'm³', target_quantity: 100, unit_price: null, currency: null, status: 'open', plans: [] }] })
    if (p === `/projects/${project.id}/dictionaries`) return json({ crew: ['合成班组'], process: [log.process], unit: ['m³'] })
    if (p === '/vocabulary/units') return json({ units: ['m³'] })
    if (/^\/daily-logs\/(syn-log|syn-history)\/readiness$/.test(p)) return json({ ready: true, missing: [], image_count: 0, statistics_ready: true, ledger_ready: true })
    if (/^\/daily-logs\/(syn-log|syn-history)\/versions$/.test(p)) return json([])
    if (/^\/daily-logs\/(syn-log|syn-history)\/evidence-reviews$/.test(p)) {
      if (method === 'GET') {
        state.gets++
        if (options.holdGet) { state.arrived.release(); await state.release.promise }
        if (options.failGet && !state.writes.length) return fail('合成核查历史故障')
        return json(p.includes('syn-history') ? [] : state.reviews)
      }
      if (method === 'POST') {
        assert.deepEqual(payload, { expected_version: 2, use_ai: true, review_mode: options.explicitRecordFallback && state.writes.filter(w => w.path.endsWith('/evidence-reviews')).length > 1 ? 'records' : options.mode || 'records' })
        if (options.holdPost) { state.arrived.release(); await state.release.promise }
        if (options.failPost && state.writes.filter(w => w.path.endsWith('/evidence-reviews')).length === 1) return fail('合成核查调用故障')
        const result = payload.review_mode === 'joint_images' ? jointReview(options.jointResult) : review(); state.reviews = [result]; return json(result)
      }
    }
    if (p === '/daily-logs/syn-log' && method === 'GET') return json(state.server)
    if (p === '/daily-logs/syn-history' && method === 'GET') return json({ ...log, id: 'syn-history', version: options.historyVersion || 3, date: '2026-09-30', status: 'submitted' })
    if (p === '/daily-logs/syn-log' && method === 'PATCH') { Object.assign(state.server, payload); state.server.version++; state.server.updated_at = '2026-10-01T12:11:00Z'; return json(state.server) }
    state.unexpected.push({ p, method }); return route.abort()
  })
  const page = await context.newPage(); page.setDefaultTimeout(12000); page.on('pageerror', e => state.errors.push(e.message))
  const entryParams = new URLSearchParams()
  if (options.from) entryParams.set('from', options.from)
  if (options.focusReview) entryParams.set('focus_evidence_review_id', options.focusReview)
  await page.goto(`${base}/daily-logs/syn-log${entryParams.size ? `?${entryParams}` : ''}`); await page.locator('[data-testid="daily-workbench"]').waitFor()
  if ((options.role || 'technician') !== 'documenter' && options.mode !== 'joint_images' && !options.holdGet) {
    await page.getByRole('combobox', { name: /^核查依据/ }).click()
    await page.getByRole('option', { name: '核对已保存记录', exact: true }).click()
  }
  return { page, context, state }
}
const panel = s => s.page.locator('[data-testid="evidence-review-panel"]')
const runButton = s => panel(s).getByRole('button', { name: '核查已保存证据', exact: true })
async function run(id, options, action) {
  if (process.env.ZHIMOU_UI_TEST_CASE && !id.includes(process.env.ZHIMOU_UI_TEST_CASE)) return
  const s = await session(options); let error
  try { await action(s); assert.deepEqual(s.state.errors, []); assert.deepEqual(s.state.unexpected, [], 'All API requests must have synthetic fixtures') } catch (e) { error = e }
  s.state.release.release()
  await s.page.screenshot({ path: path.join(out, `${id}${error ? '-failure' : ''}.png`), fullPage: false }).catch(() => {})
  if (error) fs.writeFileSync(path.join(out, `${id}-failure.txt`), await s.page.locator('body').innerText())
  results.cases.push({ id, passed: !error, error: error?.stack, writes: s.state.writes, unexpected: s.state.unexpected, errors: s.state.errors, externalAborts: s.state.external })
  console.log(`${error ? 'FAIL' : 'PASS'} ${id}${error ? ': ' + error.message : ''}`)
  await s.context.close()
}
try {
  for (const phone of [false, true]) await run(`joint-original-citations-and-draft-${phone ? '390' : '1440'}`, { mode: 'joint_images', phone }, async s => {
    await panel(s).getByRole('button', { name: '联合核查现场影像', exact: true }).click()
    await panel(s).getByText('完成说明还缺近景依据', { exact: true }).waitFor()
    await panel(s).getByText('本次调用输入 2 张原图 · 1 张拍摄日期待核', { exact: true }).waitFor()
    await panel(s).getByText('AI综合疑点 · 待核对', { exact: true }).waitFor()
    await panel(s).scrollIntoViewIfNeeded()
    await s.page.screenshot({ path: path.join(out, `joint-result-${phone ? '390' : '1440'}.png`) })
    await panel(s).getByRole('button', { name: '本次原图 · 拍摄时间', exact: true }).click()
    await s.page.getByRole('dialog').getByText('拍摄时间：未知/未填写', { exact: true }).waitFor()
    assert.equal(await s.page.getByRole('dialog').getByRole('button', { name: '打开原记录', exact: true }).count(), 1)
    await s.page.getByRole('dialog').getByRole('button', { name: '关闭', exact: true }).click()
    await panel(s).getByRole('button', { name: '加入次日计划草稿', exact: true }).click()
    const feedback = s.page.locator('.MuiSnackbar-root').getByRole('alert')
    await feedback.getByText('补证建议已加入待确认草稿，请核对后保存；尚未提交或批准', { exact: true }).waitFor()
    const toastColor = await feedback.evaluate(element => getComputedStyle(element).color)
    assert.notEqual(toastColor, 'rgb(255, 255, 255)', 'Feedback must be readable on the app white Paper background')
    assert.equal(await s.page.getByRole('spinbutton', { name: '完成工程量', exact: true }).inputValue(), '6')
    await s.page.getByRole('button', { name: '保存草稿', exact: true }).click()
    await s.page.getByText(/内容已保存/).waitFor()
    const save = s.state.writes.find(row => row.method === 'PATCH')
    assert.equal(save.payload.next_day_plan, '人工原计划\n【待确认的补证建议】补拍沟槽边坡近景并核对完成描述。')
    assert.equal(save.payload.quantity_done, 6); assert.equal(save.payload.quantity_unit, 'm³')
    assert.ok(await s.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
    assert.equal(s.state.writes.filter(row => row.path.endsWith('/submit')).length, 0)
  })
  await run('unsupported-joint-does-not-show-vision-completion', { mode: 'joint_images', explicitRecordFallback: true, jointResult: { model_status: 'unsupported', model_note: '当前模型不支持联合原图；请选择已保存记录核查。', context_snapshot: { ...review().context_snapshot, review_mode: 'joint_images' }, findings: review().findings } }, async s => {
    await panel(s).getByRole('button', { name: '联合核查现场影像', exact: true }).click()
    await panel(s).getByText('本次未送入原图，仅保留规则检查', { exact: true }).waitFor()
    await panel(s).getByText(/当前模型不支持联合原图/).waitFor()
    assert.equal(await panel(s).getByText('AI综合疑点 · 待核对', { exact: true }).count(), 0)
    await panel(s).getByRole('combobox', { name: /^核查依据/ }).click()
    await s.page.getByRole('option', { name: '核对已保存记录', exact: true }).click()
    await runButton(s).waitFor(); assert.equal(s.state.writes.length, 1)
    await runButton(s).click(); await panel(s).getByText('核对保存的文字、固定识别结果和来源记录，未重新读取原图', { exact: true }).waitFor()
    assert.equal(s.state.writes.length, 2); assert.equal(s.state.writes[1].payload.review_mode, 'records')
  })
  await run('joint-mode-locked-during-model-request', { mode: 'joint_images', holdPost: true }, async s => {
    await panel(s).getByRole('button', { name: '联合核查现场影像', exact: true }).click(); await bounded(s.state.arrived.promise)
    assert.equal(await panel(s).getByRole('combobox', { name: /^核查依据/ }).getAttribute('aria-disabled'), 'true')
    assert.equal(await s.page.getByRole('button', { name: '保存草稿', exact: true }).isDisabled(), true)
    s.state.release.release(); await panel(s).getByText('完成说明还缺近景依据', { exact: true }).waitFor()
  })
  await run('changed-original-blocks-old-joint-adoption', { mode: 'joint_images', jointHistory: { current_match: false } }, async s => {
    await panel(s).getByText(/上下文已变化/).waitFor()
    assert.equal(await panel(s).getByRole('button', { name: '加入次日计划草稿', exact: true }).isDisabled(), true)
    assert.equal(s.state.writes.length, 0)
  })
  await run('late-joint-cannot-enter-rotated-identity', { mode: 'joint_images', holdPost: true }, async s => {
    await panel(s).getByRole('button', { name: '联合核查现场影像', exact: true }).click(); await bounded(s.state.arrived.promise)
    await s.page.evaluate(() => localStorage.setItem('token', 'synthetic-new-identity-token')); s.state.release.release()
    await s.page.waitForTimeout(150)
    assert.equal(await panel(s).getByText('完成说明还缺近景依据', { exact: true }).count(), 0)
  })
  await run('real-button-frozen-citation-and-navigation', {}, async s => {
    await runButton(s).click(); await panel(s).getByText('本条日报没有影像依据', { exact: true }).waitFor()
    await panel(s).getByText(/模型未配置或不可用/).waitFor(); assert.equal(await panel(s).getByText('AI 语义疑点 · 待核对', { exact: true }).count(), 0)
    await panel(s).getByRole('button', { name: '施工日报 · 完成情况', exact: true }).click()
    const dialog = s.page.getByRole('dialog'); await dialog.getByText(/人工保存的完成说明/).waitFor(); await dialog.getByText(/版本 2/).waitFor(); await dialog.getByRole('button', { name: '关闭', exact: true }).click()
    await panel(s).getByRole('button', { name: '施工日报 · 施工日期', exact: true }).click(); await s.page.getByRole('dialog').getByRole('button', { name: '打开原记录', exact: true }).click()
    await s.page.waitForURL(url => url.pathname === '/daily-logs/syn-history'); await s.page.locator('[data-testid="daily-workbench"]').waitFor(); assert.equal(s.state.writes.length, 1)
  })
  await run('adoption-is-only-unconfirmed-plan-draft', {}, async s => {
    await runButton(s).click(); await panel(s).getByRole('button', { name: '加入次日计划草稿', exact: true }).click()
    await s.page.getByText(/有未保存的修改/).waitFor(); assert.equal(s.state.writes.length, 1)
    assert.equal(await s.page.getByRole('spinbutton', { name: '完成工程量', exact: true }).inputValue(), '6')
    assert.equal(await runButton(s).isDisabled(), true)
    await s.page.getByRole('button', { name: '保存草稿', exact: true }).click()
    await s.page.getByText(/内容已保存/).waitFor()
    const saved = s.state.writes.find(w => w.method === 'PATCH'); assert.ok(saved); assert.equal(saved.payload.quantity_done, 6); assert.equal(saved.payload.quantity_unit, 'm³'); assert.equal(saved.payload.next_day_plan, '人工原计划\n【待确认的补证建议】补拍当日部位全景并人工核对完成情况。')
    assert.equal(s.state.writes.filter(w => w.path.endsWith('/submit')).length, 0)
  })
  await run('dirty-input-blocks-generation', {}, async s => {
    await runButton(s).waitFor(); await s.page.getByRole('textbox', { name: '完成情况', exact: true }).fill('尚未保存的人工事实')
    assert.equal(await runButton(s).isDisabled(), true); assert.equal(s.state.writes.length, 0)
  })
  await run('generation-locks-save-submit-and-recognition', { holdPost: true }, async s => {
    await runButton(s).click(); await bounded(s.state.arrived.promise)
    for (const name of ['保存草稿', '提交复核', '上传照片', '从影像库选']) assert.equal(await s.page.getByRole('button', { name, exact: true }).isDisabled(), true, name)
    assert.equal(await s.page.getByRole('textbox', { name: '完成情况', exact: true }).isDisabled(), true)
    s.state.release.release(); await panel(s).getByText('本条日报没有影像依据', { exact: true }).waitFor()
    assert.equal(await s.page.getByRole('button', { name: '保存草稿', exact: true }).isDisabled(), false); assert.equal(s.state.writes.length, 1)
  })
  await run('failures-remain-visible-and-retry', { failGet: true, failPost: true }, async s => {
    await panel(s).getByText('合成核查历史故障', { exact: true }).waitFor(); await runButton(s).click()
    await panel(s).getByText('合成核查调用故障', { exact: true }).waitFor(); assert.equal(await s.page.getByRole('button', { name: '保存草稿', exact: true }).isDisabled(), false)
    await runButton(s).click(); await panel(s).getByText('本条日报没有影像依据', { exact: true }).waitFor()
    assert.equal(s.state.writes.length, 2)
  })
  await run('documenter-can-read-not-generate-or-adopt', { role: 'documenter', history: {} }, async s => {
    await panel(s).getByText('本条日报没有影像依据', { exact: true }).waitFor(); assert.equal(await runButton(s).count(), 0); assert.equal(await panel(s).getByRole('button', { name: '加入次日计划草稿', exact: true }).count(), 0); assert.equal(s.state.writes.length, 0)
  })
  await run('changed-context-cannot-adopt', { history: { current_match: false } }, async s => {
    await panel(s).getByText(/上下文已变化/).waitFor(); assert.equal(await panel(s).getByRole('button', { name: '加入次日计划草稿', exact: true }).isDisabled(), true); assert.equal(s.state.writes.length, 0)
  })
  for (const operation of ['Get', 'Post']) await run(`late-${operation.toLowerCase()}-cannot-enter-rotated-identity`, { [`hold${operation}`]: true, ...(operation === 'Get' ? { history: {} } : {}) }, async s => {
    if (operation === 'Post') await runButton(s).click()
    await bounded(s.state.arrived.promise); await s.page.evaluate(() => localStorage.setItem('token', 'synthetic-rotated-token')); s.state.release.release()
    await s.page.waitForTimeout(250); assert.equal(await panel(s).getByText('本条日报没有影像依据', { exact: true }).count(), 0)
  })
  await run('390px-reference-and-draft-layout', { phone: true, history: {} }, async s => {
    await panel(s).getByText('本条日报没有影像依据', { exact: true }).waitFor()
    assert.ok(await s.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'No horizontal overflow at 390px')
    await panel(s).getByRole('button', { name: '施工日报 · 完成情况', exact: true }).click(); await s.page.getByRole('dialog').waitFor()
    assert.ok(await s.page.getByRole('dialog').evaluate(el => { const r = el.getBoundingClientRect(); return r.width <= innerWidth && r.left >= 0 && r.right <= innerWidth }))
  })
  for (const phone of [false, true]) {
    const prior = review({ id: 'syn-prior-review', log_version: 1, current_match: false, created_at: '2026-10-01T10:00:00' })
    prior.findings[1].title = '原核查的历史引用'
    await run(`P03-source-roundtrip-restores-frozen-review-${phone ? '390' : '1440'}`, { phone, from: '/daily-logs?date=2026-10-01', focusReview: prior.id, reviews: [review(), prior] }, async s => {
      await panel(s).getByText('原核查的历史引用', { exact: true }).waitFor()
      await panel(s).getByText(/上下文已变化/).waitFor()
      assert.equal(await panel(s).getByRole('button', { name: '加入次日计划草稿', exact: true }).isDisabled(), true)
      const original = new URL(s.page.url()).pathname + new URL(s.page.url()).search
      await panel(s).getByRole('button', { name: '施工日报 · 施工日期', exact: true }).click()
      await s.page.getByRole('dialog', { name: '定位引用来源', exact: true }).getByRole('button', { name: '打开原记录', exact: true }).click()
      await s.page.waitForURL(url => url.pathname === '/daily-logs/syn-history')
      assert.equal(new URL(s.page.url()).searchParams.get('from'), original)
      await s.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click()
      await panel(s).getByText('原核查的历史引用', { exact: true }).waitFor()
      assert.equal(new URL(s.page.url()).searchParams.get('from'), '/daily-logs?date=2026-10-01')
      assert.equal(new URL(s.page.url()).searchParams.get('focus_evidence_review_id'), prior.id)
      assert.equal(s.state.writes.length, 0); assert.ok(await s.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
    })
  }
  await run('P03-citation-navigation-protects-unsaved-facts-and-save-before-leaving', { history: {} }, async s => {
    await panel(s).getByText('查看同任务批准历史', { exact: true }).waitFor()
    const completion = s.page.getByRole('textbox', { name: '完成情况', exact: true })
    await completion.fill('人工新核对的完成说明')
    await panel(s).getByRole('button', { name: '施工日报 · 施工日期', exact: true }).click()
    const source = s.page.getByRole('dialog', { name: '定位引用来源', exact: true })
    await source.getByRole('button', { name: '打开原记录', exact: true }).click()
    let guard = s.page.getByRole('dialog', { name: '内容尚未保存', exact: true }); await guard.waitFor()
    await guard.getByRole('button', { name: '继续编辑', exact: true }).click()
    await source.getByRole('button', { name: '关闭', exact: true }).click()
    assert.equal(new URL(s.page.url()).pathname, '/daily-logs/syn-log'); assert.equal(await completion.inputValue(), '人工新核对的完成说明'); assert.equal(s.state.writes.length, 0)
    await panel(s).getByRole('button', { name: '施工日报 · 施工日期', exact: true }).click()
    await source.getByRole('button', { name: '打开原记录', exact: true }).click()
    guard = s.page.getByRole('dialog', { name: '内容尚未保存', exact: true })
    await guard.getByRole('button', { name: '保存并离开', exact: true }).click()
    await s.page.waitForURL(url => url.pathname === '/daily-logs/syn-history')
    assert.equal(s.state.writes.length, 1); assert.equal(s.state.writes[0].method, 'PATCH'); assert.equal(s.state.writes[0].payload.completion, '人工新核对的完成说明')
    assert.equal(s.state.writes[0].payload.quantity_done, 6); assert.equal(s.state.writes[0].payload.quantity_unit, 'm³')
    await s.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click()
    await panel(s).getByText(/上下文已变化/).waitFor()
    assert.equal(await panel(s).getByRole('button', { name: '加入次日计划草稿', exact: true }).isDisabled(), true)
  })
  const failedHistory = { role: 'documenter', failGet: true, history: {} }
  await run('P03-read-only-history-retry-does-not-call-model', failedHistory, async s => {
    await panel(s).getByText('合成核查历史故障', { exact: true }).waitFor()
    await panel(s).getByText(/可按岗位权限继续人工填写或复核/).waitFor()
    const initialGets = s.state.gets
    failedHistory.failGet = false
    await panel(s).getByRole('button', { name: '重新读取核查记录', exact: true }).click()
    await panel(s).getByText('本条日报没有影像依据', { exact: true }).waitFor()
    assert.equal(s.state.gets, initialGets + 1); assert.equal(s.state.writes.length, 0)
    assert.equal(await runButton(s).count(), 0); assert.equal(await panel(s).getByRole('button', { name: '加入次日计划草稿', exact: true }).count(), 0)
  })
  await run('P03-generation-failure-keeps-manual-facts-and-read-only-retry', { failPost: true }, async s => {
    await runButton(s).click(); await panel(s).getByText('合成核查调用故障', { exact: true }).waitFor()
    await s.page.getByRole('textbox', { name: '完成情况', exact: true }).fill('核查失败后人工继续')
    await panel(s).getByRole('button', { name: '重新读取核查记录', exact: true }).click()
    assert.equal(s.state.writes.length, 1)
    assert.equal(await s.page.getByRole('textbox', { name: '完成情况', exact: true }).inputValue(), '核查失败后人工继续')
    await s.page.getByRole('button', { name: '保存草稿', exact: true }).click(); await s.page.getByText(/内容已保存/).waitFor()
    assert.equal(s.state.writes.length, 2); assert.equal(s.state.writes[1].method, 'PATCH'); assert.equal(s.state.writes[1].payload.completion, '核查失败后人工继续')
  })
  for (const invalid of ['version', 'hash', 'missing']) {
    const invalidReview = review()
    if (invalid === 'version') invalidReview.findings[1].citations[0].source_version = 99
    if (invalid === 'hash') invalidReview.findings[1].citations[0].content_sha256 = 'f'.repeat(64)
    if (invalid === 'missing') invalidReview.context_snapshot.sources.pop()
    await run(`P03-unmatched-frozen-source-${invalid}-cannot-open-a-substitute`, { reviews: [invalidReview] }, async s => {
      await panel(s).getByRole('button', { name: '施工日报 · 施工日期', exact: true }).click()
      await panel(s).getByText(/该引用缺少匹配的固定来源或版本/).waitFor()
      assert.equal(await s.page.getByRole('dialog', { name: '定位引用来源', exact: true }).count(), 0); assert.equal(s.state.writes.length, 0)
    })
  }
  await run('P03-missing-source-review-requires-explicit-selection', { history: {}, focusReview: 'syn-missing-review' }, async s => {
    await panel(s).getByText(/来源核查记录当前不可用/).waitFor()
    assert.equal(await panel(s).getByText('本条日报没有影像依据', { exact: true }).count(), 0)
    await panel(s).getByRole('button', { name: '查看当前核查记录', exact: true }).click()
    await panel(s).getByText('本条日报没有影像依据', { exact: true }).waitFor(); assert.equal(s.state.writes.length, 0)
  })
  for (const historyVersion of [3, 4]) await run(`P03-source-log-version-${historyVersion === 3 ? 'matches-with-snapshot-notice' : 'differs-with-warning'}`, { history: {}, historyVersion, phone: true }, async s => {
    await panel(s).getByRole('button', { name: '施工日报 · 施工日期', exact: true }).click()
    await s.page.getByRole('dialog', { name: '定位引用来源', exact: true }).getByRole('button', { name: '打开原记录', exact: true }).click()
    await s.page.waitForURL(url => url.pathname === '/daily-logs/syn-history')
    assert.equal(new URL(s.page.url()).searchParams.get('source_log_version'), '3')
    const notice = s.page.getByTestId('evidence-source-version')
    await notice.getByText(new RegExp(`核查时保存版本 3；当前保存版本 ${historyVersion}`)).waitFor()
    if (historyVersion === 4) await notice.getByText(/版本不同，当前正文与绑定影像不能当作核查时的原记录/).waitFor()
    else await notice.getByText(/当前正文不替代核查时保存的来源快照/).waitFor()
    assert.equal(s.state.writes.length, 0); assert.ok(await s.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
  })
  for (const revision of [7, null]) {
    const entry = { source_kind: 'actual_entry', source_id: 'syn-approved-entry', source_version: revision, content_sha256: 'c'.repeat(64), authority: 'approved_actual', data: { source_log_id: 'syn-history', source_revision: revision, quantity: 6, unit: 'm³' } }
    const entryReview = review(); entryReview.context_snapshot.sources.push(entry)
    entryReview.findings = [{ ...entryReview.findings[1], citations: [cite(entry, 'quantity')] }]
    await run(`P03-actual-entry-source-${revision == null ? 'unknown-revision-stays-unknown' : 'published-revision-retained'}`, { reviews: [entryReview] }, async s => {
      await panel(s).getByRole('button', { name: '批准实绩 · 实绩数量', exact: true }).click()
      await s.page.getByRole('dialog', { name: '定位引用来源', exact: true }).getByRole('button', { name: '打开原记录', exact: true }).click()
      await s.page.waitForURL(url => url.pathname === '/daily-logs/syn-history')
      const query = new URL(s.page.url()).searchParams
      assert.equal(query.get('source_entry_id'), entry.source_id); assert.equal(query.get('source_revision'), revision == null ? null : '7'); assert.equal(query.has('source_log_version'), false)
      await s.page.getByText(new RegExp(`发布修订 ${revision == null ? '未记录' : 7}；当前修订 未记录`)).waitFor()
      assert.equal(s.state.writes.length, 0)
    })
  }
} finally {
  results.finished_at = new Date().toISOString(); results.passed = results.cases.filter(c => c.passed).length; results.total = results.cases.length
  fs.writeFileSync(path.join(out, 'results.json'), JSON.stringify(results, null, 2)); await browser.close()
  console.log(JSON.stringify({ output: out, passed: results.passed, total: results.total }))
}
if (results.passed !== results.total) process.exitCode = 1
