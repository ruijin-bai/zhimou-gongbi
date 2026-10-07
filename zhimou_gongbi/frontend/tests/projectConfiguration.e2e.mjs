/** Isolated frontend contract checks; backend authorization is exercised separately. */
import assert from 'node:assert/strict'
import { chromium } from 'playwright'
const browser = await chromium.launch(), base = process.env.ZHIMOU_REGRESSION_BASE_URL || 'http://localhost:3000'
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
const rows = { progress: [], approval: [], template: [] }, errors = [], writes = []
let unavailable = false
await page.addInitScript(() => {
  localStorage.setItem('token', 'synthetic-configuration-only')
  localStorage.setItem('user', JSON.stringify({ id: 'author', role: 'manager', full_name: '合成配置编制人' }))
})
page.on('pageerror', e => errors.push(e.message))
await page.route(url => url.pathname.startsWith('/api/'), async route => {
  const req = route.request(), path = new URL(req.url()).pathname.replace('/api/v1', '')
  const reply = data => route.fulfill({ json: { code: 200, data } })
  if (path === '/projects') return reply([{ id: 'project-a', name: '合成配置项目', code: 'CFG' }])
  if (path === '/workpoints') return reply([])
  if (path.startsWith('/project-configuration/eligible-approvers/')) return reply([{ id: 'reviewer', name: '合成独立审批人' }])
  if (path.startsWith('/project-configuration/')) {
    if (unavailable) return route.fulfill({ status: 503, json: { message: 'synthetic unavailable' } })
    if (path.endsWith('/transition')) {
      const body = req.postDataJSON(), row = Object.values(rows).flat().find(r => path.includes(r.id))
      assert.equal(row.version, body.expected_version)
      row.version++; row.status = 'submitted'; row.events.push({ action: 'submit', at: '2026-10-07' })
      writes.push({ path, action: body.action }); return reply(row)
    }
    const kind = path.split('/').at(-1)
    if (req.method() === 'GET') return reply({ active: { id: null, version: null, payload: null }, changes: rows[kind], total: rows[kind].length })
    const body = req.postDataJSON()
    const row = { id: kind + '-synthetic-change', version: 1, author_id: 'author', status: 'draft', payload: body.payload, events: [{ action: 'create', note: body.note, at: '2026-10-07' }], baseline: { id: null, version: null, status: 'initial' }, diff: Object.fromEntries(Object.entries(body.payload).map(([k,v]) => [k,{before:null,after:v}])), current_diff: {} }
    rows[kind].push(row); writes.push({ path, payload: body.payload }); return reply(row)
  }
  return route.fulfill({ status: 404, json: { message: 'synthetic unmapped' } })
})
try {
  await page.goto(base + '/settings/project?mode=demo')
  for (const [kind, title] of [['progress', '进度与预警规则'], ['approval', '权限与审批'], ['template', '模板与推广']]) {
    await page.getByRole('button', { name: title, exact: true }).click()
    await page.getByRole('button', { name: '正式配置与独立审批', exact: true }).click()
    await page.getByRole('heading', { name: '正式' + title, exact: true }).waitFor()
    const drawer = page.locator('.MuiDrawer-paper')
    await drawer.getByText('当前配置：沿用既有系统规则', { exact: true }).waitFor()
    if (kind === 'progress') await drawer.getByLabel('进度落后阈值（百分点，超过触发）', { exact: true }).fill('7')
    if (kind === 'approval') await drawer.getByLabel('合成独立审批人', { exact: true }).check()
    if (kind === 'template') await drawer.getByLabel('正式模板名称', { exact: true }).fill('合成正式模板')
    await drawer.getByLabel('变更原因／审批意见（驳回必填）', { exact: true }).fill('合成审批验证')
    await drawer.getByRole('button', { name: '保存服务端配置草稿', exact: true }).click()
    await drawer.getByText('草稿 · 修订1 · 我编制', { exact: true }).waitFor()
    await drawer.getByText(/原基线差异：.*首次配置修订/).waitFor()
    await drawer.getByText(/与当前生效版本差异：无字段变化/).waitFor()
    assert.equal(await drawer.getByRole('button', { name: '批准并生效', exact: true }).count(), 0)
    await drawer.getByRole('button', { name: '提交独立审批', exact: true }).click()
    await drawer.getByText('待独立审批 · 修订2 · 我编制', { exact: true }).waitFor()
    await page.getByRole('button', { name: '关闭正式配置', exact: true }).click()
  }
  assert.equal(writes.length, 6)
  assert.equal(writes[0].payload.percent_gap_pp, 7)
  assert.deepEqual(writes[2].payload.daily_approver_ids, ['reviewer'])
  assert.equal(writes[4].payload.sections[0].key, 'process')
  unavailable = true
  await page.getByRole('button', { name: '正式配置与独立审批', exact: true }).click()
  await page.getByText('正式配置服务未就绪或无权限，保存与审批禁用。', { exact: true }).waitFor()
  assert.ok(await page.getByRole('button', { name: '保存服务端配置草稿', exact: true }).isDisabled())
  assert.deepEqual(errors, [])
  console.log('PASS: three formal configuration entries, server draft/submit, no self-approval, failure disables writes')
} finally { await browser.close() }
