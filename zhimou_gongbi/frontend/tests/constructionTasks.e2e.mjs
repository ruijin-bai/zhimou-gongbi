/** M03/M04 real React UI with synthetic transport; every API intercepted. */
import assert from 'node:assert/strict'
import { chromium } from 'playwright'
import { mkdir, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'

const base = process.env.TASK_UI_BASE || 'http://127.0.0.1:3926'
const origin = new URL(base).origin
assert.ok(['127.0.0.1', 'localhost'].includes(new URL(base).hostname), 'Only a loopback frontend is allowed')
const output = resolve('../../output/playwright/daily-task-flow')
await mkdir(output, { recursive: true })
const browser = await chromium.launch()
const project = { id: 'task-project-a', name: '任务隔离项目 A', code: 'TASK-A', is_active: true, status: 'active' }
const projectB = { ...project, id: 'task-project-b', name: '任务隔离项目 B', code: 'TASK-B' }
const wp = { id: 'task-wp', project_id: project.id, name: '同位置多工序分项', code: 'WP-01', parent_id: null, node_type: 'subdivision', status: 'active' }
const task = { id: 'work-task-a', project_id: project.id, workpoint_id: wp.id, process_code: 'FILL', process_name: '填筑任务', metric_code: 'quantity', unit: 'm³', target_quantity: 100, unit_price: null, currency: null, price_basis: null, status: 'open', plans: [] }
const taskB = { ...task, id: 'work-task-b', process_code: 'GRAVEL', process_name: '碎石任务', target_quantity: 80 }
const otherTask = { ...task, id: 'work-task-other', project_id: projectB.id, process_code: 'OTHER', process_name: '另项目任务' }
const logTemplate = { id: 'task-log-a', project_id: project.id, workpoint_id: wp.id, workpoint_name: wp.name, work_task_id: task.id, date: '2026-06-02', status: 'draft', version: 1, updated_at: '2026-06-02T12:00:00Z', construction_part: wp.name, process: '填筑', completion: '完成情况', issues: '无', personnel_count: 2, machinery_count: 1, quantity_done: 6, quantity_unit: 'm³', completion_percent: null, daily_output_value: null, image_count: 0, images: [], field_values: {}, ai_observation_refs: [], confirmed_facts: {} }
const cases = []

function deferred() { let resolve; const promise = new Promise(r => { resolve = r }); return { promise, resolve } }
async function session(role = 'manager', options = {}) {
  const context = await browser.newContext({ serviceWorkers: 'block', viewport: options.mobile ? { width: 390, height: 844 } : { width: 1440, height: 1050 }, timezoneId: 'Africa/Lagos' })
  const user = { id: `synthetic-${role}`, role, username: `test-${role}`, full_name: '隔离测试人员', project_id: project.id, project_ids: [project.id, projectB.id] }
  await context.addInitScript(({ user, origin, draft }) => {
    if (location.origin !== origin) return
    localStorage.setItem('token', 'synthetic-task-ui-token')
    localStorage.setItem('user', JSON.stringify(user))
    localStorage.setItem('currentProjectId', 'task-project-a')
    if (draft) localStorage.setItem('zhimou.dailyLogDraft.task-log-a', JSON.stringify(draft))
  }, { user, origin, draft: options.draft })
  const state = { tasks: structuredClone(options.tasks || [task, taskB, otherTask]), writes: [], reads: [], external: [], errors: [], logs: { [logTemplate.id]: { ...structuredClone(logTemplate), ...(options.log || {}) }, ...(options.logs || {}) }, serial: 0, dictionaryReads: 0 }
  await context.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url()), method = req.method(), p = url.pathname.replace('/api/v1', '')
    if (url.origin !== origin) { state.external.push(url.origin); return route.abort() }
    if (!url.pathname.startsWith('/api/')) return route.continue()
    const json = data => route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, message: 'synthetic transport', data }) })
    if (method === 'GET') state.reads.push(p)
    else state.writes.push({ path: p, method, payload: req.postDataJSON() })
    const projectId = url.searchParams.get('project_id') || project.id
    const scopedTasks = () => state.tasks.filter(item => item.project_id === projectId && (!url.searchParams.get('workpoint_id') || item.workpoint_id === url.searchParams.get('workpoint_id')) && (url.searchParams.get('include_closed') === 'true' || item.status !== 'closed'))
    if (p === '/projects') return json([project, projectB])
    const dictionary = p.match(/^\/projects\/([^/]+)\/dictionaries$/)
    if (dictionary) {
      state.dictionaryReads += 1
      if (options.dictionaryFail) return route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ code: 503, message: '合成词表失败' }) })
      if (options.dictionaryGate && dictionary[1] === project.id) await options.dictionaryGate.promise
      return json({ project_id: dictionary[1], crew: [dictionary[1] === project.id ? '项目 A 班组' : '项目 B 班组'], process: ['项目工序候选'], unit: ['项目单位'] })
    }
    if (p === '/vocabulary/units') {
      if (options.dictionaryFail) return route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ code: 503, message: '合成单位失败' }) })
      return json({ units: ['m³', 'm²', 't'] })
    }
    if (p === '/data-assets/overview') return json({ summary: { approved_log_count: 0, workpoint_count: 0 }, metrics: [], fields: [], records: [] })
    if (p === '/provenance/summary') return json({ project_id: projectId, scope: 'current_project', daily_logs: {}, site_images: {}, real_totals: { daily_logs: 0, site_images: 0 }, total: { daily_logs: 0, site_images: 0 }, definitions: {}, caveats: [] })
    if (p === '/workpoints') return json([{ ...wp, project_id: projectId }])
    if (p === '/workpoints/tree') return json([{ ...wp, project_id: projectId, children: [] }])
    if (p === '/ledger/tasks' && method === 'GET') { if (options.tasksGate && projectId === project.id) await options.tasksGate.promise; return json({ items: scopedTasks() }) }
    if (p === '/ledger/tasks' && method === 'POST') {
      const body = req.postDataJSON()
      const created = { ...task, id: 'created-work-task', unit: null, target_quantity: null, unit_price: null, currency: null, price_basis: null, ...body, plans: [] }
      state.tasks.push(created); return json(created)
    }
    const ledgerTask = p.match(/^\/ledger\/tasks\/([^/]+)$/)
    if (ledgerTask && method === 'PATCH') {
      const changed = state.tasks.find(item => item.id === ledgerTask[1]), { reason: _reason, ...body } = req.postDataJSON()
      Object.assign(changed, body); return json(changed)
    }
    if (p === '/ledger/plan-mappings' && method === 'POST') {
      const body = req.postDataJSON()
      const mapping = { mapping_id: 'mapping-1', ...body, import_id: 'p6-import-uuid', task_code: 'P6-A100', task_name: '权威计划作业' }
      state.tasks.find(item => item.id === body.work_task_id).plans.push(mapping)
      return json(mapping)
    }
    const removeMapping = p.match(/^\/ledger\/plan-mappings\/([^/]+)\/remove$/)
    if (removeMapping && method === 'POST') {
      for (const item of state.tasks) item.plans = item.plans.filter(plan => plan.mapping_id !== removeMapping[1])
      return json({ mapping_id: removeMapping[1], status: 'removed' })
    }
    if (p === '/ledger/task-center') {
      const ids = url.searchParams.getAll('work_task_id')
      const items = scopedTasks().filter(item => !ids.length || ids.includes(item.id)).map(item => ({ ...item, work_task_id: item.id, actuals: [], actual_total: null, evidence: { daily_log_count: 0, image_count: 0, has_evidence: false }, todos: [], data_gaps: ['无已发布实绩'], report_hint: '合成验收数据', source_kind: 'synthetic' }))
      return json({ project_id: projectId, as_of: url.searchParams.get('as_of'), fact_cutoff: url.searchParams.get('fact_cutoff'), items, summary: { task_count: items.length, without_actual: items.length, without_evidence: items.length, with_todos: 0 }, notes: [] })
    }
    const entries = p.match(/^\/ledger\/tasks\/([^/]+)\/entries$/)
    if (entries) return json({ project_id: projectId, work_task_id: entries[1], as_of: url.searchParams.get('as_of'), fact_cutoff: url.searchParams.get('fact_cutoff'), items: [], offset: Number(url.searchParams.get('offset') || 0), has_more: false })
    if (p === '/p6/imports') return json([{ id: 'p6-import-uuid', file_name: 'baseline.xer', xer_project_name: '计划基线', imported_at: '2026-06-01T00:00:00Z', project_id: project.id, task_count: 1, aligned_count: 0 }])
    if (p === '/p6/tasks') return json({ items: [{ id: 'p6-task-internal-uuid', task_id: 'source-number-17', task_code: 'P6-A100', task_name: '权威计划作业', excluded: false, wbs_path: 'A' }] })
    if (p === '/daily-logs/report-candidates') {
      state.logs[logTemplate.id].date = url.searchParams.get('date') || logTemplate.date
      return json({ target_date: state.logs[logTemplate.id].date, total: 1, filled_today: 1, plan_week_note: '', candidates: [{ workpoint_id: wp.id, name: wp.name, code: wp.code, filled_today: true, source: 'today', source_label: '今日已有', existing_log_id: logTemplate.id, log_status: 'draft' }] })
    }
    if (p === '/daily-logs' && method === 'GET') { const logs = Object.values(state.logs).filter(log => log.project_id === projectId && (!url.searchParams.get('status') || log.status === url.searchParams.get('status'))); return json({ items: logs, total: logs.length, page: 1, page_size: 100 }) }
    if (p === '/daily-logs' && method === 'POST') {
      const body = req.postDataJSON(), id = 'task-log-created'
      state.logs[id] = { ...structuredClone(logTemplate), quantity_done: null, quantity_unit: null, id, ...body }
      if (options.createGate) await options.createGate.promise
      return json(state.logs[id])
    }
    const daily = p.match(/^\/daily-logs\/([^/]+)(?:\/(.*))?$/)
    if (daily && state.logs[daily[1]]) {
      const log = state.logs[daily[1]]
      if (daily[2] === 'evidence-reviews') return json([])
      if (daily[2] === 'readiness') return json(options.readiness || { ready: true, missing: [], image_count: 0, ledger_ready: true, ledger_missing: [] })
      if (daily[2] === 'submit') { log.status = 'pending_review'; return json(log) }
      if (!daily[2] && method === 'PATCH') {
        if (options.patchGate) await options.patchGate.promise
        Object.assign(log, req.postDataJSON()); log.version += 1; log.updated_at = `2026-06-02T12:00:${String(++state.serial).padStart(2, '0')}Z`
        return json(log)
      }
      if (!daily[2] && method === 'GET') {
        if (options.refreshFailAfterSubmit && log.status === 'pending_review') return route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ code: 503, message: '合成提交后详情刷新失败' }) })
        return json(log)
      }
    }
    if (method === 'GET') return json({ items: [], total: 0 })
    return route.fulfill({ status: 422, contentType: 'application/json', body: JSON.stringify({ code: 422, message: `Synthetic test rejects unhandled write ${p}` }) })
  })
  const page = await context.newPage()
  page.setDefaultTimeout(12000)
  page.on('pageerror', error => state.errors.push(error.message))
  return { context, page, state }
}
async function select(page, label, text) {
  await page.getByRole('combobox', { name: label, exact: false }).click()
  await page.getByRole('option', { name: text }).click()
}
async function run(name, fn) {
  if (process.env.TASK_UI_CASE && !name.includes(process.env.TASK_UI_CASE)) return
  try { await fn(); cases.push({ name, status: 'passed' }); console.log(`PASS ${name}`) }
  catch (e) { cases.push({ name, status: 'failed', error: e.message }); throw e }
}
try {
  await run('create keeps unknown targets, units and price empty; mapping uses internal P6 UUID and explicit ratio', async () => {
    const s = await session()
    try {
      await s.page.goto(`${base}/project-control/ledger?view=tasks`)
      await s.page.getByRole('button', { name: '创建施工任务', exact: true }).click()
      const dialog = s.page.getByRole('dialog')
      await dialog.getByRole('combobox', { name: '施工位置' }).fill('同位置')
      await s.page.getByRole('option').filter({ hasText: wp.name }).click()
      await dialog.getByRole('textbox', { name: '工序编码', exact: true }).fill('DRAIN')
      await dialog.getByRole('button', { name: '创建施工任务', exact: true }).click()
      await dialog.getByText('施工任务已创建。', { exact: false }).waitFor()
      const create = s.state.writes.find(write => write.path === '/ledger/tasks').payload
      assert.equal(create.workpoint_id, wp.id); assert.equal(create.process_code, 'DRAIN')
      for (const key of ['unit', 'target_quantity', 'unit_price', 'currency', 'price_basis']) assert.ok(!(key in create), `${key} must stay absent`)
      await select(s.page, 'P6 计划批次', /baseline\.xer/)
      await select(s.page, 'P6 计划作业', /P6-A100/)
      await dialog.getByRole('spinbutton', { name: /分配给该作业/ }).fill('45')
      await dialog.getByRole('button', { name: '确认关联', exact: true }).click()
      await dialog.getByText('P6 作业关联已保存').waitFor()
      assert.deepEqual(s.state.writes.find(write => write.path === '/ledger/plan-mappings').payload, { work_task_id: 'created-work-task', p6_task_id: 'p6-task-internal-uuid', allocation_ratio: 0.45 })
      assert.deepEqual(s.state.errors, []); assert.deepEqual(s.state.external, [])
    } finally { await s.context.close() }
  })
  await run('configuration follows P6_MANAGE: project manager and documenter cannot configure', async () => {
    for (const role of ['project_manager', 'documenter']) {
      const s = await session(role)
      try {
        await s.page.goto(`${base}/project-control/ledger?view=tasks`)
        await s.page.getByText('填筑任务', { exact: true }).waitFor()
        assert.equal(await s.page.getByRole('button', { name: '创建施工任务', exact: true }).count(), 0)
        assert.equal(await s.page.getByRole('button', { name: '关联 P6 作业', exact: true }).count(), 0)
        assert.equal(await s.page.getByRole('button', { name: '配置任务', exact: true }).count(), 0)
        if (role === 'documenter') assert.equal(await s.page.getByRole('button', { name: '记录本任务', exact: true }).count(), 0)
        assert.equal(s.state.writes.length, 0)
      } finally { await s.context.close() }
    }
  })
  await run('task entry creates the selected process instead of reusing another same-position daily log', async () => {
    const s = await session()
    try {
      await s.page.goto(`${base}/project-control/ledger?view=tasks`)
      await s.page.getByRole('button', { name: '记录本任务', exact: true }).nth(1).click()
      await s.page.getByRole('combobox', { name: '本次施工任务', exact: false }).waitFor().catch(async e => { console.log(JSON.stringify({ url: s.page.url(), errors: s.state.errors, body: await s.page.locator('body').innerText() })); throw e })
      assert.match(s.page.url(), /work_task_id=work-task-b/)
      await s.page.getByRole('button', { name: '核对并填写', exact: true }).click()
      await s.page.waitForURL(url => url.pathname === '/daily-logs/task-log-created')
      assert.equal(new URL(new URL(s.page.url()).searchParams.get('from'), origin).searchParams.get('focus_task_id'), taskB.id)
      const create = s.state.writes.find(write => write.path === '/daily-logs' && write.method === 'POST')
      assert.equal(create.payload.work_task_id, taskB.id)
      assert.equal(s.state.logs['task-log-created'].quantity_done, null)
    } finally { await s.context.close() }
  })
  const sourceQuery = () => new URLSearchParams({ view: 'tasks', as_of: logTemplate.date, fact_cutoff: '2026-06-02T10:12:13.123456Z', include_closed: 'true' })
  const taskSource = id => { const query = sourceQuery(); query.set('focus_task_id', id); query.set('source_offset', '0'); return `/project-control/ledger?${query}` }
  const returnButton = s => s.page.getByRole('button', { name: '← 返回来源工作区', exact: true })
  const verifySource = (s, id) => {
    const query = new URL(s.page.url()).searchParams
    assert.equal(query.get('focus_task_id'), id); assert.equal(query.get('as_of'), logTemplate.date); assert.equal(query.get('fact_cutoff'), '2026-06-02T10:12:13.123456Z'); assert.equal(query.get('include_closed'), 'true'); assert.deepEqual(query.getAll('work_task_id'), [])
    assert.deepEqual(s.state.external, []); assert.deepEqual(s.state.errors, [])
  }
  for (const mobile of [false, true]) await run(`P02 task diary saves confirmed input submits then returns to exact task ${mobile ? '390' : '1440'}`, async () => {
    const s = await session('project_manager', { mobile })
    try {
      await s.page.goto(`${base}/project-control/ledger?${sourceQuery()}`)
      await s.page.getByTestId(`task-row-${taskB.id}`).getByRole('button', { name: '记录本任务', exact: true }).click()
      const incoming = new URL(s.page.url()).searchParams
      assert.equal(incoming.get('work_task_id'), taskB.id); assert.equal(incoming.get('date'), logTemplate.date)
      const from = incoming.get('from'); assert.equal(from, taskSource(taskB.id))
      await returnButton(s).click(); await s.page.getByRole('dialog', { name: '施工任务核对', exact: true }).waitFor(); verifySource(s, taskB.id)
      assert.equal(s.state.writes.length, 0, 'Entering/cancelling cannot create a record')
      await s.page.getByRole('button', { name: '返回清单', exact: true }).click()
      await s.page.getByTestId(`task-row-${taskB.id}`).getByRole('button', { name: '记录本任务', exact: true }).click()
      await s.page.getByRole('button', { name: '核对并填写', exact: true }).click()
      await s.page.waitForURL(url => url.pathname === '/daily-logs/task-log-created')
      assert.equal(new URL(s.page.url()).searchParams.get('from'), from)
      const quantity = s.page.getByRole('spinbutton', { name: '完成工程量', exact: true })
      await quantity.waitFor(); assert.equal(await quantity.inputValue(), '', 'New quantity stays unknown')
      await quantity.fill('3.5'); await s.page.getByRole('combobox', { name: '工程量单位', exact: true }).fill('m³')
      await returnButton(s).click(); const guard = s.page.getByRole('dialog', { name: '内容尚未保存', exact: true }); await guard.waitFor()
      await guard.getByRole('button', { name: '继续编辑', exact: true }).click(); assert.equal(await quantity.inputValue(), '3.5')
      await s.page.getByRole('button', { name: '提交复核', exact: true }).click()
      await s.page.getByText(/已提交复核，等待有权限的人员独立核对/).waitFor()
      assert.equal(new URL(s.page.url()).pathname, '/daily-logs/task-log-created'); assert.equal(new URL(s.page.url()).searchParams.get('from'), from)
      assert.equal(await s.page.getByRole('button', { name: '保存草稿', exact: true }).count(), 0)
      assert.equal(await s.page.getByRole('button', { name: '提交复核', exact: true }).count(), 0)
      assert.equal(s.state.logs['task-log-created'].status, 'pending_review')
      const changes = s.state.writes.filter(w => w.path.startsWith('/daily-logs'))
      assert.deepEqual(changes.map(w => [w.method, w.path]), [['POST', '/daily-logs'], ['PATCH', '/daily-logs/task-log-created'], ['POST', '/daily-logs/task-log-created/submit']])
      assert.equal(changes[0].payload.work_task_id, taskB.id); assert.equal(changes[1].payload.work_task_id, taskB.id); assert.equal(changes[1].payload.quantity_done, 3.5)
      assert.ok(await s.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
      await returnButton(s).scrollIntoViewIfNeeded()
      await s.page.screenshot({ path: resolve(output, `submitted-task-diary-${mobile ? '390' : '1440'}.png`), animations: 'disabled' })
      const diaryPath = new URL(s.page.url()).pathname + new URL(s.page.url()).search
      await s.page.getByRole('button', { name: '进入证据复核', exact: true }).click()
      await s.page.getByTestId('review-queue-item-task-log-created').waitFor()
      await s.page.getByText('3.5 m³', { exact: true }).waitFor()
      const reviewQuery = new URL(s.page.url()).searchParams
      assert.equal(reviewQuery.get('focus'), 'task-log-created'); assert.equal(reviewQuery.get('from'), diaryPath)
      await returnButton(s).click(); await s.page.getByText(/当前记录尚未成为批准实绩/).waitFor()
      assert.equal(s.state.writes.length, 3, 'Opening/returning from review cannot approve or publish')
      await returnButton(s).click(); await s.page.getByRole('dialog', { name: '施工任务核对', exact: true }).waitFor(); verifySource(s, taskB.id)
    } finally { await s.context.close() }
  })
  await run('P02 opening same-task existing diary retains source without creating or rebinding another process', async () => {
    const s = await session('project_manager')
    try {
      await s.page.goto(`${base}/daily-logs/new?${new URLSearchParams({ project_id: project.id, workpoint: wp.id, work_task_id: task.id, date: logTemplate.date, from: taskSource(task.id) })}`)
      await s.page.getByRole('button', { name: '核对并填写', exact: true }).click(); await s.page.waitForURL(url => url.pathname === `/daily-logs/${logTemplate.id}`)
      assert.equal(new URL(s.page.url()).searchParams.get('from'), taskSource(task.id)); assert.equal(s.state.writes.length, 0)
      await returnButton(s).click(); await s.page.getByRole('dialog', { name: '施工任务核对', exact: true }).waitFor(); verifySource(s, task.id)
    } finally { await s.context.close() }
  })
  await run('P02 acknowledged submit remains read-only if latest detail refresh fails and explicit retry recovers', async () => {
    const options = { refreshFailAfterSubmit: true }, s = await session('project_manager', options)
    try {
      await s.page.goto(`${base}/daily-logs/${logTemplate.id}?${new URLSearchParams({ from: taskSource(task.id) })}`)
      await s.page.getByRole('button', { name: '提交复核', exact: true }).click()
      await s.page.getByText(/未能刷新最新日报/).waitFor(); await s.page.getByText(/当前记录尚未成为批准实绩/).waitFor()
      assert.equal(new URL(s.page.url()).pathname, `/daily-logs/${logTemplate.id}`)
      assert.equal(await s.page.getByRole('button', { name: '保存草稿', exact: true }).count(), 0); assert.equal(await s.page.getByRole('button', { name: '提交复核', exact: true }).count(), 0)
      assert.equal(s.state.writes.length, 1); assert.equal(s.state.writes[0].path, `/daily-logs/${logTemplate.id}/submit`)
      options.refreshFailAfterSubmit = false; await s.page.getByRole('button', { name: '重试刷新', exact: true }).click()
      await s.page.getByText(/当前记录尚未成为批准实绩/).waitFor(); await returnButton(s).click()
      await s.page.getByRole('dialog', { name: '施工任务核对', exact: true }).waitFor(); verifySource(s, task.id); assert.equal(s.state.writes.length, 1)
    } finally { await s.context.close() }
  })
  await run('P02 source return stays available through explicit workpoint reselection', async () => {
    const s = await session('project_manager')
    try {
      await s.page.goto(`${base}/daily-logs/new?${new URLSearchParams({ project_id: project.id, workpoint: wp.id, work_task_id: task.id, date: logTemplate.date, from: taskSource(task.id) })}`)
      await s.page.getByRole('button', { name: '选择其他分项', exact: true }).click()
      const query = new URL(s.page.url()).searchParams
      assert.equal(query.get('from'), taskSource(task.id)); assert.equal(query.has('work_task_id'), false); assert.equal(query.has('workpoint'), false)
      await returnButton(s).click(); await s.page.getByRole('dialog', { name: '施工任务核对', exact: true }).waitFor(); verifySource(s, task.id); assert.equal(s.state.writes.length, 0)
    } finally { await s.context.close() }
  })
  await run('P02 in-flight creation disables source return until one server acknowledgement', async () => {
    const gate = deferred(), s = await session('project_manager', { createGate: gate })
    try {
      await s.page.goto(`${base}/daily-logs/new?${new URLSearchParams({ project_id: project.id, workpoint: wp.id, work_task_id: taskB.id, date: logTemplate.date, from: taskSource(taskB.id) })}`)
      const request = s.page.waitForRequest(req => req.method() === 'POST' && new URL(req.url()).pathname.endsWith('/daily-logs'))
      await s.page.getByRole('button', { name: '核对并填写', exact: true }).click(); await request
      assert.equal(await returnButton(s).isDisabled(), true); assert.equal(s.state.writes.length, 1)
      gate.resolve(); await s.page.waitForURL(url => url.pathname === '/daily-logs/task-log-created')
      assert.equal(new URL(s.page.url()).searchParams.get('from'), taskSource(taskB.id)); assert.equal(s.state.writes.length, 1); assert.deepEqual(s.state.external, []); assert.deepEqual(s.state.errors, [])
    } finally { gate.resolve(); await s.context.close() }
  })
  await run('P02 technician submits from own diary list and returns there without management review entry', async () => {
    const s = await session('technician', { mobile: true }), from = `/daily-logs?date=${logTemplate.date}`
    try {
      await s.page.goto(`${base}/daily-logs/${logTemplate.id}?${new URLSearchParams({ from })}`)
      await s.page.getByRole('button', { name: '提交复核', exact: true }).click()
      await s.page.getByText(/当前记录尚未成为批准实绩/).waitFor()
      assert.equal(await s.page.getByRole('button', { name: '进入证据复核', exact: true }).count(), 0)
      assert.equal(s.state.writes.length, 1); assert.equal(s.state.writes[0].path, `/daily-logs/${logTemplate.id}/submit`)
      await returnButton(s).click(); await s.page.waitForURL(url => url.pathname === '/daily-logs' && url.searchParams.get('date') === logTemplate.date)
      assert.deepEqual(s.state.errors, []); assert.deepEqual(s.state.external, [])
    } finally { await s.context.close() }
  })
  await run('P02 ordinary technician submit without source retains dashboard destination', async () => {
    const s = await session('technician')
    try {
      await s.page.goto(`${base}/daily-logs/${logTemplate.id}`)
      await s.page.getByRole('button', { name: '提交复核', exact: true }).click(); await s.page.waitForURL(url => url.pathname === '/dashboard')
      assert.equal(s.state.writes.length, 1); assert.equal(s.state.writes[0].path, `/daily-logs/${logTemplate.id}/submit`)
      assert.deepEqual(s.state.errors, []); assert.deepEqual(s.state.external, [])
    } finally { await s.context.close() }
  })
  await run('task change preserves entered quantity/unit and save carries task binding', async () => {
    const s = await session('technician')
    try {
      await s.page.goto(`${base}/daily-logs/task-log-a`)
      await select(s.page, '本次施工任务', /碎石任务/)
      assert.equal(await s.page.getByRole('spinbutton', { name: '完成工程量', exact: true }).inputValue(), '6')
      assert.equal(await s.page.getByRole('combobox', { name: '工程量单位', exact: true }).inputValue(), 'm³')
      await s.page.getByRole('button', { name: '保存草稿', exact: true }).click()
      await s.page.getByText('已保存', { exact: true }).waitFor()
      const patch = s.state.writes.find(write => write.method === 'PATCH').payload
      assert.equal(patch.work_task_id, taskB.id); assert.equal(patch.quantity_done, 6); assert.equal(patch.quantity_unit, 'm³')
      assert.deepEqual(s.state.errors, [])
    } finally { await s.context.close() }
  })
  await run('submit first saves selected task and keeps editor locked while save is pending', async () => {
    const gate = deferred(), s = await session('technician', { patchGate: gate })
    try {
      await s.page.goto(`${base}/daily-logs/task-log-a`)
      await select(s.page, '本次施工任务', /碎石任务/)
      await s.page.getByRole('button', { name: '提交复核', exact: true }).click()
      await s.page.getByRole('button', { name: '保存中…', exact: true }).waitFor()
      assert.equal(await s.page.getByRole('combobox', { name: '本次施工任务', exact: false }).getAttribute('aria-disabled'), 'true')
      assert.equal(await s.page.getByRole('spinbutton', { name: '完成工程量', exact: true }).isDisabled(), true)
      gate.resolve()
      await s.page.waitForResponse(response => response.url().endsWith('/task-log-a/submit'))
      assert.equal(s.state.writes[0].method, 'PATCH')
      assert.equal(s.state.writes[0].payload.work_task_id, taskB.id)
      assert.ok(s.state.writes.some(write => write.path.endsWith('/task-log-a/submit')))
    } finally { gate.resolve(); await s.context.close() }
  })
  await run('local draft recovery restores task identity alongside entered values', async () => {
    const draft = { v: 1, logId: logTemplate.id, serverUpdatedAt: logTemplate.updated_at, savedAt: '2026-06-02T12:02:00Z', values: { work_task_id: taskB.id, quantity_done: '9', quantity_unit: 'm³' } }
    const s = await session('technician', { draft })
    try {
      await s.page.goto(`${base}/daily-logs/task-log-a`)
      await s.page.getByRole('button', { name: '恢复', exact: true }).click()
      assert.match(await s.page.getByRole('combobox', { name: '本次施工任务', exact: false }).innerText(), /碎石任务/)
      assert.equal(await s.page.getByRole('spinbutton', { name: '完成工程量', exact: true }).inputValue(), '9')
      await s.page.getByRole('button', { name: '保存草稿', exact: true }).click()
      await s.page.getByText('已保存', { exact: true }).waitFor()
      assert.equal(s.state.writes[0].payload.work_task_id, taskB.id)
    } finally { await s.context.close() }
  })
  await run('unbound quantities cannot submit as task actuals', async () => {
    const s = await session('technician', { log: { work_task_id: null } })
    try {
      await s.page.goto(`${base}/daily-logs/task-log-a`)
      await s.page.getByRole('button', { name: '提交复核', exact: true }).click()
      await s.page.getByText('填写工程量前请明确选择施工任务；无任务记录不进入任务统计', { exact: true }).waitFor()
      assert.equal(s.state.writes.length, 0)
    } finally { await s.context.close() }
  })
  await run('closed task cannot save until explicitly replaced and filled quantity stays unchanged', async () => {
    const s = await session('technician', { tasks: [{ ...task, status: 'closed' }, taskB] })
    try {
      await s.page.goto(`${base}/daily-logs/task-log-a`)
      await s.page.getByText('原施工任务已关闭或不属于当前工点，请明确重新选择，数量和单位保留供核对。', { exact: true }).waitFor()
      await s.page.getByRole('button', { name: '保存草稿', exact: true }).click()
      await s.page.getByText('所选施工任务尚未核实或已失效，请重新选择后保存', { exact: true }).waitFor()
      assert.equal(s.state.writes.length, 0)
      await select(s.page, '本次施工任务', /碎石任务/)
      assert.equal(await s.page.getByRole('spinbutton', { name: '完成工程量', exact: true }).inputValue(), '6')
      await s.page.getByRole('button', { name: '保存草稿', exact: true }).click()
      await s.page.getByText('已保存', { exact: true }).waitFor()
      assert.equal(s.state.writes[0].payload.work_task_id, taskB.id)
    } finally { await s.context.close() }
  })
  await run('missing deep-link task cannot silently create an unbound or substituted diary', async () => {
    const s = await session()
    try {
      await s.page.goto(`${base}/daily-logs/new?project_id=${project.id}&workpoint=${wp.id}&work_task_id=missing-task&date=${logTemplate.date}`)
      await s.page.getByText('入口施工任务已失效或不属于当前分项，不能自动改挂到其它任务。', { exact: true }).waitFor()
      assert.equal(await s.page.getByRole('button', { name: '核对并填写', exact: true }).isDisabled(), true)
      assert.equal(s.state.writes.length, 0)
      assert.match(await s.page.getByRole('combobox', { name: '本次施工任务', exact: false }).innerText(), /入口任务未找到/)
    } finally { await s.context.close() }
  })
  await run('late task response from a previous project cannot replace current project tasks', async () => {
    const gate = deferred(), s = await session('manager', { tasksGate: gate })
    try {
      await s.page.goto(`${base}/project-control/ledger?view=tasks`)
      await s.page.getByRole('combobox').first().click()
      await s.page.getByRole('option', { name: projectB.name, exact: true }).click()
    await s.page.getByRole('tab', { name: '施工任务核对', exact: true }).click()
      await s.page.getByText('另项目任务', { exact: true }).waitFor().catch(async e => { console.log(JSON.stringify({ url: s.page.url(), errors: s.state.errors, reads: s.state.reads, body: await s.page.locator('body').innerText() })); throw e })
      gate.resolve()
      await s.page.waitForTimeout(250)
      assert.equal(await s.page.getByText('填筑任务', { exact: true }).count(), 0)
      assert.equal(await s.page.getByText('另项目任务', { exact: true }).count(), 1)
      assert.equal(s.state.writes.length, 0)
    } finally { gate.resolve(); await s.context.close() }
  })
  await run('late diary creation cannot redirect after page unmount and changing position stays locked while creating', async () => {
    const gate = deferred(), s = await session('manager', { createGate: gate })
    try {
      await s.page.goto(`${base}/daily-logs/new?project_id=${project.id}&workpoint=${wp.id}&work_task_id=${taskB.id}&date=${logTemplate.date}`)
      const request = s.page.waitForRequest(req => req.method() === 'POST' && new URL(req.url()).pathname.endsWith('/daily-logs'))
      await s.page.getByRole('button', { name: '核对并填写', exact: true }).click()
      await request
      assert.equal(await s.page.getByRole('button', { name: '选择其他分项', exact: true }).isDisabled(), true)
      await s.page.getByRole('button', { name: '施工台账', exact: true }).click()
      await s.page.waitForURL('**/project-control/ledger')
      const response = s.page.waitForResponse(res => res.request().method() === 'POST' && new URL(res.url()).pathname.endsWith('/daily-logs'))
      gate.resolve()
      await response
      await s.page.waitForTimeout(250)
      assert.equal(new URL(s.page.url()).pathname, '/project-control/ledger')
      assert.equal(s.state.writes.filter(write => write.method === 'POST' && write.path === '/daily-logs').length, 1)
      assert.deepEqual(s.state.errors, [])
    } finally { gate.resolve(); await s.context.close() }
  })
  await run('unknown task can receive explicit unit target and price configuration with required reason', async () => {
    const s = await session('manager', { tasks: [{ ...task, unit: null, target_quantity: null }] })
    try {
      await s.page.goto(`${base}/project-control/ledger?view=tasks`)
      await s.page.getByRole('button', { name: '配置任务', exact: true }).click()
      const dialog = s.page.getByRole('dialog')
      await dialog.getByRole('button', { name: '确认修改任务配置', exact: true }).click()
      await dialog.getByText('请填写本次配置修改原因', { exact: true }).waitFor()
      assert.equal(s.state.writes.length, 0)
      await dialog.getByRole('textbox', { name: '计量单位（可留空）', exact: true }).fill('m³')
      await dialog.getByRole('spinbutton', { name: '目标量（可留空）', exact: true }).fill('100')
      await dialog.getByRole('spinbutton', { name: '单价（无依据留空）', exact: true }).fill('12.5')
      await dialog.getByRole('textbox', { name: '币种（不默认）', exact: true }).fill('CNY')
      await dialog.getByRole('textbox', { name: '价格依据及版本', exact: true }).fill('合成合同 V2 第三项')
      await dialog.getByRole('textbox', { name: '本次修改原因', exact: false }).fill('根据合成基线补齐任务配置')
      await dialog.getByRole('button', { name: '确认修改任务配置', exact: true }).click()
      await dialog.getByText('任务配置已保存；价格变更仅用于后续批准，既有入账保持原值。', { exact: true }).waitFor()
      assert.deepEqual(s.state.writes[0], { path: `/ledger/tasks/${task.id}`, method: 'PATCH', payload: { process_name: task.process_name, unit: 'm³', target_quantity: 100, unit_price: 12.5, currency: 'CNY', price_basis: '合成合同 V2 第三项', status: 'open', reason: '根据合成基线补齐任务配置' } })
      assert.deepEqual(s.state.errors, [])
    } finally { await s.context.close() }
  })
  await run('price cannot save without explicit currency and basis', async () => {
    const s = await session()
    try {
      await s.page.goto(`${base}/project-control/ledger?view=tasks`)
      await s.page.getByRole('button', { name: '配置任务', exact: true }).first().click()
      const dialog = s.page.getByRole('dialog')
      await dialog.getByRole('textbox', { name: '本次修改原因', exact: false }).fill('合成计价校验')
      await dialog.getByRole('spinbutton', { name: '单价（无依据留空）', exact: true }).fill('99')
      await dialog.getByRole('button', { name: '确认修改任务配置', exact: true }).click()
      await dialog.getByText('填写单价时须同时注明币种和价格依据；无依据请全部留空', { exact: true }).waitFor()
      assert.equal(s.state.writes.length, 0)
      await dialog.getByRole('textbox', { name: '币种（不默认）', exact: true }).fill('CNY')
      await dialog.getByRole('button', { name: '确认修改任务配置', exact: true }).click()
      assert.equal(s.state.writes.length, 0)
    } finally { await s.context.close() }
  })
  await run('manager can close configured task and closed task cannot start a new diary', async () => {
    const s = await session('manager', { tasks: [task] })
    try {
      await s.page.goto(`${base}/project-control/ledger?view=tasks`)
      await s.page.getByRole('button', { name: '配置任务', exact: true }).click()
      const dialog = s.page.getByRole('dialog')
      await select(s.page, '任务状态', '关闭')
      await dialog.getByRole('textbox', { name: '本次修改原因', exact: false }).fill('合成任务已结束')
      await dialog.getByRole('button', { name: '确认修改任务配置', exact: true }).click()
      await dialog.getByText('任务配置已保存；价格变更仅用于后续批准，既有入账保持原值。', { exact: true }).waitFor()
      assert.equal(s.state.writes[0].payload.status, 'closed')
      await dialog.getByRole('button', { name: '关闭', exact: true }).click()
      await s.page.getByRole('button', { name: '包含已关闭任务', exact: true }).click()
      await s.page.getByText('填筑任务', { exact: true }).waitFor()
      assert.equal(await s.page.getByRole('button', { name: '记录本任务', exact: true }).isDisabled(), true)
      assert.equal(await s.page.getByRole('button', { name: '配置任务', exact: true }).isEnabled(), true)
    } finally { await s.context.close() }
  })
  await run('ledger readiness warning remains separate from content submission readiness', async () => {
    const s = await session('technician', { log: { work_task_id: null, quantity_done: null, quantity_unit: null }, readiness: { ready: true, missing: [], image_count: 0, ledger_ready: false, ledger_missing: ['尚未绑定施工任务', '完成工程量未知'] } })
    try {
      await s.page.goto(`${base}/daily-logs/task-log-a`)
      await s.page.getByText(/任务统计尚有缺项：尚未绑定施工任务；完成工程量未知/).waitFor()
      await s.page.getByText('已保存内容齐备，可以提交复核', { exact: true }).waitFor()
      const submitted = s.page.waitForResponse(response => response.url().endsWith('/task-log-a/submit'))
      await s.page.getByRole('button', { name: '提交复核', exact: true }).click()
      await submitted
      assert.equal(s.state.writes.length, 1)
      assert.ok(s.state.writes[0].path.endsWith('/submit'))
    } finally { await s.context.close() }
  })
  await run('P6 association removal requires reason and sends the removal action instead of zero allocation', async () => {
    const plan = { mapping_id: 'existing-mapping', p6_task_id: 'p6-task-internal-uuid', import_id: 'p6-import-uuid', task_code: 'P6-A100', task_name: '权威计划作业', allocation_ratio: 0.45 }
    const s = await session('manager', { tasks: [{ ...task, plans: [plan] }] })
    try {
      await s.page.goto(`${base}/project-control/ledger?view=tasks`)
      await s.page.getByRole('button', { name: '关联 P6 作业', exact: true }).click()
      const dialog = s.page.getByRole('dialog')
      await dialog.getByRole('button', { name: '取消关联', exact: true }).click()
      await dialog.getByRole('button', { name: '确认取消关联', exact: true }).click()
      await dialog.getByText('请填写取消关联的原因', { exact: true }).waitFor()
      assert.equal(s.state.writes.length, 0)
      await dialog.getByRole('textbox', { name: '取消关联原因', exact: false }).fill('合成计划批次已替换')
      await dialog.getByRole('button', { name: '确认取消关联', exact: true }).click()
      await dialog.getByText('关联已取消；原关联记录保留用于追溯。', { exact: true }).waitFor()
      assert.deepEqual(s.state.writes, [{ path: '/ledger/plan-mappings/existing-mapping/remove', method: 'POST', payload: { reason: '合成计划批次已替换' } }])
      assert.equal(await dialog.getByRole('button', { name: '取消关联', exact: true }).count(), 0)
    } finally { await s.context.close() }
  })
  await run('project candidates never overwrite values on load and explicit selections save crew process and unit', async () => {
    const s = await session('technician', { log: { crew: '已有班组' } })
    try {
      await s.page.goto(`${base}/daily-logs/task-log-a`)
      await s.page.getByRole('combobox', { name: '项目工序候选（选择后替换正文）', exact: true }).waitFor()
      const crew = s.page.getByRole('combobox', { name: '施工班组', exact: true }), unit = s.page.getByRole('combobox', { name: '工程量单位', exact: true })
      assert.equal(await crew.inputValue(), '已有班组')
      assert.equal(await s.page.getByRole('textbox', { name: '工序内容', exact: true }).inputValue(), '填筑')
      assert.equal(await unit.inputValue(), 'm³')
      await crew.fill('项目 A')
      await s.page.getByRole('option', { name: '项目 A 班组', exact: true }).click()
      await select(s.page, '项目工序候选（选择后替换正文）', '项目工序候选')
      await unit.fill('m²')
      await s.page.getByRole('option', { name: 'm²', exact: true }).click()
      await s.page.getByRole('button', { name: '保存草稿', exact: true }).click()
      await s.page.getByText('已保存', { exact: true }).waitFor()
      assert.equal(s.state.writes[0].payload.crew, '项目 A 班组')
      assert.equal(s.state.writes[0].payload.process, '项目工序候选')
      assert.equal(s.state.writes[0].payload.quantity_unit, 'm²')
      assert.equal(s.state.writes[0].payload.quantity_done, 6)
      assert.equal(s.state.writes[0].payload.work_task_id, task.id)
      assert.equal(s.state.reads.some(path => path.includes('standard-items')), false)
      assert.deepEqual(s.state.errors, [])
    } finally { await s.context.close() }
  })
  await run('candidate failure keeps manual input available and does not block saving', async () => {
    const s = await session('technician', { dictionaryFail: true })
    try {
      await s.page.goto(`${base}/daily-logs/task-log-a`)
      await s.page.getByText('部分填写候选暂时无法加载，可继续自由填写并人工保存；已填内容保留。', { exact: true }).waitFor()
      await s.page.getByRole('combobox', { name: '施工班组', exact: true }).fill('人工班组')
      await s.page.getByRole('textbox', { name: '工序内容', exact: true }).fill('人工填写\n第二行仍可填写')
      await s.page.getByRole('combobox', { name: '工程量单位', exact: true }).fill('人工单位')
      await s.page.getByRole('button', { name: '保存草稿', exact: true }).click()
      await s.page.getByText('已保存', { exact: true }).waitFor()
      assert.equal(s.state.writes[0].payload.crew, '人工班组')
      assert.equal(s.state.writes[0].payload.process, '人工填写\n第二行仍可填写')
      assert.equal(s.state.writes[0].payload.quantity_unit, '人工单位')
    } finally { await s.context.close() }
  })
  await run('late project dictionary response cannot replace current project candidates or entered content', async () => {
    const gate = deferred()
    const nextLog = { ...logTemplate, id: 'task-log-b', project_id: projectB.id, work_task_id: otherTask.id, construction_part: '项目 B 日报', crew: 'B 已有班组', process: 'B 手写工序', quantity_unit: 'B 手写单位' }
    const s = await session('manager', { dictionaryGate: gate, logs: { [nextLog.id]: nextLog } })
    try {
      await s.page.goto(`${base}/daily-logs/task-log-a`)
      await s.page.getByRole('combobox', { name: '施工班组', exact: true }).waitFor()
      await s.page.getByRole('combobox').first().click()
      await s.page.getByRole('option', { name: projectB.name, exact: true }).click()
      await s.page.waitForURL('**/daily-logs')
      await s.page.getByRole('row').filter({ hasText: '项目 B 日报' }).getByRole('button', { name: '继续填写', exact: true }).click()
      await s.page.waitForURL('**/daily-logs/task-log-b')
      await s.page.getByRole('combobox', { name: '项目工序候选（选择后替换正文）', exact: true }).waitFor()
      gate.resolve()
      await s.page.waitForTimeout(250)
      const crew = s.page.getByRole('combobox', { name: '施工班组', exact: true })
      assert.equal(await crew.inputValue(), 'B 已有班组')
      assert.equal(await s.page.getByRole('textbox', { name: '工序内容', exact: true }).inputValue(), 'B 手写工序')
      assert.equal(await s.page.getByRole('combobox', { name: '工程量单位', exact: true }).inputValue(), 'B 手写单位')
      await crew.fill('项目 ')
      await s.page.getByRole('option', { name: '项目 B 班组', exact: true }).waitFor()
      assert.equal(await s.page.getByRole('option', { name: '项目 A 班组', exact: true }).count(), 0)
      assert.equal(s.state.writes.length, 0)
      assert.deepEqual(s.state.errors, [])
    } finally { gate.resolve(); await s.context.close() }
  })
} finally {
  await browser.close()
  const summary = { mode: 'real-app-synthetic-transport', base, allApiIntercepted: true, cases }
  const summaryName = process.env.TASK_UI_CASE ? `summary-${process.env.TASK_UI_CASE.replace(/[^a-zA-Z0-9_-]/g, '_')}.json` : 'summary.json'
  await writeFile(resolve(output, summaryName), JSON.stringify(summary, null, 2))
  console.log(JSON.stringify(summary, null, 2))
}
