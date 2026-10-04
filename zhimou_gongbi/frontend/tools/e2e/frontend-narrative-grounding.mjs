/** Q02 isolated component replay. Actual components/providers, synthetic APIs only. */
import assert from 'node:assert/strict'
import { mkdir, writeFile, rename, rmdir } from 'node:fs/promises'
import { resolve, relative } from 'node:path'
import { chromium } from 'playwright'

const requestedOrigin = new URL(process.env.NARRATIVE_TEST_ORIGIN || 'http://127.0.0.1:3174')
assert.ok(requestedOrigin.protocol === 'http:' && requestedOrigin.hostname === '127.0.0.1' && !requestedOrigin.username && !requestedOrigin.password && requestedOrigin.pathname === '/' && !requestedOrigin.search && !requestedOrigin.hash, 'Only an explicit loopback frontend origin is permitted')
const origin = requestedOrigin.origin
const runId = new Date().toISOString().replace(/[:.]/g, '-')
const output = resolve('../../output/playwright/narrative-grounding-tests', runId)
const runtimeOutput = resolve('output/playwright/narrative-grounding-tests', runId)
await mkdir(output, { recursive: true })
await mkdir(runtimeOutput, { recursive: true })
const runtimePath = `/${relative(process.cwd(), runtimeOutput).replaceAll('\\', '/')}/index.html`
await writeFile(resolve(runtimeOutput, 'index.html'), '<!doctype html><html lang="zh-CN"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>B05 隔离组件验收</title></head><body><div id="root"></div><script type="module" src="./harness.tsx"></script></body></html>', 'utf8')
await writeFile(resolve(runtimeOutput, 'harness.tsx'), `import React, {useEffect, useState} from 'react'
import {createRoot} from 'react-dom/client'
import {BrowserRouter, useLocation} from 'react-router-dom'
import {ThemeProvider, CssBaseline, Box, Button, Stack, TextField, Typography} from '@mui/material'
import theme from '/src/theme/theme'
import {AuthProvider} from '/src/store/AuthContext'
import {ProjectProvider, useProject} from '/src/store/ProjectContext'
import {useAuth} from '/src/hooks/useAuth'
import {UIProvider} from '/src/store/UIContext'
import AINarrativePanel from '/src/components/report/AINarrativePanel'
const fixture = (window as any).__NARRATIVE_FIXTURE__
function Workbench() {
  const {user, canEditReports, logout, login} = useAuth()
  const {currentProject, projects, setCurrentProject} = useProject()
  const location = useLocation()
  const [progress, setProgress] = useState('人工进展：保持已确认正文')
  const [plan, setPlan] = useState('人工计划：保持原安排')
  const [busy, setBusy] = useState(false)
  const [applied, setApplied] = useState(0)
  const selector = user?.id === fixture.newUser.id ? 'new' : currentProject?.id === fixture.projects[1].id ? 'b' : 'a'
  const current = fixture.reports[selector]
  useEffect(() => { setProgress('人工进展：保持已确认正文'); setPlan('人工计划：保持原安排'); setApplied(0) }, [user?.id, currentProject?.id])
  return <Box sx={{maxWidth:980, mx:'auto', p:1.5}}>
    <Typography variant="h6">B05 实际报告研判组件 · 合成来源隔离验收</Typography>
    <Typography data-testid="identity">{user?.full_name || '未登录'} · {currentProject?.name || '项目加载中'}</Typography>
    <Stack direction="row" gap={1} flexWrap="wrap" sx={{my:1}}>
      <Button onClick={() => { const project = projects.find(p => p.id === fixture.projects[1].id); if(project) setCurrentProject(project) }}>切换到项目 B</Button>
      <Button onClick={() => { logout(); void login('synthetic-new-account','synthetic-only') }}>切换账号</Button>
    </Stack>
    <Typography variant="caption" data-testid="route">业务来源定位：{location.pathname}{location.search}</Typography>
    <Stack gap={1} sx={{my:1}}>
      <TextField label="人工进展草稿" value={progress} multiline onChange={e => setProgress(e.target.value)} />
      <TextField label="人工计划草稿" value={plan} multiline onChange={e => setPlan(e.target.value)} />
    </Stack>
    <Typography data-testid="applied">草稿采纳次数：{applied}</Typography>
    <Typography data-testid="busy">处理状态：{busy ? '处理中' : '空闲'}</Typography>
    {user && currentProject && <AINarrativePanel reportId={current.id} type={fixture.type} narrative={current.ai_narrative}
      disabled={!canEditReports} onBusyChange={setBusy}
      onApplySummary={text => {setProgress(text); setApplied(n => n+1)}}
      onApplyNextPlan={text => {setPlan(text); setApplied(n => n+1)}} />}
  </Box>
}
createRoot(document.getElementById('root')!).render(<React.StrictMode><ThemeProvider theme={theme}><CssBaseline /><BrowserRouter><AuthProvider><ProjectProvider><UIProvider><Workbench /></UIProvider></ProjectProvider></AuthProvider></BrowserRouter></ThemeProvider></React.StrictMode>)
`, 'utf8')

