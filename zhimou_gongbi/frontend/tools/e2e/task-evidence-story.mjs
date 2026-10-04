/** 真实React页面 + 全拦截合成响应；只读，不登录真实账号，不触达业务API。 */
import assert from 'node:assert/strict'
import fs from 'node:fs/promises'
import path from 'node:path'
import { chromium } from 'playwright'

const base = process.env.TASK_STORY_BASE || 'http://127.0.0.1:3111'
const origin = new URL(base).origin
assert.ok(['127.0.0.1', 'localhost'].includes(new URL(base).hostname), 'Only a local frontend is allowed')
const out = path.resolve('../../output/playwright/task-evidence-story')
await fs.mkdir(out, { recursive: true })
const project = { id: 'synthetic-story-a', name: '合成走查 · 履约证据展示', code: 'SYNTHETIC-A', is_active: true, status: 'active' }
const projectB = { ...project, id: 'synthetic-story-b', name: '合成走查 · 项目B', code: 'SYNTHETIC-B' }
const asOf = '2026-10-01', cutoff = '2026-10-01T10:12:13.123456Z'
const plan = { mapping_id: 'synthetic-map', import_id: 'synthetic-batch', p6_task_id: 'synthetic-p6', task_code: 'P6-FILL-01', task_name: '合成填筑节点', allocation_ratio: .5, version_number: 2, file_name: 'synthetic-baseline.xer' }
const task = { work_task_id: 'synthetic-fill', project_id: project.id, workpoint_id: 'synthetic-wp', process_code: 'FILL', process_name: '合成路基填筑任务', metric_code: 'quantity', unit: 'm³', status: 'open', source_kind: 'synthetic', target_quantity: 100, plans: [plan], pricing: { unit_price: null, currency: null, basis: null },
  actuals: [{ metric_code: 'quantity', unit: 'm³', net_quantity: 60, entry_count: 1, source_kind: 'synthetic' }, { metric_code: 'quantity', unit: 'm³', net_quantity: 5, entry_count: 1, source_kind: 'demo' }, { metric_code: 'area', unit: 'm²', net_quantity: 2, entry_count: 1, source_kind: 'legacy_unknown' }], actual_total: null,
  evidence: { daily_log_count: 2, image_count: 3, has_evidence: true }, todos: [{ id: 'synthetic-warning', issue_id: 'synthetic-issue', title: '合成节点待复查', status: 'pending_review', severity: 'warning', evidence_sufficient: false }], report_hint: '合成走查', data_gaps: [] }
const emptyTask = { ...task, work_task_id: 'synthetic-empty', process_code: 'GRAVEL', process_name: '合成碎石待补任务', target_quantity: null, plans: [], actuals: [], evidence: { daily_log_count: 0, image_count: 0, has_evidence: false }, todos: [], data_gaps: ['没有已发布实绩', '目标量待配置'] }
const zeroTask = { ...task, work_task_id: 'synthetic-zero', process_code: 'ZERO', process_name: '合成冲正净零任务', actuals: [{ metric_code: 'quantity', unit: 'm³', net_quantity: 0, entry_count: 2, source_kind: 'synthetic' }], todos: [], data_gaps: [] }
const wp = { id: 'synthetic-wp', project_id: project.id, name: '合成路基分项', code: 'SYN-WP', node_type: 'subdivision', children: [] }
const browser = await chromium.launch()
const results = { scope: 'Real frontend, synthetic intercepted transport only; no business data, accuracy or benefit evidence', cases: [] }

