/** Real React with explicit synthetic API transport; never reads/writes business API. */
import assert from 'node:assert/strict'
import { mkdir, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { chromium } from 'playwright'

const base = process.env.REPORT_UI_BASE || 'http://127.0.0.1:3111', origin = new URL(base).origin
assert.ok(['127.0.0.1', 'localhost'].includes(new URL(base).hostname))
const out = resolve('../../output/playwright/report-workflow', new Date().toISOString().replace(/[:.]/g, '-'))
await mkdir(out, { recursive: true })
const browser = await chromium.launch(), cases = []
const project = { id: 'syn-report-project', name: '合成报告岗位走查', code: 'SYN', status: 'active', is_active: true }
const wp = { id: 'syn-report-wp', project_id: project.id, name: '合成填筑分项', code: 'WP', node_type: 'subdivision', status: 'active', parent_id: null, children: [] }
const cutoff = '2026-10-01T10:12:13.123456Z', date = '2026-10-01'
const task = { id: 'a1000000-0000-4000-8000-000000000001', work_task_id: 'a1000000-0000-4000-8000-000000000001', project_id: project.id, workpoint_id: wp.id, process_code: 'FILL', process_name: '合成填筑任务', metric_code: 'quantity', unit: 'm³', target_quantity: null, status: 'open', source_kind: 'synthetic', plans: [], actuals: [], evidence: { daily_log_count: 1, image_count: 1, has_evidence: true }, todos: [], data_gaps: ['没有已发布实绩'], report_hint: '合成走查' }
const taskOrigin = `/project-control/ledger?${new URLSearchParams({ view: 'tasks', project_id: project.id, focus_task_id: task.id, source_offset: '50', as_of: date, fact_cutoff: cutoff, include_closed: 'true' })}&work_task_id=${task.id}&work_task_id=syn-second-task`
const report = { id: 'syn-report-v1', project_id: project.id, workpoint_id: null, week_start: '2026-09-28', week_end: '2026-10-04', month: '2026-10', revision_number: 1, status: 'submitted', version: 1, progress: '原报告冻结正文', expected_days: 7, reported_days: 7, missing_dates: [], evidence: { total_images: 0, items: [], workpoint_count: 0 }, ai_narrative: null }
const log = { id: 'a1000000-0000-4000-8000-000000000002', project_id: project.id, workpoint_id: wp.id, workpoint_name: wp.name, work_task_id: task.id, date, status: 'submitted', version: 4, revision_number: 2, updated_at: '2026-10-01T13:00:00Z', construction_part: wp.name, process: '合成填筑', completion: '当前日报正文', issues: '无', quantity_done: 6, quantity_unit: 'm³', images: [], image_count: 0, field_values: {} }
const photo = { id: 'syn-source-image', project_id: project.id, workpoint_id: wp.id, workpoint_name: wp.name, original_filename: '合成报告来源.png', file_type: 'png', capture_time: '2026-10-01T08:00:00Z', recognition_status: 'pending', source_kind: 'synthetic', counts_as_real: false, uploaded_by: 'syn-reader', capture_method: 'phone', recognition_results: [] }
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jS1EAAAAASUVORK5CYII=', 'base64')
function savedNarrative(id, options) {
  const kind = options.narrative === 'task' ? 'work_task' : 'daily_log'
  const sourceId = kind === 'work_task' ? task.id : options.narrative === 'invalid' ? 'https://example.invalid/unsafe' : log.id
  return { summary: '报告保存的建议依据', risks: [], next_plan: '', daily_log_count: 1,
    claims: [{ id: 'saved-claim', section: 'summary', kind: 'fact', text: '报告保存的建议依据', references: [{ fact_id: `${kind}:${sourceId}#completion`, source_kind: kind, source_id: sourceId, field: 'completion', value: '本报告冻结的现场记录', source_sha256: 'a'.repeat(64) }] }],
    grounding: { schema_version: 2, claim_rendering: 'frozen_facts_v2', quantitative_validation: 'passed', report_id: id, can_apply: true, status: 'current', reference_validation: 'passed', source_verdict: 'intact', context_sha256: 'c'.repeat(64) } }
}
const sourceItems = () => [
  { source_kind: 'daily_log', source_id: log.id, source_version: 3, link: `/daily-logs/${log.id}`, note: '原批准日报' },
  { source_kind: 'image', source_id: photo.id, source_version: null, link: `/images?focus=${photo.id}`, note: photo.original_filename },
  { source_kind: 'work_task', source_id: task.id, source_version: null, link: '/project-control?plan=unknown', note: JSON.stringify({ snapshot: { process_name: task.process_name, target_quantity: null }, snapshot_sha256: 'b'.repeat(64) }) },
  { source_kind: 'actual_entry', source_id: 'syn-source-entry', source_version: 1, link: '/project-control?ledger=unknown', note: JSON.stringify({ snapshot: { source_log_id: log.id, source_revision: 1, work_task_id: task.id, quantity: 6, unit: 'm³' }, snapshot_sha256: 'c'.repeat(64) }) },
].map(item => ({ ...item, content_sha256: 'a'.repeat(64), captured_at: '2026-10-01T10:12:13.123456Z' }))

async function session(options = {}) {
  const context = await browser.newContext({ serviceWorkers: 'block', viewport: options.mobile ? { width: 390, height: 844 } : { width: 1440, height: 1050 }, timezoneId: 'Africa/Lagos' })
  const user = { id: 'syn-reader', role: options.role || 'documenter', username: 'synthetic-reader', full_name: '合成岗位人员', project_id: project.id, project_ids: [project.id] }
  await context.addInitScript(({ user, origin }) => {
    if (location.origin !== origin) return
    localStorage.setItem('token', 'synthetic-report-token'); localStorage.setItem('user', JSON.stringify(user)); localStorage.setItem('currentProjectId', user.project_id)
  }, { user, origin })
  const state = { writes: [], reads: [], unknown: [], external: [], errors: [] }
  await context.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url()), p = url.pathname.replace('/api/v1', ''), method = request.method()
    if (url.origin !== origin) { state.external.push(url.origin); return route.abort() }
    if (!url.pathname.startsWith('/api/')) return route.continue()
    if (method !== 'GET') { state.writes.push({ p, method }); return route.abort() }
    state.reads.push({ p, params: [...url.searchParams] })
    const json = data => route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, data, message: 'synthetic' }) })
    const fail = message => route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ code: 503, message }) })
    if (p === '/projects') return json([project])
    if (p === '/workpoints' || p === '/workpoints/tree') return json([wp])
    if (p === '/warnings/inbox/messages') return json({ items: [], total: 0, unread: 0, page: 1, page_size: 20 })
    if (p === '/reports/weekly' || p === '/reports/monthly') return json([{ ...report, status: options.draft ? 'draft' : 'submitted' }, { ...report, id: 'syn-report-v2', revision_number: 2, progress: '另一个版本，不能替换原版本' }].map(item => ({ ...item, ai_narrative: options.narrative ? savedNarrative(item.id, options) : null })))
    const reportApi = p.match(/^\/reports\/(weekly|monthly)\/(syn-report-v[12])\/(.*)$/)
    if (reportApi) {
      const [, kind, id, operation] = reportApi
      const items = options.empty ? [] : [...sourceItems(), ...(options.extraSources || [])]
      if (operation === 'correction-impact') return json({ report_id: id, report_kind: kind, affected: false, corrections: [], note: 'synthetic' })
      if (operation === 'sources') {
        if (options.failSources) return fail('合成来源读取失败')
        if (options.holdSources && id === report.id) { await options.holdSources.promise; items[0].note = '迟到的旧报告来源不应覆盖新版本' }
        return json({ report_id: options.wrongSources ? 'syn-other-report' : id, report_kind: kind, frozen: true, source_state: 'captured', items, note: '合成来源' })
      }
      if (operation === 'integrity') {
        if (options.failIntegrity) return fail('合成完整性核验失败')
        if (options.nullIntegrity) return json(null)
        const changed = options.changed || (options.currentLogVersion || 3) !== 3
        return json({ report_id: options.wrongIntegrity ? 'syn-other-report' : id, report_kind: kind, verdict: changed ? 'changed' : 'intact', total_sources: options.countMismatch ? items.length + 1 : items.length, intact: changed ? items.length - 1 : items.length, changed: changed ? [{ source_id: log.id, reason: '保存版本已变化', expected_sha256: 'a'.repeat(64), current_sha256: 'f'.repeat(64) }] : [], unverifiable: [], limits: ['合成核验不证明工程事实真实'] })
      }
    }
    if (p === '/ledger/tasks') return json({ items: [task] })
    if (p === '/ledger/task-center') return json({ project_id: project.id, as_of: url.searchParams.get('as_of'), fact_cutoff: url.searchParams.get('fact_cutoff'), items: [task], summary: { task_count: 1, without_actual: 1, without_evidence: 0, with_todos: 0 }, notes: [] })
    if (p === `/ledger/tasks/${task.id}/entries`) return json({ project_id: project.id, work_task_id: task.id, as_of: url.searchParams.get('as_of'), fact_cutoff: url.searchParams.get('fact_cutoff'), items: [], offset: Number(url.searchParams.get('offset') || 0), has_more: false })
    if (p === `/daily-logs/${log.id}`) return json({ ...log, version: options.currentLogVersion || 3 })
    if (p === `/daily-logs/${log.id}/evidence-reviews`) return json([])
    if (p === `/daily-logs/${log.id}/readiness`) return json({ ready: true, missing: [], image_count: 0, ledger_ready: true, ledger_missing: [] })
    if (p === `/projects/${project.id}/dictionaries`) return json({ crew: [], process: [], unit: ['m³'] })
    if (p === '/vocabulary/units') return json({ units: ['m³'] })
    if (p === '/images') return json({ items: [photo], total: 1, page: 1, page_size: 20 })
    if (p === '/images/uploaders') return json([])
    if (p === `/images/${photo.id}`) return json(photo)
    if (p === `/images/${photo.id}/related-logs`) return json([{ id: log.id, date, status: log.status }])
    if (p === `/ai-observations/by-image/${photo.id}`) return json([])
    if (p === `/images/${photo.id}/thumbnail` || p === `/images/${photo.id}/file`) return route.fulfill({ contentType: 'image/png', body: png })
    state.unknown.push({ p, method }); return route.abort()
  })
  const page = await context.newPage(); page.setDefaultTimeout(12000); page.on('pageerror', error => state.errors.push(error.message))
  const query = new URLSearchParams({ period: options.kind || 'weekly', date, focus: report.id, from: taskOrigin, as_of: date, fact_cutoff: cutoff, audit: 'preserve' })
  await page.goto(`${base}/project-control/reports?${query}`)
  await page.getByRole('textbox', { name: '进展摘要', exact: true }).waitFor()
  return { page, context, state }
}
const panel = s => s.page.getByTestId('report-sources-panel')
async function openSources(s) { await s.page.getByRole('tab', { name: '来源与影像', exact: true }).click(); await panel(s).waitFor() }
const sourceRow = (s, kind, id) => panel(s).getByTestId(`report-source-${kind}-${id}`)
async function returnReport(s, expectedId = report.id) {
  await s.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click()
  await s.page.getByRole('textbox', { name: '进展摘要', exact: true }).waitFor()
  const query = new URL(s.page.url()).searchParams
  assert.equal(query.get('focus'), expectedId); assert.equal(query.get('fact_cutoff'), cutoff); assert.equal(query.get('as_of'), date); assert.equal(query.get('audit'), 'preserve'); assert.equal(query.get('from'), taskOrigin)
  assert.equal(await s.page.getByRole('textbox', { name: '进展摘要', exact: true }).inputValue(), expectedId === report.id ? report.progress : '另一个版本，不能替换原版本')
}
async function run(name, options, action) {
  if (process.env.REPORT_UI_CASE && !name.includes(process.env.REPORT_UI_CASE)) return
  const s = await session(options); let error
  try { await action(s); assert.deepEqual(s.state.writes, []); assert.deepEqual(s.state.unknown, []); assert.deepEqual(s.state.external, []); assert.deepEqual(s.state.errors, []) } catch (e) { error = e }
  await s.page.screenshot({ path: resolve(out, `${name}${error ? '-failed' : ''}.png`), animations: 'disabled' }).catch(() => {})
  if (error) await writeFile(resolve(out, `${name}-failed.txt`), await s.page.locator('body').innerText())
  cases.push({ name, passed: !error, error: error?.stack, ...s.state }); console.log(`${error ? 'FAIL' : 'PASS'} ${name}${error ? ': ' + error.message : ''}`)
  options.holdSources?.release()
  await s.context.close()
}
try {
  async function openClaim(s) {
    await s.page.getByRole('button', { name: 'AI 综述与计划建议', exact: true }).click()
    await s.page.getByRole('button', { name: '依据：完成情况', exact: true }).click()
    const dialog = s.page.getByRole('dialog', { name: '核对这条建议的依据', exact: true })
    await dialog.getByText('本报告冻结的现场记录', { exact: true }).waitFor()
    await dialog.getByText(/当前内容不能替代原依据/).waitFor()
    return dialog
  }
  for (const kind of ['weekly', 'monthly']) for (const mobile of [false, true]) await run(`P05-saved-narrative-diary-report-${kind}-${mobile ? 390 : 1440}`, { kind, mobile, narrative: 'diary' }, async s => {
    const dialog = await openClaim(s)
    await dialog.getByRole('button', { name: '核对当前日报', exact: true }).click()
    await s.page.getByText(log.completion, { exact: true }).waitFor()
    assert.equal(new URL(s.page.url()).pathname, `/daily-logs/${log.id}`)
    await returnReport(s)
    assert.equal(new URL(s.page.url()).searchParams.get('period'), kind)
    assert.ok(await s.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
  })
  await run('P05-saved-narrative-original-selected-report-task-return', { narrative: 'task', mobile: true }, async s => {
    await s.page.getByRole('combobox', { name: /^报告版本/ }).click(); await s.page.getByRole('option', { name: 'v2 · 已提交', exact: true }).click()
    const dialog = await openClaim(s)
    await dialog.getByRole('button', { name: '核对当前施工任务', exact: true }).click()
    await s.page.getByRole('dialog', { name: '施工任务核对', exact: true }).waitFor()
    assert.equal(new URL(s.page.url()).searchParams.get('focus_task_id'), task.id)
    await s.page.getByRole('button', { name: '返回清单', exact: true }).click()
    await returnReport(s, 'syn-report-v2')
  })
  await run('P05-saved-narrative-protects-unsaved-body', { narrative: 'diary', role: 'manager', draft: true }, async s => {
    const body = s.page.getByRole('textbox', { name: '进展摘要', exact: true }); await body.fill('未保存的人工判断')
    const dialog = await openClaim(s)
    await dialog.getByRole('button', { name: '核对当前日报', exact: true }).click()
    let guard = s.page.getByRole('dialog', { name: '内容尚未保存', exact: true })
    await guard.getByRole('button', { name: '继续编辑', exact: true }).click()
    await dialog.waitFor(); assert.equal(await s.page.locator('#report-field-progress').inputValue(), '未保存的人工判断')
    await dialog.getByRole('button', { name: '核对当前日报', exact: true }).click()
    guard = s.page.getByRole('dialog', { name: '内容尚未保存', exact: true }); await guard.getByRole('button', { name: '不保存离开', exact: true }).click()
    await s.page.getByText(log.completion, { exact: true }).waitFor()
  })
  await run('P05-saved-narrative-invalid-source-has-no-outside-action', { narrative: 'invalid' }, async s => {
    await s.page.getByRole('button', { name: 'AI 综述与计划建议', exact: true }).click(); await s.page.getByRole('button', { name: '依据：完成情况', exact: true }).click()
    const dialog = s.page.getByRole('dialog', { name: '核对这条建议的依据', exact: true }); await dialog.getByText('本报告冻结的现场记录', { exact: true }).waitFor()
    assert.deepEqual(await dialog.getByRole('button').allTextContents(), ['查看追溯信息', '返回建议'])
  })
  for (const kind of ['weekly', 'monthly']) for (const mobile of [false, true]) await run(`P04-${kind}-source-diary-report-task-return-${mobile ? 390 : 1440}`, { kind, mobile, currentLogVersion: 4 }, async s => {
    assert.notEqual(await s.page.getByRole('textbox', { name: '进展摘要', exact: true }).getAttribute('readonly'), null)
    assert.equal(await s.page.getByRole('button', { name: '保存草稿', exact: true }).count(), 0)
    await openSources(s); await sourceRow(s, 'daily_log', log.id).waitFor()
    assert.equal(await panel(s).getByRole('table').count(), mobile ? 0 : 1)
    await sourceRow(s, 'daily_log', log.id).getByRole('button', { name: '打开日报', exact: true }).click()
    await s.page.getByTestId('evidence-source-version').getByText(/报告时保存版本 3；当前保存版本 4/).waitFor()
    const from = new URL(new URL(s.page.url()).searchParams.get('from'), origin)
    assert.equal(from.searchParams.get('focus'), report.id); assert.equal(from.searchParams.get('from'), taskOrigin); assert.equal(from.searchParams.get('fact_cutoff'), cutoff)
    await returnReport(s)
    await s.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click()
    await s.page.getByRole('dialog', { name: '施工任务核对', exact: true }).waitFor()
    const query = new URL(s.page.url()).searchParams
    assert.equal(query.get('focus_task_id'), task.id); assert.equal(query.get('fact_cutoff'), cutoff); assert.equal(query.get('source_offset'), '50'); assert.deepEqual(query.getAll('work_task_id'), [task.id, 'syn-second-task'])
    assert.ok(await s.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
  })
  for (const mobile of [false, true]) await run(`P04-original-image-report-return-${mobile ? 390 : 1440}`, { mobile }, async s => {
    await openSources(s); await sourceRow(s, 'image', photo.id).getByRole('button', { name: '打开影像', exact: true }).click()
    await s.page.getByRole('button', { name: '关闭影像详情', exact: true }).waitFor()
    assert.equal(new URL(s.page.url()).searchParams.get('focus'), photo.id)
    await s.page.getByRole('button', { name: '关闭影像详情', exact: true }).click(); await returnReport(s)
    await openSources(s); await panel(s).scrollIntoViewIfNeeded(); assert.ok(await s.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
  })
  await run('P04-actual-entry-original-revision-and-focused-task', {}, async s => {
    await openSources(s); await sourceRow(s, 'actual_entry', 'syn-source-entry').getByRole('button', { name: '打开实绩来源日报', exact: true }).click()
    await s.page.getByText(/发布修订 1；当前修订 2/).waitFor(); assert.equal(new URL(s.page.url()).searchParams.get('source_entry_id'), 'syn-source-entry')
    await returnReport(s); await openSources(s)
    await sourceRow(s, 'work_task', task.id).getByRole('button', { name: '核对当前施工任务', exact: true }).click()
    await s.page.getByRole('dialog', { name: '施工任务核对', exact: true }).waitFor(); assert.equal(new URL(s.page.url()).searchParams.get('focus_task_id'), task.id)
  })
  for (const failure of ['failSources', 'failIntegrity', 'wrongSources', 'wrongIntegrity', 'nullIntegrity', 'countMismatch']) {
    const options = { [failure]: true, mobile: true }
    await run(`P04-${failure}-stays-unverified-and-retries`, options, async s => {
      await openSources(s); await panel(s).getByText('无法核验（不等于通过）', { exact: true }).waitFor()
      const failureText = ({ failSources: '来源清单读取失败', failIntegrity: '完整性核验失败', wrongSources: '来源清单与所选报告不一致', wrongIntegrity: '完整性结果与所选报告不一致', nullIntegrity: '完整性结果与所选报告不一致', countMismatch: '来源清单与核验数量不一致' })[failure]
      await panel(s).getByText(new RegExp(failureText)).waitFor()
      if (failure === 'failSources' || failure === 'wrongSources') {
        assert.equal(await sourceRow(s, 'daily_log', log.id).count(), 0)
        await panel(s).getByText(/来源清单尚未读取，无法据此判断报告有没有来源/).waitFor()
        assert.equal(await panel(s).getByText(/这份报告未保存可回查的来源清单/).count(), 0)
      } else await sourceRow(s, 'daily_log', log.id).waitFor()
      await panel(s).getByText('数据来源与完整性', { exact: true }).scrollIntoViewIfNeeded()
      await s.page.screenshot({ path: resolve(out, `${failure}-before-retry-390.png`), animations: 'disabled' })
      options[failure] = false; await panel(s).getByRole('button', { name: '重新核验', exact: true }).click()
      await panel(s).getByText('来源全部未变（可核验）', { exact: true }).waitFor(); await sourceRow(s, 'daily_log', log.id).waitFor()
    })
  }
  await run('P04-empty-and-changed-source-boundaries', { empty: true }, async s => {
    await openSources(s); await panel(s).getByText(/这份报告未保存可回查的来源清单/).waitFor(); assert.equal(await panel(s).getByText('来源全部未变（可核验）', { exact: true }).count(), 0)
  })
  await run('P04-changed-source-is-not-green', { changed: true }, async s => {
    await openSources(s); await panel(s).getByText('来源已变化（报告数字待重新核验）', { exact: true }).waitFor(); await sourceRow(s, 'daily_log', log.id).getByText('已变化', { exact: true }).waitFor()
  })
  await run('P04-unregistered-source-link-does-not-navigate-outside-app', { extraSources: [{ source_kind: 'plan_task', source_id: 'syn-old-plan', source_version: null, content_sha256: null, captured_at: null, note: '历史计划引用', link: 'https://example.invalid/unsafe' }] }, async s => {
    await openSources(s); const row = sourceRow(s, 'plan_task', 'syn-old-plan'); await row.getByText('请查看完整冻结记录', { exact: true }).waitFor(); assert.equal(await row.getByRole('button').count(), 0)
  })
  await run('P04-report-source-protects-unsaved-manager-body', { role: 'manager', draft: true }, async s => {
    const body = s.page.getByRole('textbox', { name: '进展摘要', exact: true }); await body.fill('未保存的人工报告正文')
    await openSources(s); await sourceRow(s, 'daily_log', log.id).getByRole('button', { name: '打开日报', exact: true }).click()
    let guard = s.page.getByRole('dialog', { name: '内容尚未保存', exact: true }); await guard.waitFor(); await guard.getByRole('button', { name: '继续编辑', exact: true }).click()
    await s.page.getByRole('tab', { name: '报告正文', exact: true }).click(); assert.equal(await body.inputValue(), '未保存的人工报告正文')
    await openSources(s); await sourceRow(s, 'daily_log', log.id).getByRole('button', { name: '打开日报', exact: true }).click()
    guard = s.page.getByRole('dialog', { name: '内容尚未保存', exact: true }); await guard.getByRole('button', { name: '不保存离开', exact: true }).click()
    await s.page.getByTestId('evidence-source-version').waitFor()
  })
  const holdSources = {}; holdSources.promise = new Promise(resolve => { holdSources.release = resolve })
  await run('P04-late-old-source-cannot-replace-new-report-selection', { holdSources }, async s => {
    const arrival = s.page.waitForRequest(req => new URL(req.url()).pathname.endsWith(`/weekly/${report.id}/sources`))
    await s.page.getByRole('tab', { name: '来源与影像', exact: true }).click(); await arrival
    await s.page.getByText('正在加载来源清单与完整性…', { exact: true }).waitFor()
    await s.page.getByRole('combobox', { name: /^报告版本/ }).click(); await s.page.getByRole('option', { name: 'v2 · 已提交', exact: true }).click()
    await openSources(s)
    await sourceRow(s, 'daily_log', log.id).getByText('日报 · 原批准日报', { exact: true }).waitFor()
    const response = s.page.waitForResponse(res => new URL(res.url()).pathname.endsWith(`/weekly/${report.id}/sources`))
    holdSources.release(); await response
    await s.page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
    assert.equal(await panel(s).getByText(/迟到的旧报告来源/).count(), 0)
    await sourceRow(s, 'daily_log', log.id).getByRole('button', { name: '打开日报', exact: true }).click(); await s.page.getByTestId('evidence-source-version').waitFor()
    assert.equal(new URL(new URL(s.page.url()).searchParams.get('from'), origin).searchParams.get('focus'), 'syn-report-v2')
  })
} finally {
  await browser.close(); await writeFile(resolve(out, 'results.json'), JSON.stringify({ mode: 'real-react-all-api-synthetic', cases }, null, 2))
  console.log(JSON.stringify({ output: out, passed: cases.filter(item => item.passed).length, total: cases.length }))
}
if (cases.some(item => !item.passed)) process.exitCode = 1