const projects = [
  { id: '11111111-1111-4111-8111-111111111111', name: '合成项目 A', code: 'NA', status: 'active' },
  { id: '22222222-2222-4222-8222-222222222222', name: '合成项目 B', code: 'NB', status: 'active' },
]
const ids = { a: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', b: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', new: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc' }
const sourceId = 'dddddddd-dddd-4ddd-8ddd-dddddddddddd'
const taskId = 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee'
const ledgerSha = 'b'.repeat(64)
const actor = { id: 'synthetic-narrative-manager', username: 'synthetic-manager', full_name: '合成经理 A', role: 'manager', project_ids: projects.map(p => p.id) }
const newUser = { ...actor, id: 'synthetic-narrative-new', username: 'synthetic-new', full_name: '合成新账号', project_ids: [projects[1].id] }
const measurementLabels = { task_target_quantity: '目标量', approved_net_quantity: '批准净量', priced_amount: '已计价金额', entries_without_price: '缺价范围' }
const periodLabels = { configured: '截点配置', period: '本期', cumulative: '累计' }
const measurementButton = row => `依据：${periodLabels[row.period]}${measurementLabels[row.role]}`
function measurementRefs(row) {
  const values = { net_quantity: row.value, target_quantity: row.value, amount: row.value, entries_without_price: row.role === 'entries_without_price' ? row.value : row.entries_without_price,
    unit: row.unit, currency: row.currency, source_kind: row.source_kind, work_task_id: row.work_task_id, work_task_name: row.object_name, process_name: row.object_name, metric_code: row.metric_code }
  return row.fact_ids.map(fact_id => ({ fact_id, source_kind: 'ledger_snapshot', source_id: ledgerSha, field: fact_id.split('#')[1], value: values[fact_id.split('.').at(-1)], source_sha256: ledgerSha }))
}
function measurement(role, id = ids.a, options = {}) {
  const { index = 0, ...measurementOptions } = options
  const period = options.period || (role === 'task_target_quantity' ? 'configured' : 'period')
  const field = role === 'task_target_quantity' ? `task_configuration.${taskId}.target_quantity` : role === 'approved_net_quantity' ? `${period}.actuals.0.net_quantity` : role === 'priced_amount' ? `${period}.amounts.${index}.amount` : `${period}.entries_without_price`
  const prefix = field.slice(0, field.lastIndexOf('.'))
  const fields = role === 'task_target_quantity' ? ['target_quantity', 'unit', 'process_name', 'metric_code'] : role === 'approved_net_quantity' ? ['net_quantity', 'unit', 'source_kind', 'work_task_id', 'work_task_name', 'metric_code'] : role === 'priced_amount' ? ['amount', 'currency', 'source_kind'] : ['entries_without_price']
  const objectPrefix = id === ids.b ? 'B项目：' : id === ids.new ? '新账号：' : ''
  const row = { measurement_id: `ledger_snapshot:${ledgerSha}#${field}`, role, period, project_id: id === ids.a ? projects[0].id : projects[1].id,
    workpoint_id: null, work_task_id: ['task_target_quantity', 'approved_net_quantity'].includes(role) ? taskId : null,
    object_name: ['task_target_quantity', 'approved_net_quantity'].includes(role) ? `${objectPrefix}2号桥桩基` : null,
    metric_code: role === 'entries_without_price' ? 'entry_count' : ['task_target_quantity', 'approved_net_quantity'].includes(role) ? 'quantity' : null,
    value: role === 'task_target_quantity' ? '100' : role === 'entries_without_price' ? '2' : '25', unit: role === 'entries_without_price' ? '条' : role === 'priced_amount' ? null : 'm3',
    currency: role === 'priced_amount' ? 'USD' : null, source_kind: role === 'task_target_quantity' || role === 'entries_without_price' ? null : 'synthetic',
    start_date: period === 'period' ? '2026-09-21' : null, as_of: '2026-10-01', fact_cutoff: '2026-10-01T20:00:00', entries_without_price: role === 'priced_amount' ? 2 : null,
    fact_ids: fields.map(key => `ledger_snapshot:${ledgerSha}#${prefix}.${key}`), ...measurementOptions }
  if(role === 'priced_amount') row.fact_ids.push(`ledger_snapshot:${ledgerSha}#${period}.entries_without_price`)
  return row
}
function rendered(row) {
  const period = periodLabels[row.period], unit = { m3: 'm³', m2: 'm²' }[row.unit] || row.unit || ''
  if(row.role === 'task_target_quantity') return `${row.object_name}〔任务 ${row.work_task_id}〕：截点任务配置目标量${row.value}${unit}（工程量，不是完成量或合同认证量）。`
  if(row.role === 'approved_net_quantity') return `${period}${row.object_name}〔任务 ${row.work_task_id}〕：合成测试记录批准净量${row.value}${unit}（工程量）。`
  if(row.role === 'priced_amount') return `${period}报告项目范围：合成测试记录已计价部分金额${row.value}${row.currency}。${period}报告全范围有${row.entries_without_price}条缺单价或币种记录，此数量不归属于单一任务、来源或币种。`
  return `${period}报告全范围缺单价或币种记录${row.value}条（不是单一任务或币种数量）。`
}
function narrative(id = ids.a, prefix = '', overrides = {}) {
  const quantity = measurement('approved_net_quantity', id, prefix === '最新核对：' ? { period: 'cumulative', value: '40' } : {})
  const target = measurement('task_target_quantity', id)
  const explanations = { risk: `${prefix}交接面尚待现场复核，需确认开始条件。`, plan: `${prefix}建议经理与后继责任人核对交接安排。` }
  const texts = { summary: rendered(quantity), risk: `待核判断：${explanations.risk}`, plan: `待确认措施：${explanations.plan}\n冻结依据：\n${rendered(target)}` }
  const qualitativeRef = { fact_id: `daily_log:${sourceId}#completion`, source_kind: 'daily_log', source_id: sourceId, field: 'completion', value: '现场人工记录：交接面待复核', source_sha256: 'a'.repeat(64) }
  return {
    summary: texts.summary, risks: [texts.risk], next_plan: texts.plan, model: '合成模型结果（非真实调用）', provider: 'synthetic', generated_at: '2026-10-01T20:00:00Z', daily_log_count: 1,
    claims: [
      { id: 'claim-summary', section: 'summary', kind: 'fact', text: texts.summary, explanation: '', measurements: [quantity], references: measurementRefs(quantity) },
      { id: 'claim-risk', section: 'risks', kind: 'proposal', text: texts.risk, explanation: explanations.risk, measurements: [], references: [qualitativeRef] },
      { id: 'claim-plan', section: 'next_plan', kind: 'proposal', text: texts.plan, explanation: explanations.plan, measurements: [target], references: measurementRefs(target) },
    ],
    grounding: { schema_version: 2, claim_rendering: 'frozen_facts_v2', quantitative_validation: 'passed', context_sha256: 'c'.repeat(64), ledger_sha256: ledgerSha, report_id: id, revision_number: 1, as_of: '2026-10-01', fact_cutoff: '2026-10-01T20:00:00', reference_validation: 'passed', status: 'current', can_apply: true, stale_reasons: [], source_verdict: 'intact', limits: ['建议采用前须人工判断'] },
    ...overrides,
  }
}
function legacyNarrative() {
  const current = narrative(), summary = '旧版建议：已完成100m²（历史原文必须保留）。'
  return { ...current, summary, claims: [{ id: 'legacy-summary', section: 'summary', kind: 'fact', text: summary, references: current.claims[0].references }],
    grounding: { ...current.grounding, schema_version: 1, claim_rendering: undefined, quantitative_validation: undefined } }
}
async function waitForSummary(page, n) {
  const row = n.claims?.find(claim => claim.section === 'summary')?.measurements?.[0]
  if(row) await page.getByRole('button', { name: measurementButton(row), exact: true }).first().waitFor()
  else await page.getByText(n.summary, { exact: true }).waitFor()
}
const deferred = () => { let release; const promise = new Promise(r => { release = r }); return { promise, release, used: false, delivered: false } }
async function until(condition, message, timeout = 10000) {
  const start = Date.now()
  while (!condition()) { assert.ok(Date.now() - start < timeout, message); await new Promise(r => setTimeout(r, 25)) }
}
const browser = await chromium.launch()
const results = []
const sessions = []
async function session(options = {}) {
  const context = await browser.newContext({ serviceWorkers: 'block', viewport: { width: options.mobile ? 390 : 1360, height: options.mobile ? 844 : 1000 } })
  const user = { ...actor, role: options.role || actor.role }
  const initial = options.initial || narrative()
  const fixture = { projects, newUser, type: options.type || 'weekly', reports: { a: { id: ids.a, ai_narrative: initial }, b: { id: ids.b, ai_narrative: narrative(ids.b, 'B项目：') }, new: { id: ids.new, ai_narrative: narrative(ids.new, '新账号：') } } }
  await context.addInitScript(({ fixture, user, origin }) => {
    if(location.origin !== origin) return
    window.__NARRATIVE_FIXTURE__ = fixture
    if(!sessionStorage.getItem('synthetic-narrative-initialized')) {
      localStorage.setItem('token', 'synthetic-narrative-token'); localStorage.setItem('user', JSON.stringify(user)); localStorage.setItem('currentProjectId', fixture.projects[0].id); sessionStorage.setItem('synthetic-narrative-initialized', '1')
    }
  }, { fixture, user, origin })
  const state = { api: [], unmatched: [], external: [], pageErrors: [], changedActor: false, reads: 0, generations: 0, closed: false }
  await context.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url()), method = request.method()
    if(url.origin !== origin) { state.external.push(url.origin); return route.abort() }
    if(!url.pathname.startsWith('/api/')) return route.continue()
    const path = url.pathname.replace(/^\/api\/v1/, '')
    state.api.push({ method, path })
    const reply = async (data, status = 200, message = 'synthetic narrative replay') => {
      try { await route.fulfill({ status, contentType: 'application/json', body: JSON.stringify({ code: status, message, data }) }) } catch { if(!state.closed) throw new Error('Synthetic route was unexpectedly unavailable') }
    }
    if(method === 'GET' && path === '/projects') return reply(state.changedActor ? [projects[1]] : projects)
    if(method === 'POST' && path === '/auth/login') { state.changedActor = true; return reply({ access_token: 'synthetic-narrative-new-token', user: newUser }) }
    const expectedPath = `/reports/${fixture.type}/${ids.a}`
    if(method === 'GET' && path === expectedPath) {
      state.reads++
      const latest = options.latest || initial
      if(options.readGate) { options.readGate.used = true; await options.readGate.promise }
      await reply({ id: ids.a, project_id: projects[0].id, status: 'draft', ai_narrative: latest }, options.readFail ? 503 : 200, options.readFail ? '合成来源核对读取失败' : undefined)
      if(options.readGate) options.readGate.delivered = true
      return
    }
    if(method === 'POST' && path === `${expectedPath}/ai-narrative`) {
      state.generations++
      if(options.generateGate) { options.generateGate.used = true; await options.generateGate.promise }
      await reply(options.generated || narrative(ids.a, '迟到旧项目：'), options.generateFail ? 503 : 200, options.generateFail ? '合成最新模型生成失败' : undefined)
      if(options.generateGate) options.generateGate.delivered = true
      return
    }
    state.unmatched.push({ method, path }); await route.abort()
  })
  const page = await context.newPage()
  page.on('pageerror', error => state.pageErrors.push(error.message))
  await page.goto(origin + runtimePath)
  await page.getByTestId('identity').filter({ hasText: '合成项目 A' }).waitFor()
  await waitForSummary(page, initial)
  const result = { context, page, state, options, fixture }
  sessions.push(result)
  return result
}
const progress = page => page.getByLabel('人工进展草稿', { exact: true })
const plan = page => page.getByLabel('人工计划草稿', { exact: true })
async function enabled(locator, expected) { assert.equal(await locator.isEnabled(), expected) }
async function applied(page, number) { await page.getByTestId('applied').filter({ hasText: `草稿采纳次数：${number}` }).waitFor() }
async function idle(page) { await page.getByTestId('busy').filter({ hasText: '空闲' }).waitFor() }
async function unchanged(page) {
  assert.equal(await progress(page).inputValue(), '人工进展：保持已确认正文')
  assert.equal(await plan(page).inputValue(), '人工计划：保持原安排')
  await applied(page, 0)
}
async function clean(s) {
  assert.deepEqual(s.state.unmatched, [], 'All API calls must be explicitly mocked')
  assert.deepEqual(s.state.external, [], 'No external request is permitted')
  assert.deepEqual(s.state.pageErrors, [], 'Actual component must have no runtime error')
  s.state.closed = true
  await s.context.close()
}
async function screenshot(page, name) {
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: resolve(output, name), fullPage: true, animations: 'disabled' })
}
async function test(name, execute) {
  const start = Date.now()
  try { await execute(); results.push({ name, passed: true, elapsed_ms: Date.now() - start }); console.log(`PASS ${name}`) }
  catch(error) { results.push({ name, passed: false, error: error.message, elapsed_ms: Date.now() - start }); console.log(`FAIL ${name}: ${error.message}`) }
}
try {
  await test('01 新版事实按对象期间口径展示，待核建议各一次，完整ID仅追溯可见', async () => {
    const s = await session(), { page } = s
    const current = narrative()
    assert.equal(await page.getByText(current.risks[0], { exact: true }).count(), 1)
    assert.equal(await page.getByText(`待确认措施：${current.claims[2].explanation}`, { exact: true }).count(), 1)
    assert.equal(await page.getByRole('button', { name: '依据：本期批准净量', exact: true }).count(), 1)
    assert.equal(await page.getByRole('button', { name: '依据：截点配置目标量', exact: true }).count(), 1)
    assert.equal(await page.getByText('25 m³', { exact: true }).count(), 1)
    assert.equal(await page.getByText('100 m³', { exact: true }).count(), 1)
    assert.equal((await page.locator('body').innerText()).includes(taskId), false)
    assert.equal((await page.locator('body').innerText()).includes('frozen_facts_v2'), false)
    const checks = [
      { name: '依据：本期批准净量', value: '25 m³', fact: current.claims[0].measurements[0].measurement_id, source: taskId, destination: `/project-control/ledger?view=tasks&focus_task_id=${taskId}`, typed: true },
      { name: '依据：完成情况', value: '现场人工记录：交接面待复核', fact: `daily_log:${sourceId}#completion`, source: sourceId, destination: `/daily-logs/${sourceId}` },
      { name: '依据：截点配置目标量', value: '100 m³', fact: current.claims[2].measurements[0].measurement_id, source: taskId, destination: `/project-control/ledger?view=tasks&focus_task_id=${taskId}`, typed: true },
    ]
    for(const check of checks) {
      await page.getByRole('button', { name: check.name, exact: true }).click()
      const dialog = page.getByRole('dialog')
      await dialog.getByText(check.value, { exact: true }).waitFor()
      await dialog.getByRole('button', { name: '查看追溯信息' }).click()
      await dialog.getByText(check.fact, { exact: false }).first().waitFor()
      assert.ok((await dialog.innerText()).includes(check.fact))
      assert.ok((await dialog.innerText()).includes(check.source))
      if(check.typed) { assert.ok((await dialog.innerText()).includes('施工截至：2026-10-01')); assert.ok((await dialog.innerText()).includes('已知事实截至：2026-10-01T20:00:00')) }
      await dialog.getByRole('button', { name: check.typed ? '核对当前施工任务' : '核对当前日报', exact: true }).click()
      await page.getByTestId('route').filter({ hasText: check.destination }).waitFor()
      if (check.typed) {
        const query = new URL(page.url()).searchParams
        assert.equal(query.get('project_id'), projects[0].id)
        assert.equal(query.get('as_of'), '2026-10-01')
        assert.equal(query.get('fact_cutoff'), '2026-10-01T20:00:00')
      }
    }
    await screenshot(page, 'claims-desktop.png'); await clean(s)
  })
  await test('02 v1自报passed/current仍保留原文且禁采纳，缺门槛与失效来源同样阻断', async () => {
    const initial = narrative()
    const variants = [
      legacyNarrative(),
      { ...initial, claims: undefined, grounding: undefined },
      { ...initial, grounding: { ...initial.grounding, quantitative_validation: undefined } },
      { ...initial, grounding: { ...initial.grounding, quantitative_validation: 'failed' } },
      { ...initial, grounding: { ...initial.grounding, claim_rendering: 'model_text' } },
      { ...initial, grounding: { ...initial.grounding, source_verdict: 'changed', can_apply: false, stale_reasons: ['冻结来源已改变'] } },
      { ...initial, grounding: { ...initial.grounding, status: 'stale', can_apply: false, stale_reasons: ['报告版本已过期'] } },
    ]
    for(const n of variants) {
      const s = await session({ initial: n }), { page } = s
      await page.getByText(/此版本只供历史查看/).waitFor()
      await enabled(page.getByRole('button', { name: '采纳到进展草稿' }), false)
      await enabled(page.getByRole('button', { name: '采纳到计划草稿' }), false)
      await unchanged(page); assert.equal(s.state.reads, 0); await clean(s)
    }
  })
  await test('03 周报采纳先GET最新同hash报告，再只写人工草稿，不保存提交', async () => {
    const gate = deferred(), latest = narrative(ids.a, '最新核对：')
    const s = await session({ readGate: gate, latest }), { page } = s
    await page.getByRole('button', { name: '采纳到进展草稿' }).click()
    await until(() => gate.used, 'Adoption must request the latest report')
    await unchanged(page)
    await enabled(page.getByRole('button', { name: '采纳到计划草稿' }), false)
    gate.release(); await applied(page, 1); await idle(page)
    assert.equal(await progress(page).inputValue(), latest.summary)
    await page.getByRole('button', { name: '采纳到计划草稿' }).click()
    await applied(page, 2); assert.equal(await plan(page).inputValue(), latest.next_plan)
    assert.equal(s.state.reads, 2)
    assert.ok(s.state.api.filter(e => e.path.startsWith('/reports/')).every(e => e.method === 'GET'))
    await screenshot(page, 'adopted-drafts.png'); await clean(s)
  })
  await test('04 月报采纳使用最新月报GET并保留相同依据门禁', async () => {
    const s = await session({ type: 'monthly' }), { page } = s
    await page.getByRole('button', { name: '采纳到进展草稿' }).click(); await applied(page, 1)
    await page.getByRole('button', { name: '采纳到计划草稿' }).click(); await applied(page, 2)
    assert.equal(s.state.reads, 2)
    assert.ok(s.state.api.some(e => e.path === `/reports/monthly/${ids.a}`))
    await clean(s)
  })
  await test('05 最新hash不一致、report不一致、changed或读取失败都保留人工正文', async () => {
    const n = narrative()
    for(const options of [
      { latest: { ...n, grounding: { ...n.grounding, context_sha256: 'd'.repeat(64) } } },
      { latest: { ...n, grounding: { ...n.grounding, report_id: ids.b } } },
      { latest: { ...n, grounding: { ...n.grounding, source_verdict: 'changed' } } },
      { latest: legacyNarrative() },
      { latest: { ...n, grounding: { ...n.grounding, quantitative_validation: 'failed' } } },
      { readFail: true },
    ]) {
      const s = await session(options), { page } = s
      await progress(page).fill('已人工核定进展，失败必须保留')
      await plan(page).fill('人工计划原文，失败必须保留')
      await page.getByRole('button', { name: '采纳到进展草稿' }).click()
      await page.getByRole('alert').filter({ hasText: /报告依据已变化|合成来源核对读取失败/ }).waitFor()
      await idle(page)
      assert.equal(await progress(page).inputValue(), '已人工核定进展，失败必须保留')
      assert.equal(await plan(page).inputValue(), '人工计划原文，失败必须保留')
      await applied(page, 0)
      await enabled(page.getByRole('button', { name: '采纳到进展草稿' }), false)
      await enabled(page.getByRole('button', { name: '采纳到计划草稿' }), false)
      await clean(s)
    }
  })
  await test('06 最新模型生成失败显示错误，旧建议不能默默继续采纳', async () => {
    const s = await session({ generateFail: true }), { page } = s
    await page.getByRole('button', { name: '重新生成' }).click()
    await page.getByRole('alert').filter({ hasText: '合成最新模型生成失败' }).waitFor()
    await idle(page); await unchanged(page)
    await waitForSummary(page, narrative())
    await enabled(page.getByRole('button', { name: '采纳到进展草稿' }), false)
    await enabled(page.getByRole('button', { name: '采纳到计划草稿' }), false)
    assert.equal(s.state.generations, 1); assert.equal(s.state.reads, 0)
    await screenshot(page, 'generation-failure.png'); await clean(s)
  })
  await test('07 资料员和技术员依真实canEditReports不能生成或采纳', async () => {
    for(const role of ['documenter', 'technician']) {
      const s = await session({ role }), { page } = s
      for(const name of ['重新生成', '采纳到进展草稿', '采纳到计划草稿']) await enabled(page.getByRole('button', { name }), false)
      await page.getByRole('button', { name: '依据：本期批准净量' }).click()
      await page.getByRole('dialog').getByText('25 m³', { exact: true }).waitFor()
      await page.getByRole('button', { name: '返回建议' }).click()
      await unchanged(page); assert.equal(s.state.generations, 0); assert.equal(s.state.reads, 0)
      await clean(s)
    }
  })
  await test('08 项目/账号切换挡住迟到GET采纳与迟到生成回包', async () => {
    for(const operation of ['read', 'generate']) for(const scope of ['project', 'account']) {
      const gate = deferred(), s = await session(operation === 'read' ? { readGate: gate } : { generateGate: gate }), { page } = s
      await page.getByRole('button', { name: operation === 'read' ? '采纳到进展草稿' : '重新生成' }).click()
      await until(() => gate.used, 'Delayed request must be in flight before scope changes')
      await page.getByRole('button', { name: scope === 'project' ? '切换到项目 B' : '切换账号', exact: true }).click()
      await page.getByTestId('identity').filter({ hasText: scope === 'project' ? '合成项目 B' : '合成新账号' }).waitFor()
      const expected = scope === 'project' ? narrative(ids.b, 'B项目：') : narrative(ids.new, '新账号：')
      const expectedName = expected.claims[0].measurements[0].object_name
      await page.getByText(expectedName, { exact: true }).first().waitFor()
      gate.release(); await until(() => gate.delivered, 'Delayed synthetic response must actually arrive')
      // A subsequent frame is enough to let the actual promise continuation/render run.
      await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
      await page.getByText(expectedName, { exact: true }).first().waitFor()
      assert.equal(await page.getByText(narrative().claims[0].measurements[0].object_name, { exact: true }).count(), 0)
      assert.equal((await page.locator('body').innerText()).includes('迟到旧项目：'), false)
      await unchanged(page); await idle(page); await clean(s)
    }
  })
  await test('09 390px建议及字段出处对话无横向溢出', async () => {
    const s = await session({ mobile: true }), { page } = s
    const width = () => page.evaluate(() => ({ viewport: innerWidth, page: document.documentElement.scrollWidth }))
    let measurement = await width(); assert.ok(measurement.page <= measurement.viewport + 1, JSON.stringify(measurement))
    await screenshot(page, 'claims-mobile-390.png')
    await page.getByRole('button', { name: '依据：完成情况' }).click()
    await page.getByRole('dialog').getByText('现场人工记录：交接面待复核', { exact: true }).waitFor()
    await page.getByRole('button', { name: '查看追溯信息' }).click()
    measurement = await width(); assert.ok(measurement.page <= measurement.viewport + 1, JSON.stringify(measurement))
    const box = await page.getByRole('dialog').boundingBox(); assert.ok(box.x >= 0 && box.x + box.width <= 391)
    await screenshot(page, 'source-mobile-390.png'); await clean(s)
  })
  await test('10 USD和NGN各自陈列，金额为报告范围且缺价不归单一任务币种', async () => {
    const n = narrative(), usd = measurement('priced_amount'), ngn = measurement('priced_amount', ids.a, { index: 1, value: '5', currency: 'NGN' })
    const summary = [rendered(usd), rendered(ngn)].join('\n')
    const initial = { ...n, summary, claims: [{ id: 'claim-summary', section: 'summary', kind: 'fact', text: summary, explanation: '', measurements: [usd, ngn], references: [...measurementRefs(usd), ...measurementRefs(ngn)].filter((row, index, rows) => rows.findIndex(other => other.fact_id === row.fact_id) === index) }, ...n.claims.slice(1)] }
    const s = await session({ initial }), { page } = s
    assert.equal(await page.getByRole('button', { name: '依据：本期已计价金额', exact: true }).count(), 2)
    await page.getByText('25 USD', { exact: true }).waitFor(); await page.getByText('5 NGN', { exact: true }).waitFor()
    assert.equal(await page.getByText('当前报告项目范围', { exact: true }).count(), 2)
    assert.equal(await page.getByText('本期报告全范围缺价 2 条；各币种仅列已计价金额，不代表支付或结算。', { exact: true }).count(), 1)
    assert.equal((await page.locator('body').innerText()).includes('30 USD'), false)
    const buttons = page.getByRole('button', { name: '依据：本期已计价金额', exact: true })
    for(const [index, row] of [usd, ngn].entries()) {
      await buttons.nth(index).click()
      const dialog = page.getByRole('dialog')
      await dialog.getByText(`${row.value} ${row.currency}`, { exact: true }).waitFor()
      assert.ok((await dialog.innerText()).includes('此缺口不归属于单一任务、来源或币种'))
      await dialog.getByRole('button', { name: '查看追溯信息' }).click()
      await dialog.getByText('施工任务：不归属于单一任务', { exact: false }).first().waitFor()
      assert.ok((await dialog.innerText()).includes('施工任务：不归属于单一任务'))
      await dialog.getByRole('button', { name: '返回建议' }).click()
    }
    await screenshot(page, 'currencies-separated.png'); await clean(s)
  })
  await test('11 合法负净量和净零保持原值，不改为正数或待核', async () => {
    for(const value of ['-2.50', '0']) {
      const n = narrative(), row = measurement('approved_net_quantity', ids.a, { value }), summary = rendered(row)
      const initial = { ...n, summary, claims: [{ ...n.claims[0], text: summary, measurements: [row], references: measurementRefs(row) }, ...n.claims.slice(1)] }
      const s = await session({ initial }), { page } = s
      await page.getByText(`${value} m³`, { exact: true }).waitFor()
      await enabled(page.getByRole('button', { name: '采纳到进展草稿' }), true)
      await page.getByRole('button', { name: '采纳到进展草稿' }).click(); await applied(page, 1)
      assert.equal(await progress(page).inputValue(), summary)
      await clean(s)
    }
  })
  await test('12 生成接口返回v1旧建议时只展示历史原文，不能重新启用采纳', async () => {
    const old = legacyNarrative(), s = await session({ generated: old }), { page } = s
    await progress(page).fill('人工进展保留，旧模型响应不得覆盖')
    await plan(page).fill('人工计划保留，旧模型响应不得覆盖')
    await page.getByRole('button', { name: '重新生成' }).click()
    await page.getByText(old.summary, { exact: true }).waitFor()
    await page.getByRole('alert').filter({ hasText: '此版本只供历史查看' }).waitFor()
    await idle(page)
    await enabled(page.getByRole('button', { name: '采纳到进展草稿' }), false)
    await enabled(page.getByRole('button', { name: '采纳到计划草稿' }), false)
    assert.equal(await progress(page).inputValue(), '人工进展保留，旧模型响应不得覆盖')
    assert.equal(await plan(page).inputValue(), '人工计划保留，旧模型响应不得覆盖')
    await applied(page, 0); assert.equal(s.state.generations, 1); assert.equal(s.state.reads, 0)
    await clean(s)
  })
} finally {
  for(const s of sessions) if(!s.state.closed) { s.state.closed = true; s.options.readGate?.release(); s.options.generateGate?.release(); await s.context.close() }
  await browser.close()
  const passed = results.filter(r => r.passed).length
  const summary = { evidence_scope: 'Actual AINarrativePanel and NarrativeClaimSources with actual AuthProvider/ProjectProvider/useAuth/BrowserRouter/theme; isolated component harness, not full App or real model invocation', origin, passed, failed: results.length - passed, case_groups: results.length, results, network: { all_api_explicitly_mocked: true, unmatched_api: sessions.flatMap(s => s.state.unmatched), external_requests: sessions.flatMap(s => s.state.external) }, output }
  await writeFile(resolve(output, 'summary.json'), JSON.stringify(summary, null, 2), 'utf8')
  for (const file of ['index.html', 'harness.tsx']) await rename(resolve(runtimeOutput, file), resolve(output, file))
  await rmdir(runtimeOutput)
  console.log(JSON.stringify({ passed, failed: summary.failed, output }))
  if(summary.failed || summary.network.unmatched_api.length || summary.network.external_requests.length) process.exitCode = 1
}
