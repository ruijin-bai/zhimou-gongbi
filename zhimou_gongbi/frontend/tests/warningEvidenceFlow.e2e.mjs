import { chromium } from 'playwright'
import assert from 'node:assert/strict'

// All business requests are fulfilled here; unexpected writes fail the test.
const base = process.env.ZHIMOU_REGRESSION_BASE_URL || 'http://localhost:3000'
const browser = await chromium.launch()
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, serviceWorkers: 'block' })
const project = { id: 'a1000000-0000-4000-8000-000000000001', name: '合成预警项目', code: 'TEST' }
const task = 'b1000000-0000-4000-8000-000000000001', batch = 'c1000000-0000-4000-8000-000000000001'
const warning = { id: 'warn-a', project_id: project.id, title: '合成偏差待核查', status: 'open', version: 1, round: 1,
  rule_code: 'lag', rule_version: 'v1', plan_version: batch, as_of: '2026-10-01', fact_cutoff: '2026-10-01T12:30:00.123456Z',
  severity: 'warning', evidence_sufficient: true, evidence_label: '证据充分', events: [], owner_id: null, due_date: null,
  evidence_refs: { import_id: batch, p6_task_id: task, risk_context: { evidence_refs: { work_task_ids: [task] } } } }
const reads = [], errors = []
page.on('pageerror', e => errors.push(e.message))
await page.addInitScript(() => { localStorage.setItem('token', 'synthetic-warning-test'); localStorage.setItem('user', JSON.stringify({ id: 'actor', role: 'admin', full_name: '合成核查员' })) })
await page.route(url => url.pathname.startsWith('/api/'), async route => {
  const req = route.request(), url = new URL(req.url()), path = url.pathname.replace('/api/v1', '')
  assert.equal(req.method(), 'GET', `Unexpected business write: ${path}`)
  reads.push(url)
  let data = {}
  if (path === '/projects') data = [project]
  else if (path === '/warnings') data = { items: [warning], total: 1, counts: { open: 1 } }
  else if (path === '/warnings/warn-a') data = warning
  else if (path === '/warnings/outbox/pending') data = { items: [], pending: 0 }
  else if (path === '/issues/owners' || path === '/issues') data = []
  else if (path === '/ledger/task-center') data = { project_id: project.id, as_of: warning.as_of, fact_cutoff: warning.fact_cutoff, items: [], notes: [], summary: { task_count: 0, without_actual: 0, without_evidence: 0, with_todos: 0 } }
  await route.fulfill({ json: { code: 200, message: 'synthetic', data } })
})
try {
  await page.goto(`${base}/project-control/warnings`)
  await page.getByRole('button', { name: '查看办理', exact: true }).click()
  await Promise.all([page.waitForResponse(r => r.url().includes('/ledger/task-center')), page.getByRole('button', { name: '查看实绩与证据', exact: true }).click()])
  await page.waitForURL('**/project-control/ledger?**')
  const params = new URL(page.url()).searchParams
  assert.equal(params.get('fact_cutoff'), warning.fact_cutoff)
  assert.equal(params.get('as_of'), warning.as_of)
  assert.deepEqual(params.getAll('work_task_id'), [task])
  const back = new URL(params.get('from'), 'http://localhost:3000')
  assert.equal(back.searchParams.get('warning_id'), warning.id)
  assert.equal(back.searchParams.get('project_id'), project.id)
  const ledgerRead = reads.find(r => r.pathname.endsWith('/ledger/task-center'))
  assert.equal(ledgerRead.searchParams.get('fact_cutoff'), warning.fact_cutoff)
  assert.deepEqual(ledgerRead.searchParams.getAll('work_task_id'), [task])
  await page.getByRole('button', { name: '← 返回来源工作区', exact: true }).first().click()
  await page.getByRole('dialog', { name: '预警详情', exact: true }).waitFor()
  await page.getByText(warning.title, { exact: true }).last().waitFor()

  warning.fact_cutoff = null
  await page.getByRole('button', { name: '刷新最新版本', exact: true }).click()
  await page.getByText(/原计划版本、任务或统计截点缺失/).waitFor()
  assert.equal(await page.getByRole('button', { name: '查看实绩与证据', exact: true }).isDisabled(), true)
  assert.equal(await page.getByRole('button', { name: '查看关键节点研判与处置方案', exact: true }).isDisabled(), true)

  for (const path of ['/project-control/warnings?project_id=foreign&warning_id=warn-a', '/project-control/plan/p6?project_id=foreign&import_id=' + batch]) {
    const start = reads.length
    await page.goto(base + path)
    await page.getByText(/属于另一项目，请先切回对应项目/).waitFor()
    assert.equal(reads.slice(start).some(r => /\/(warnings|p6)(\/|$)/.test(r.pathname) && r.pathname !== '/api/v1/warnings/inbox/messages'), false, reads.slice(start).map(r => r.pathname).join(','))
  }
  assert.deepEqual(errors, [])
  console.log('PASS warning -> fixed task/cutoffs -> same warning; incomplete context blocked; cross-project warning and plan reads blocked; GET-only')
} finally { await browser.close() }