async function session({ role = 'documenter', width = 1440, wrongProject = false, fail = false, empty = false, noProject = false } = {}) {
  const context = await browser.newContext({ viewport: { width, height: width < 600 ? 844 : 1000 }, serviceWorkers: 'block', timezoneId: 'Africa/Lagos' })
  const user = { id: 'synthetic-reader', username: 'synthetic-reader', full_name: '合成只读走查', role, project_id: project.id, project_ids: [project.id, projectB.id] }
  await context.addInitScript(({ user, origin }) => {
    if (location.origin !== origin) return
    localStorage.setItem('token', 'synthetic-readonly-transport')
    localStorage.setItem('user', JSON.stringify(user))
    localStorage.setItem('currentProjectId', 'synthetic-story-a')
  }, { user, origin })
  const state = { writes: [], external: [], errors: [], reads: [] }
  await context.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url()), method = req.method()
    if (url.origin !== origin) { state.external.push(url.origin); return route.abort() }
    if (!url.pathname.startsWith('/api/')) return route.continue()
    if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
      state.writes.push({ method, path: url.pathname }); await route.abort(); throw new Error(`Read-only violation: ${method} ${url.pathname}`)
    }
    const p = url.pathname.replace('/api/v1', '')
    state.reads.push({ path: p, params: [...url.searchParams] })
    const json = data => route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, message: 'synthetic transport only', data }) })
    if (p === '/projects') return json(noProject ? [] : [project, projectB])
    if (p === '/workpoints' || p === '/workpoints/tree') return json([wp])
    if (p === '/ledger/tasks') return json({ items: [task, emptyTask, zeroTask].map(t => ({ ...t, id: t.work_task_id })) })
    if (p === '/ledger/task-center') {
      if (fail) return route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ code: 503, message: '合成取数失败' }) })
      const projectId = url.searchParams.get('project_id'), ids = url.searchParams.getAll('work_task_id')
      const items = empty || projectId !== project.id ? [] : [task, emptyTask, zeroTask].filter(t => !ids.length || ids.includes(t.work_task_id))
      return json({ project_id: wrongProject ? projectB.id : projectId, as_of: url.searchParams.get('as_of'), fact_cutoff: url.searchParams.get('fact_cutoff'), items,
        summary: { task_count: items.length, with_actual: items.filter(t => t.actuals.length).length, without_actual: items.filter(t => !t.actuals.length).length, without_evidence: items.filter(t => !t.evidence.has_evidence).length, with_todos: items.filter(t => t.todos.length).length }, notes: [] })
    }
    const entries = p.match(/^\/ledger\/tasks\/([^/]+)\/entries$/)
    if (entries) return json({ project_id: project.id, work_task_id: entries[1], as_of: url.searchParams.get('as_of'), fact_cutoff: url.searchParams.get('fact_cutoff'), offset: Number(url.searchParams.get('offset') || 0), has_more: false,
      items: entries[1] === emptyTask.work_task_id ? [] : [{ id: 'synthetic-entry', work_task_id: entries[1], metric_code: 'quantity', unit: 'm³', quantity: '60', occurrence_date: asOf, released_at: '2026-10-01T09:00:00Z', source_log_id: 'synthetic-log', source_revision: 2, source_kind: 'synthetic', evidence_image_ids: ['synthetic-missing-image'], kind: 'original', corrects_entry_id: null }] })
    if (p === '/images/synthetic-missing-image') return route.fulfill({ status: 404, contentType: 'application/json', body: JSON.stringify({ code: 404, message: '合成原件缺失' }) })
    if (p === '/reports/weekly' || p === '/reports/monthly') return json([])
    if (p === '/warnings') return json({ items: [], total: 0, counts: {} })
    if (p === '/issues/stats') return json({ active: 0, overdue: 0 })
    if (p === '/issues') return json({ items: [], total: 0 })
    if (p === '/dashboard/kpi') return json({ pending_review_count: 0 })
    return json({ items: [], total: 0 })
  })
  const page = await context.newPage()
  page.setDefaultTimeout(15000)
  page.on('pageerror', error => state.errors.push(error.message))
  return { context, page, state }
}
const taskUrl = `${base}/project-control/ledger?view=tasks&as_of=${asOf}&fact_cutoff=${encodeURIComponent(cutoff)}`
const openTask = async s => { await s.page.goto(taskUrl); await s.page.getByTestId('task-open-synthetic-fill').click(); await s.page.getByTestId('task-chain-plan').waitFor() }
async function record(id, s, screenshot = true) {
  assert.deepEqual(s.state.writes, [], 'No business writes')
  assert.deepEqual(s.state.external, [], 'No external requests')
  assert.deepEqual(s.state.errors, [], 'No page errors')
  if (screenshot) await s.page.screenshot({ path: path.join(out, `${id}.png`), animations: 'disabled' })
  results.cases.push({ id, passed: true, api_reads: s.state.reads.length })
  await s.context.close()
}
try {
  {
    const s = await session(); await s.page.goto(taskUrl)
    const row = s.page.getByTestId('task-row-synthetic-fill')
    await row.waitFor(); assert.match(await row.innerText(), /60 m³/); assert.match(await row.innerText(), /5 m³/)
    assert.match(await row.innerText(), /合成测试/); assert.match(await row.innerText(), /演示/); assert.match(await row.innerText(), /另 1 组/)
    assert.match(await s.page.getByTestId('task-row-synthetic-zero').innerText(), /0 m³/)
    assert.equal(await s.page.getByRole('button', { name: '记录本任务', exact: true }).count(), 0)
    for (const stage of ['plan', 'evidence', 'actual', 'todo']) {
      await s.page.getByTestId(`task-filter-${stage}`).click()
      assert.equal(await s.page.locator('[data-testid^="task-row-"]').count(), 1)
      assert.equal(await s.page.getByTestId(`task-filter-${stage}`).getAttribute('aria-pressed'), 'true')
    }
    await s.page.getByRole('button', { name: '清除列表筛选', exact: true }).click()
    assert.equal(await s.page.locator('[data-testid^="task-row-"]').count(), 3)
    await record('desktop-task-overview', s)
  }
  {
    const s = await session(); await openTask(s)
    const dialog = s.page.getByRole('dialog', { name: '施工任务核对', exact: true })
    assert.match(await dialog.innerText(), /待核对报告来源/)
    assert.match(await dialog.innerText(), /暂无待办不代表无风险/)
    assert.match(await dialog.innerText(), /待复查/)
    await record('desktop-business-evidence-chain', s)
  }
  {
    const s = await session(); await openTask(s); await s.page.getByTestId('task-chain-evidence').click()
    await s.page.getByText('发布时的影像标识', { exact: true }).click()
    await s.page.getByRole('button', { name: '查看引用影像 1', exact: true }).click()
    await s.page.getByText(/引用影像无法核对/).waitFor()
    assert.deepEqual([...new Set(s.state.reads.filter(r => r.path.startsWith('/images/')).map(r => r.path))], ['/images/synthetic-missing-image'], 'Only the exact frozen image may be read, including StrictMode repeat reads')
    await record('missing-original-stays-unverified', s)
  }
  {
    const s = await session(); await openTask(s); await s.page.getByTestId('task-chain-report').click()
    await s.page.waitForURL('**/project-control/reports?**')
    const target = new URL(s.page.url()), from = new URL(target.searchParams.get('from'), origin)
    assert.equal(target.searchParams.get('date'), asOf)
    assert.equal(from.searchParams.get('fact_cutoff'), cutoff)
    assert.equal(from.searchParams.get('focus_task_id'), task.work_task_id)
    await s.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click()
    await s.page.getByTestId('task-chain-plan').waitFor()
    assert.equal(new URL(s.page.url()).searchParams.get('fact_cutoff'), cutoff)
    await record('report-return-restores-task-and-cutoff', s)
  }
  {
    const s = await session({ width: 390 }); await openTask(s)
    assert.ok(await s.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'Mobile page width')
    const dialog = s.page.getByRole('dialog', { name: '施工任务核对', exact: true })
    assert.ok(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth + 1), 'Mobile dialog width')
    const chain = s.page.getByLabel('施工任务业务证据链', { exact: true })
    assert.ok((await chain.boundingBox()).height <= 340, 'Mobile navigation must leave room for task content')
    for (const stage of ['plan', 'evidence', 'actual', 'todo', 'report']) assert.ok(await s.page.getByTestId(`task-chain-${stage}`).isVisible(), 'All five stages remain available')
    await record('mobile-business-evidence-chain', s)
    const list = await session({ width: 390 }); await list.page.goto(taskUrl); await list.page.getByTestId('task-row-synthetic-fill').waitFor()
    assert.ok(await list.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'Mobile list width')
    await record('mobile-task-list', list)
  }
  {
    const s = await session(); const fixed = new URL(taskUrl)
    fixed.searchParams.set('project_id', project.id)
    fixed.searchParams.append('work_task_id', task.work_task_id); fixed.searchParams.append('work_task_id', zeroTask.work_task_id)
    await s.page.goto(fixed.href); await s.page.getByTestId('task-row-synthetic-fill').waitFor()
    assert.equal(await s.page.getByRole('dialog').count(), 0, 'Multiple fixed tasks must not pick a default')
    assert.equal(await s.page.getByLabel('施工实绩截至', { exact: true }).isDisabled(), true)
    assert.equal(await s.page.locator('[data-testid^="task-row-"]').count(), 2)
    await s.page.getByTestId('task-open-synthetic-fill').click(); await s.page.getByTestId('task-chain-report').click()
    await s.page.waitForURL('**/project-control/reports?**')
    const returned = new URL(new URL(s.page.url()).searchParams.get('from'), origin)
    assert.deepEqual(returned.searchParams.getAll('work_task_id'), [task.work_task_id, zeroTask.work_task_id])
    assert.equal(returned.searchParams.get('fact_cutoff'), cutoff)
    await s.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click()
    await s.page.getByTestId('task-chain-plan').waitFor()
    assert.equal(await s.page.locator('[data-testid^="task-row-"]').count(), 2)
    await record('fixed-task-collection-survives-report-return', s)
  }
  {
    const s = await session({ noProject: true }); await s.page.goto(taskUrl)
    await s.page.getByText(/尚未取得项目数据，不显示为零项/).waitFor()
    assert.equal(await s.page.getByTestId('task-filter-all').count(), 0)
    assert.equal(s.state.reads.filter(r => r.path.startsWith('/ledger/')).length, 0)
    await record('no-project-does-not-display-zero', s)
  }
  for (const [id, options, message] of [
    ['wrong-project-refused', { wrongProject: true }, /任务结果与当前项目/],
    ['read-failure-not-zero', { fail: true }, /合成取数失败/],
    ['empty-project-keeps-guidance', { empty: true }, /当前项目尚无施工任务/],
  ]) {
    const s = await session(options); await s.page.goto(taskUrl); await s.page.getByText(message).waitFor()
    assert.equal(await s.page.locator('[data-testid^="task-row-"]').count(), 0)
    await record(id, s)
  }
  {
    const s = await session({ role: 'manager' }); await s.page.goto(`${base}/dashboard`)
    await s.page.getByRole('button', { name: '查看任务履约链', exact: true }).click()
    await s.page.getByTestId('task-row-synthetic-fill').waitFor()
    await record('manager-home-opens-evidence-workspace', s)
  }
  await fs.writeFile(path.join(out, 'results.json'), JSON.stringify(results, null, 2))
  console.log(JSON.stringify(results, null, 2))
} finally { await browser.close() }
