/** Actual App independent implementation review. Explicit in-memory synthetic APIs only. */
import assert from 'node:assert/strict'
import { mkdir, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { chromium } from 'playwright'
const base = process.env.REVIEW_UI_BASE || 'http://127.0.0.1:3111', origin = new URL(base).origin
assert.ok(new URL(base).hostname === '127.0.0.1' && ['3111', '3174'].includes(new URL(base).port))
const output = resolve('../../output/playwright/decision-review', new Date().toISOString().replace(/[:.]/g, '-'))
await mkdir(output, { recursive: true })
const browser = await chromium.launch(), results = []
const project = { id: 'syn-review-project', name: '合成实施复查项目', code: 'SR', status: 'active' }
const taskId = 'syn-review-task', issueId = 'syn-review-issue', decisionId = 'syn-review-decision', cutoff = '2026-10-03T10:12:13.123456Z'
const task = { id: taskId, project_id: project.id, workpoint_id: 'syn-wp', name: '合成桩基任务', process_name: '合成桩基任务', process_code: 'PILE', metric_code: 'quantity', unit: 'm³', status: 'open', source_kind: 'synthetic', target_quantity: 100, plans: [], mappings: [], ledger: { actuals: [] } }
const images = ['discovery', 'rectify', 'review'].map(kind => ({ id: `syn-${kind}-image`, project_id: project.id, workpoint_id: 'syn-wp', original_filename: `合成${kind}影像.png`, source_kind: 'synthetic', counts_as_real: false, created_at: '2026-10-03T10:00:00Z', capture_time: '2026-10-03T09:00:00Z', file_type: 'png', recognition_status: 'pending' }))
const sourceIssue = `/issues?issue_id=${issueId}&from=${encodeURIComponent('/project-control/plan/p6?focus_decision_id=' + decisionId)}`
function fixture(options) {
  const issue = { id: issueId, project_id: project.id, work_task_id: taskId, workpoint_id: 'syn-wp', title: '合成资源增配责任事项', category: '进度', risk_level: 'medium', status: options.status || 'resolved', version: 4, round: 1, owner_id: 'syn-owner', responsibility: '合成施工组', deadline: '2026-10-05', control_measures: '核对资源实施情况', discovery_image_id: images[0].id, rectification_image_id: images[1].id, review_image_id: null, review_submitted_by: 'syn-owner', linked_warning_ids: [], overdue: false }
  const input = { remainingQuantity: '40', unit: 'm³', availableShifts: '4', currency: null, measures: [{ id: 'base', name: '原资源', productivity: '10', preparationShifts: '0', mobilizationCost: null, incrementalCostPerShift: null, basis: '原方案冻结依据' }, { id: 'more', name: '资源增配', productivity: '20', preparationShifts: '1', mobilizationCost: null, incrementalCostPerShift: null, basis: '增配方案冻结依据' }] }
  const decision = { id: decisionId, project_id: project.id, work_task_id: taskId, workpoint_id: 'syn-wp', issue_id: issueId, import_id: 'syn-import', p6_task_id: 'syn-p6-task', as_of: '2026-10-01', fact_cutoff: '2026-10-01T10:12:13.123456Z', context_sha256: 'a'.repeat(64), created_at: '2026-10-01T12:00:00Z', created_by: 'syn-manager', selected_option_id: 'more', selection_reason: '合成资源协调理由', review_goal: '复查实施和批准净量', context_snapshot: { project_id: project.id, task_options: [task], risk: { evidence_refs: { entry_ids: ['syn-baseline-entry'], mapping_ids: ['syn-mapping'] } } }, comparison_snapshot: { version: 'measure_comparison_v1', quantity_basis: 'frozen_task', input, results: input.measures.map((m, index) => ({ option_id: m.id, name: m.name, production_shifts: index ? 2 : 4, total_shifts: index ? 3 : 4, incremental_cost: null, currency: null, window_gap: 0, errors: [], gaps: ['费用未知'] })) }, issue, reviews: [] }
  return { issue, decision, history: [], writes: [], reads: [], unknown: [], external: [], errors: [], options }
}
function frozenReview(state, body) {
  return { id: `syn-review-${state.decision.reviews.length + 1}`, issue_version: state.issue.version, issue_round: state.issue.round, action: body.action, assessment: body.assessment, note: body.note, created_by: 'syn-reviewer', created_at: '2026-10-03T12:00:00Z', review_image_id: body.review_image_id,
    snapshot: { version: 'measure_review_v1', observation: { start_date: body.start_date, end_date: body.end_date, fact_cutoff: body.fact_cutoff, ledger: { actuals: [{ metric_code: 'quantity', unit: 'm³', source_kind: 'synthetic', net_quantity: '40', entry_count: 1 }, { metric_code: 'area', unit: 'm²', source_kind: 'legacy_unknown', net_quantity: '2', entry_count: 1 }], amounts: [{ currency: 'USD', source_kind: 'synthetic', amount: '120' }, { currency: 'NGN', source_kind: 'synthetic', amount: '300' }], entry_ids: ['syn-approved-entry'], daily_log_ids: ['syn-review-log'], entries_without_price: 1, approved_logs_without_ledger: ['syn-unposted-log'] } }, reported: { ...body, authority: 'role_reported' }, comparison: { comparable: false, quantity_matches: false, production_shifts_delta: null, total_shifts_delta: null, cost_delta: null, gaps: ['其他计量项与未入账日报仍需核对'], notice: '销项不证明资源增配产生因果改善' } } }
}
async function session(state, role = 'manager', actorId = 'syn-reviewer', mobile = false) {
  const context = await browser.newContext({ serviceWorkers: 'block', viewport: { width: mobile ? 390 : 1440, height: mobile ? 844 : 1080 }, timezoneId: 'Africa/Lagos' })
  await context.addInitScript(({ origin, role, actorId, pid }) => { if (location.origin === origin && !sessionStorage.getItem('syn-initialized')) { localStorage.setItem('token', 'synthetic-review-token'); localStorage.setItem('user', JSON.stringify({ id: actorId, username: actorId, full_name: '合成岗位人员', role, project_ids: [pid] })); localStorage.setItem('currentProjectId', pid); sessionStorage.setItem('syn-initialized', '1') } }, { origin, role, actorId, pid: project.id })
  await context.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url()), p = url.pathname.replace(/^\/api\/v1/, ''), method = request.method()
    if (url.origin !== origin) { state.external.push(url.origin); return route.abort() }
    if (!url.pathname.startsWith('/api/')) return route.continue()
    const reply = (data, status = 200, message = 'synthetic implementation review') => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify({ code: status, data, message }) })
    try {
      if (method !== 'GET') {
        const body = request.postDataJSON(); state.writes.push({ p, method, body, actorId, role })
        assert.equal(method, 'POST'); assert.equal(body.expected_version ?? body.expected_issue_version, state.issue.version)
        if (p === `/issues/${issueId}/transition`) {
          const next = { dispatch: ['open', 'dispatched'], start: ['dispatched', 'rectifying'], submit_review: ['rectifying', 'resolved'] }[body.action]
          assert.ok(next); assert.equal(state.issue.status, next[0]); assert.ok(body.action === 'dispatch' ? role === 'manager' : actorId === state.issue.owner_id)
          if (body.action === 'submit_review') { assert.ok(body.rectification_note); assert.equal(body.rectification_image_id, images[1].id); assert.equal(body.discovery_image_id, images[0].id); state.issue.review_submitted_by = actorId }
          Object.assign(state.issue, body, { version: state.issue.version + 1, status: next[1] }); state.history.push({ id: `syn-event-${state.issue.version}`, action: body.action, actor_id: actorId, created_at: '2026-10-03T12:00:00Z', detail: { version: state.issue.version, round: state.issue.round, actor_name: actorId }, legacy: false }); return reply(state.issue)
        }
        assert.equal(p, `/measure-decisions/${decisionId}/reviews`); assert.equal(role, 'manager'); assert.notEqual(actorId, state.issue.owner_id); assert.notEqual(actorId, state.issue.review_submitted_by); assert.equal(state.issue.status, 'resolved'); assert.equal(body.expected_issue_round, state.issue.round); assert.equal(body.expected_context_sha256, state.decision.context_sha256); assert.match(body.request_id, /^[0-9a-f-]{36}$/); assert.ok(body.start_date > state.decision.as_of); assert.ok(body.end_date >= body.start_date); assert.ok(Date.parse(body.fact_cutoff) >= Date.parse(state.decision.fact_cutoff)); assert.equal(body.cost_amount, null); assert.equal(body.preparation_shifts, '0'); assert.ok(body.measurement_basis)
        if (state.options.failOnce && state.writes.filter(w => w.p === p).length === 1) return reply(null, 503, '合成复查受理失败')
        if (state.options.badReply) { const wrong = structuredClone(state.decision); wrong.issue.status = 'closed'; wrong.issue.version = state.issue.version + 1; if (state.options.badReply === 'task') wrong.work_task_id = 'other-task'; else wrong.issue.version = state.issue.version; return reply(wrong) }
        const frozen = frozenReview(state, body); state.issue.version++; if (body.action === 'return_review') { state.issue.round++; state.issue.review_submitted_by = null; state.issue.rectification_image_id = null }; state.issue.status = body.action === 'approve_review' ? 'closed' : 'rectifying'; state.issue.review_note = body.note; state.issue.review_image_id = body.review_image_id; state.issue.reviewed_by = actorId; if (body.action === 'return_review') { state.issue.review_note = null; state.issue.review_image_id = null; state.issue.reviewed_by = null }
        state.decision.reviews.push(frozen); return reply(state.decision)
      }
      state.reads.push({ p, query: url.search })
      if (p === '/projects') return reply([project])
      if (p === '/workpoints' || p === '/workpoints/tree') return reply([{ id: 'syn-wp', project_id: project.id, name: '合成桥梁部位', node_type: 'subdivision', children: [] }])
      if (p === '/issues') return reply([state.issue])
      if (p === `/issues/${issueId}`) return reply(state.issue)
      if (p === `/issues/${issueId}/history`) return reply(state.history)
      if (p === `/measure-decisions/by-issue/${issueId}`) return reply(state.decision)
      if (p === '/issues/owners') return reply([{ id: 'syn-owner', name: '合成现场责任人', role: 'technician' }])
      if (p === '/issues/stats') return reply({ active: state.issue.status === 'closed' ? 0 : 1, total: 1, overdue: 0, [state.issue.status]: 1 })
      if (p === '/issues/my-todo') return reply({ scope: role === 'documenter' ? 'none' : role === 'technician' ? 'rectify' : 'review', scope_note: '合成受控流程', total: role === 'documenter' ? 0 : 1, items: role === 'documenter' ? [] : [{ id: issueId }] })
      if (p === '/ledger/tasks') return reply({ items: [task] })
      if (p === '/images') return reply({ items: images, total: images.length, page: 1, page_size: 100 })
      if (p === '/warnings/inbox/messages') return reply({ items: [], total: 0, unread: 0, page: 1, page_size: 20 })
      if (p === '/warnings/outbox/pending') return reply({ items: [], pending: 0, counts: { pending: 0 }, channels: [], scheduler_enabled: false })
      if (p === '/ledger/task-center') return reply({ items: [], total: 0, notes: ['合成只读回查'], as_of: url.searchParams.get('as_of'), fact_cutoff: url.searchParams.get('fact_cutoff') })
      if (p === '/daily-logs/syn-review-log') return reply({ id: 'syn-review-log', project_id: project.id, work_task_id: taskId, workpoint_id: 'syn-wp', date: '2026-10-03', status: 'approved', version: 7, revision_number: 3, construction_part: '合成当前日报', completion: '当前日报不能替代冻结复查', field_values: {}, images: [] })
      if (p === '/daily-logs/syn-review-log/readiness') return reply({ ready: true, missing: [], image_count: 0 })
      if (p === '/daily-logs/syn-review-log/evidence-reviews') return reply([])
      if (p === '/vocabulary/units') return reply({ units: ['m³'] })
      if (p === `/projects/${project.id}/dictionaries`) return reply({ crews: [], processes: [], units: ['m³'] })
      const image = images.find(i => p === `/images/${i.id}`); if (image) return reply(image)
      if (p === '/images/uploaders') return reply([])
      if (p === '/images/syn-review-image/related-logs' || p === '/ai-observations/by-image/syn-review-image') return reply([])
      if (/^\/images\/syn-\w+-image\/(thumbnail|file)$/.test(p)) return route.fulfill({ contentType: 'image/png', body: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jz0kAAAAASUVORK5CYII=', 'base64') })
      state.unknown.push({ p, method }); return route.abort()
    } catch (e) { state.unknown.push({ p, method, assertion: e.message }); return route.abort() }
  })
  const page = await context.newPage(); page.setDefaultTimeout(12000); page.on('pageerror', e => state.errors.push(e.message))
  await page.goto(base + sourceIssue); await page.getByTestId('issue-closure-dialog').getByText(state.issue.title, { exact: true }).waitFor()
  return { context, page, dialog: page.getByTestId('issue-closure-dialog') }
}
async function select(s, label, option) { await s.dialog.getByRole('combobox', { name: label, exact: false }).click(); await s.page.getByRole('option', { name: option, exact: true }).click() }
async function fillReview(s) {
  for (const [label, value] of Object.entries({ '复查结论': '已核对本轮施工证据，因果改善仍未证明', '复查观察开始': '2026-10-02', '复查观察结束': '2026-10-03', '复查已知事实截至（UTC）': cutoff, '实际生产作业日': '0.5', '实际准备作业日': '0', '实际岗位与资源': '合成现场记录资源', '作业日与费用测量依据': '合成独立岗位核对记录' })) await s.dialog.getByLabel(label, { exact: true }).fill(value)
  await select(s, '复查影像', images[2].original_filename)
}
async function checkedReview(s, state) {
  const review = s.dialog.getByTestId('measure-decision-review').last(); await review.getByText(/销项不证明资源增配产生因果改善/).waitFor()
  assert.match(await review.innerText(), /生产 0.5 \/ 准备 0 作业日；费用 未取得/); assert.match(await review.innerText(), /40 m³/); assert.match(await review.innerText(), /2 m²/); assert.match(await review.innerText(), /120 USD/); assert.match(await review.innerText(), /300 NGN/); assert.match(await review.innerText(), /未入账/)
  assert.equal(state.decision.reviews.at(-1).assessment, 'insufficient_evidence'); assert.equal(state.decision.reviews.at(-1).snapshot.comparison.cost_delta, null)
  return review
}
async function run(name, options, check) {
  if (process.env.REVIEW_UI_CASE && !name.includes(process.env.REVIEW_UI_CASE)) return
  const state = fixture(options), sessions = []; const open = async (role, id, mobile = options.mobile) => { const s = await session(state, role, id, mobile); sessions.push(s); return s }; let error
  try { await check(state, open); for (const key of ['unknown', 'external', 'errors']) assert.deepEqual(state[key], [], key) } catch (e) { error = e }
  const s = sessions.at(-1); if (s) { await s.page.screenshot({ path: resolve(output, name + (error ? '-failed' : '') + '.png'), animations: 'disabled' }).catch(() => {}); if (error) await writeFile(resolve(output, name + '-failed.txt'), await s.page.locator('body').innerText()) }
  results.push({ name, passed: !error, error: error?.stack, ...state, options: undefined }); console.log(`${error ? 'FAIL' : 'PASS'} ${name}${error ? ': ' + error.message : ''}`)
  for (const s of sessions) await s.context.close()
}
try {
  for (const mobile of [false, true]) await run(`P07-roles-dispatch-submit-independent-close-${mobile ? 390 : 1440}`, { mobile, status: 'open' }, async (state, open) => {
    let s = await open('manager', 'syn-manager'); await s.dialog.getByRole('button', { name: '派发整改', exact: true }).click(); await s.dialog.getByText('已派发', { exact: true }).first().waitFor(); await s.context.close()
    s = await open('technician', 'syn-owner'); await s.dialog.getByRole('button', { name: '开始整改', exact: true }).click(); await s.dialog.getByLabel('整改说明', { exact: true }).fill('合成责任人提交实施证据'); await select(s, '整改影像', images[1].original_filename); await s.dialog.getByRole('button', { name: '提交整改证据', exact: true }).click(); await s.dialog.getByText('责任人和本轮提交人不得复查、销项或退回自己的处置。', { exact: true }).waitFor(); assert.equal(state.issue.status, 'resolved'); await s.context.close()
    s = await open('manager', 'syn-reviewer'); await fillReview(s); await s.dialog.getByRole('button', { name: '复查并销项', exact: true }).click(); await checkedReview(s, state); assert.equal(state.issue.status, 'closed'); assert.deepEqual(state.writes.map(w => w.body.action), ['dispatch', 'start', 'submit_review', 'approve_review'])
    await s.dialog.getByRole('button', { name: '全部备选与原假设' }).click(); assert.equal(await s.dialog.getByRole('table', { name: '已保存的全部处置方案' }).count(), mobile ? 0 : 1)
    if (mobile) { const choices = s.dialog.getByTestId('saved-measure-options'); assert.match(await choices.innerText(), /原方案冻结依据/); assert.match(await choices.innerText(), /增配方案冻结依据/); assert.match(await choices.innerText(), /准备 1 日/); assert.match(await choices.innerText(), /费用未知/); assert.ok(await s.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)); assert.ok(await choices.evaluate(n => n.scrollWidth <= n.clientWidth + 1)) }
  })
  await run('P07-return-retains-conclusion-and-required-reason', {}, async (state, open) => { const s = await open('manager', 'syn-reviewer'); await fillReview(s); await s.dialog.getByLabel('退回、重开或作废原因', { exact: true }).fill('补齐未入账日报的批准证据'); await s.dialog.getByRole('button', { name: '退回整改', exact: true }).click(); await checkedReview(s, state); assert.equal(state.issue.status, 'rectifying'); assert.equal(state.issue.round, 2); assert.equal(state.decision.reviews[0].issue_round, 1); assert.equal(state.decision.reviews[0].issue_version, 4); assert.equal(state.writes[0].body.note, '已核对本轮施工证据，因果改善仍未证明\n退回原因：补齐未入账日报的批准证据'); assert.match(await s.dialog.getByTestId('measure-decision-review').innerText(), /退回原因：补齐未入账/); assert.equal(await s.dialog.getByTestId('measure-review-input').count(), 0) })
  for (const actorId of ['syn-owner', 'syn-submitter']) await run(`P07-manager-self-review-blocked-${actorId}`, {}, async (state, open) => { if (actorId === 'syn-submitter') state.issue.review_submitted_by = actorId; const s = await open('manager', actorId); await s.dialog.getByText('责任人和本轮提交人不得复查、销项或退回自己的处置。', { exact: true }).waitFor(); assert.equal(await s.dialog.getByRole('button', { name: '复查并销项', exact: true }).isEnabled(), false); assert.equal(await s.dialog.getByRole('button', { name: '退回整改', exact: true }).isEnabled(), false); assert.equal(state.writes.length, 0) })
  await run('P07-documenter-read-only', {}, async (state, open) => { const s = await open('documenter', 'syn-reader'); assert.equal(await s.dialog.getByRole('button', { name: '复查并销项', exact: true }).count(), 0); assert.equal(await s.dialog.getByTestId('measure-review-input').count(), 0); assert.equal(state.writes.length, 0) })
  await run('P07-interval-timezone-and-zero-basis-gates', {}, async (state, open) => { const s = await open('manager', 'syn-reviewer'); await fillReview(s); const submit = s.dialog.getByRole('button', { name: '复查并销项', exact: true }); await s.dialog.getByLabel('复查已知事实截至（UTC）', { exact: true }).fill('2026-10-03T10:00:00'); await submit.click(); await s.dialog.getByText(/有效观察起止日期及带时区/).waitFor(); await s.dialog.getByLabel('复查已知事实截至（UTC）', { exact: true }).fill(cutoff); await s.dialog.getByLabel('复查观察开始', { exact: true }).fill('2026-10-01'); await submit.click(); await s.dialog.getByText(/观察区间须在原决定施工截至日期之后/).waitFor(); await s.dialog.getByLabel('复查观察开始', { exact: true }).fill('2026-10-02'); await s.dialog.getByLabel('作业日与费用测量依据', { exact: true }).fill(''); await submit.click(); await s.dialog.getByText(/包括明确填0，都须说明测量依据/).waitFor(); assert.equal(state.writes.length, 0) })
  await run('P07-failed-review-keeps-input-and-idempotent-retry', { failOnce: true }, async (state, open) => { const s = await open('manager', 'syn-reviewer'); await fillReview(s); await s.dialog.getByRole('button', { name: '复查并销项', exact: true }).click(); await s.dialog.getByText('合成复查受理失败。输入已保留。', { exact: true }).waitFor(); assert.equal(await s.dialog.getByLabel('实际生产作业日', { exact: true }).inputValue(), '0.5'); assert.equal(state.issue.status, 'resolved'); await s.dialog.getByRole('button', { name: '复查并销项', exact: true }).click(); await checkedReview(s, state); assert.deepEqual(state.writes[0].body, state.writes[1].body) })
  for (const badReply of ['task', 'version']) await run(`P07-mismatched-${badReply}-response-keeps-draft`, { badReply }, async (state, open) => { const s = await open('manager', 'syn-reviewer'); await fillReview(s); await s.dialog.getByRole('button', { name: '复查并销项', exact: true }).click(); await s.dialog.getByText(/复查回包与当前决定或责任事项不一致/).waitFor(); assert.equal(await s.dialog.getByLabel('实际准备作业日', { exact: true }).inputValue(), '0'); assert.equal(state.issue.status, 'resolved'); assert.equal(await s.dialog.getByTestId('measure-decision-review').count(), 0); state.options.badReply = null; await s.dialog.getByRole('button', { name: '复查并销项', exact: true }).click(); await checkedReview(s, state) })
  await run('P07-review-source-protects-unsaved-next-round', {}, async (state, open) => {
    state.decision.reviews.push(frozenReview(state, { action: 'return_review', assessment: 'insufficient_evidence', note: '上一轮退回结论', start_date: '2026-10-02', end_date: '2026-10-03', fact_cutoff: cutoff, cost_amount: null, preparation_shifts: '0', production_shifts: '0.5', cost_scope: 'unspecified' }))
    const s = await open('manager', 'syn-reviewer'); await fillReview(s); const review = s.dialog.getByTestId('measure-decision-review'); await review.getByRole('button', { name: '回查本轮复查来源' }).click(); await review.getByRole('button', { name: '日报 1（当前版本）', exact: true }).click()
    const guard = s.page.getByRole('dialog', { name: '内容尚未保存', exact: true }); await guard.getByRole('button', { name: '继续编辑', exact: true }).click(); assert.equal(await s.dialog.getByLabel('实际生产作业日', { exact: true }).inputValue(), '0.5'); assert.equal(new URL(s.page.url()).pathname, '/issues')
    await review.getByRole('button', { name: '日报 1（当前版本）', exact: true }).click(); await guard.getByRole('button', { name: '不保存离开', exact: true }).click(); await s.page.waitForURL(u => u.pathname === '/daily-logs/syn-review-log'); await s.dialog.waitFor({ state: 'hidden' }); await s.page.getByRole('button', { name: /返回来源工作区/ }).click(); await s.dialog.getByTestId('measure-decision-review').waitFor(); assert.equal(await s.dialog.getByLabel('实际生产作业日', { exact: true }).inputValue(), ''); assert.equal(state.writes.length, 0)
  })
  for (const mobile of [false, true]) await run(`P07-frozen-source-return-${mobile ? 390 : 1440}`, { mobile }, async (state, open) => {
    const s = await open('manager', 'syn-reviewer'); await fillReview(s); await s.dialog.getByRole('button', { name: '复查并销项', exact: true }).click(); let review = await checkedReview(s, state); await review.getByRole('button', { name: '回查本轮复查来源' }).click(); await review.getByText(/日报打开当前版本，不能替代本轮冻结依据/).waitFor()
    for (const [label, path] of [['回查任务实绩', '/project-control/ledger'], ['日报 1（当前版本）', '/daily-logs/syn-review-log'], ['本轮复查影像', '/images']]) {
      review = s.dialog.getByTestId('measure-decision-review'); const accordion = review.getByRole('button', { name: '回查本轮复查来源' }); if (await accordion.getAttribute('aria-expanded') !== 'true') await accordion.click(); await review.getByRole('button', { name: label, exact: false }).click(); await s.page.waitForURL(u => u.pathname === path); await s.dialog.waitFor({ state: 'hidden' }); const url = new URL(s.page.url()); assert.equal(url.searchParams.get('from'), sourceIssue); if (path.endsWith('ledger')) { assert.equal(url.searchParams.get('focus_task_id'), taskId); assert.equal(url.searchParams.get('as_of'), '2026-10-03'); assert.equal(url.searchParams.get('fact_cutoff'), cutoff) }; if (path === '/images') assert.equal(url.searchParams.get('focus'), images[2].id)
      if (path === '/images') { await s.page.getByRole('heading', { name: '影像详情', exact: true }).waitFor(); await s.page.getByRole('button', { name: '关闭影像详情', exact: true }).click() }; await s.page.getByRole('button', { name: /返回来源工作区/ }).first().click(); await s.dialog.getByTestId('measure-decision-review').waitFor(); assert.equal(new URL(s.page.url()).pathname + new URL(s.page.url()).search, sourceIssue)
    }
    assert.equal(state.writes.length, 1)
  })
} finally { await browser.close(); await writeFile(resolve(output, 'results.json'), JSON.stringify({ scope: 'actual frontend; explicitly synthetic APIs; no database/model calls', results }, null, 2)); console.log(JSON.stringify({ output, passed: results.filter(r => r.passed).length, total: results.length })) }
if (results.some(r => !r.passed)) process.exitCode = 1
