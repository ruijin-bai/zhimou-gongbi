/** M06/M09 real UI; all API and external traffic intercepted, synthetic only. */
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { chromium } from 'playwright'

const base = process.env.REPORT_UI_BASE || 'http://127.0.0.1:3934', origin = new URL(base).origin
const browser = await chromium.launch()
const project = { id: 'report-project-a', name: '报告合成项目 A', code: 'RA', status: 'active', is_active: true }
const projectB = { ...project, id: 'report-project-b', name: '报告合成项目 B', code: 'RB' }
const actor = { id: 'report-admin-a', username: 'admin-a', full_name: '合成报告管理人 A', role: 'admin' }
const actorB = { ...actor, id: 'report-admin-b', username: 'admin-b', full_name: '合成报告管理人 B' }
const wp = { id: 'report-wp-a', project_id: project.id, name: '合成填筑部位', code: 'WA', node_type: 'subdivision', children: [] }
const corrections = [{ id: 'report-reversal', original_entry_id: 'report-actual', released_at: '2026-10-01T10:00:00', reason: '合成复核更正为8' }, { id: 'report-replacement', original_entry_id: 'report-actual', released_at: '2026-10-01T10:00:00', reason: '合成复核更正为8' }]
function snapshot(quantity = 10, corrected = false) {
  const stats = { actuals: [{ work_task_id: 'report-task', work_task_name: '合成填筑任务', metric_code: 'quantity', unit: 'm³', source_kind: 'synthetic', net_quantity: String(quantity), entry_count: corrected ? 3 : 1 }], amounts: [{ currency: 'USD', source_kind: 'synthetic', amount: String(quantity * 4) }], entry_count: corrected ? 3 : 1, entries_without_price: 0, total_amount: String(quantity * 4), approved_logs_without_ledger: [{ id: 'legacy-log', source_kind: 'legacy_unknown', reason: 'task_unbound' }] }
  return { metric_version: 'report-ledger-v2', basis: 'actual_entries', scope: { project_id: project.id, workpoint_id: null, start_date: '2026-09-21', as_of: '2026-09-27', fact_cutoff: corrected ? '2026-10-01T11:00:00' : '2026-09-28T00:00:00' }, period: stats, cumulative: structuredClone(stats), previous_period: { ...structuredClone(stats), actuals: [], amounts: [], entry_count: 0 }, content_sha256: 'a'.repeat(64), resource_basis: '已批准日报人天/文字；不把未批准量计入账本。', records: ['report-actual', ...(corrected ? corrections.map(i => i.id) : [])].map(id => ({ source_kind: 'actual_entry', source_id: id, content_sha256: 'b'.repeat(64), data: { quantity: id === 'report-reversal' ? '-10' : String(quantity), unit_price: '4', currency: 'USD', pricing_basis: { source: 'synthetic-price', price_basis: '合成价依据' }, released_at: '2026-09-23', occurrence_date: '2026-09-22' } })), p6: { import: { id: 'report-import', file_name: '合成计划.xer', sha256: 'c'.repeat(64) }, items: [{ p6_task_id: 'report-p6', task_code: 'P6-01', task_name: '合成P6作业', quantity_unit: 'm³', planned_quantity: '50', actual_quantity: String(quantity / 2), actual_percent: quantity, planned_percent: null, mappings: [{ work_task_id: 'report-task', allocation_ratio: 0.5 }], amounts: [{ currency: 'USD', source_kind: 'synthetic', amount: String(quantity * 2) }], note: '日期线性百分比仅为参考；计划曲线偏差与完工预测未知。' }] }, limits: ['批准实绩不等于计量认证。'], ...(corrected ? { correction: { original_entry_id: 'report-actual', correction_entry_ids: corrections.map(i => i.id), actor_id: actor.id, reason: '合成更正' } } : {}) }
}
function report(overrides = {}) {
  return { id: 'report-v1', project_id: project.id, week_start: '2026-09-21', week_end: '2026-09-27', workpoint_id: null, progress: '原版本人工文字10', personnel_summary: '4 人天', machinery_summary: '', materials_summary: '', issues_summary: '', next_week_plan: '', revision_number: 1, revision_of_id: null, status: 'submitted', version: 1, total_quantity: 10, total_output_value: 40, ledger_snapshot: snapshot(), metric_version: 'report-ledger-v2', evidence: { records_count: 1, total_images: 0, workpoint_count: 1, items: [] }, ...overrides }
}
const draft = () => report({ id: 'report-v2', status: 'draft', revision_number: 2, revision_of_id: 'report-v1', progress: '自动修订人工文字8', ledger_snapshot: snapshot(8, true), total_quantity: 8, total_output_value: 32 })
const fresh = () => report({ id: 'report-draft', status: 'draft', progress: '新草稿原人工文字' })
const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r }); return { promise, resolve } }
const cases = []
// Small valid stored ZIP containing the synthetic manifest, not an actual export.
function manifestZip() {
  const name = Buffer.from('manifest.json'), data = Buffer.from(JSON.stringify({ synthetic: true, report_id: 'report-v1', sources: [], missing: [] }))
  let crc = 0xffffffff
  for (const byte of data) { crc ^= byte; for (let n = 0; n < 8; n++) crc = (crc >>> 1) ^ ((crc & 1) ? 0xedb88320 : 0) }
  crc = (crc ^ 0xffffffff) >>> 0
  const header = Buffer.alloc(30); header.writeUInt32LE(0x04034b50); header.writeUInt16LE(20, 4); header.writeUInt32LE(crc, 14); header.writeUInt32LE(data.length, 18); header.writeUInt32LE(data.length, 22); header.writeUInt16LE(name.length, 26)
  const directory = Buffer.alloc(46); directory.writeUInt32LE(0x02014b50); directory.writeUInt16LE(20, 4); directory.writeUInt16LE(20, 6); directory.writeUInt32LE(crc, 16); directory.writeUInt32LE(data.length, 20); directory.writeUInt32LE(data.length, 24); directory.writeUInt16LE(name.length, 28)
  const end = Buffer.alloc(22); end.writeUInt32LE(0x06054b50); end.writeUInt16LE(1, 8); end.writeUInt16LE(1, 10); end.writeUInt32LE(directory.length + name.length, 12); end.writeUInt32LE(header.length + name.length + data.length, 16)
  return Buffer.concat([header, name, data, directory, name, end])
}
const zip = manifestZip()
async function session(options = {}) {
  const user = { ...actor, ...(options.user || {}) }
  const context = await browser.newContext({ viewport: options.mobile ? { width: 390, height: 844 } : { width: 1440, height: 960 }, timezoneId: 'Africa/Lagos', serviceWorkers: 'block', acceptDownloads: true })
  await context.addInitScript(({ user, project }) => {
    if (!localStorage.getItem('synthetic-report-started')) {
      localStorage.setItem('token', `synthetic-${user.id}`); localStorage.setItem('user', JSON.stringify(user)); localStorage.setItem('currentProjectId', project.id); localStorage.setItem('synthetic-report-started', 'yes')
    }
  }, { user, project })
  const state = { reports: structuredClone(options.reports || [report(), draft()]), reads: [], writes: [], errors: [], external: [], serial: 2, user, failSave: !!options.failSave, failSubmit: !!options.failSubmit }
  await context.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url()), path = url.pathname.replace('/api/v1', ''), method = req.method()
    if (url.origin !== origin) { state.external.push(url.origin); return route.abort() }
    if (!url.pathname.startsWith('/api/')) return route.continue()
    if (method === 'GET') state.reads.push({ path, query: url.search, auth: req.headers().authorization })
    else state.writes.push({ path, method, body: req.postData() ? req.postDataJSON() : null })
    const reply = data => route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, message: 'synthetic', data }) })
    const fail = message => route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ code: 503, message }) })
    if (path === '/projects') return reply([project, projectB])
    if (path === '/auth/login') { state.user = actorB; return reply({ access_token: `synthetic-${actorB.id}`, user: actorB }) }
    if (path === '/workpoints' || path === '/workpoints/tree') return reply([wp])
    if (path === '/notifications') return reply({ items: [], total: 0, unread_count: 0 })
    if (path === '/export/report-package' || /^\/export\/(weekly|monthly)\//.test(path)) {
      if (options.downloadGate) await options.downloadGate.promise
      if (options.failDownload) return fail('合成下载失败')
      return route.fulfill({ contentType: 'application/zip', body: zip, headers: { 'Content-Disposition': 'attachment; filename="synthetic.zip"' } })
    }
    if (/^\/reports\/(weekly|monthly)$/.test(path)) {
      const pid = url.searchParams.get('project_id') || project.id
      if (options.listGate && pid === project.id && state.user.id === actor.id) await options.listGate.promise
      return reply(state.reports.filter(r => r.project_id === pid))
    }
    if (/^\/reports\/(weekly|monthly)\/generate$/.test(path)) {
      const body = req.postDataJSON(), existing = state.reports.filter(r => r.project_id === body.project_id).sort((a, b) => b.revision_number - a.revision_number)[0]
      const updated = report({ ...existing, id: `report-regenerated-${++state.serial}`, progress: '显式重算后人工文字8', ledger_snapshot: snapshot(8, true), total_quantity: 8, total_output_value: 32 })
      state.reports = state.reports.filter(r => r.id !== existing.id); state.reports.push(updated); return reply(updated)
    }
    const match = path.match(/^\/reports\/(weekly|monthly)\/([^/]+)(?:\/(.+))?$/)
    if (match) {
      const [, kind, id, action] = match, row = state.reports.find(r => r.id === id)
      if (action === 'correction-impact') {
        if (options.impactGate && id === 'report-v1') await options.impactGate.promise
        if (options.failImpact) return fail('合成影响查询失败')
        const covered = corrections.every(c => row?.ledger_snapshot?.records.some(r => r.source_id === c.id))
        return reply({ report_id: id, report_kind: kind, affected: !!options.affected && !covered, corrections: options.affected && !covered ? corrections : [], note: '旧件保留' })
      }
      if (action === 'integrity') return reply({ report_id: id, report_kind: kind, verdict: options.integrity || 'intact', total_sources: 4, intact: options.integrity ? 3 : 4, changed: options.integrity === 'changed' ? [{ source_id: 'report-actual', reason: '合成价依据变化' }] : [], unverifiable: options.integrity === 'unverifiable' ? [{ source_id: 'report-image', reason: '合成原件缺失' }] : [], limits: ['记录与字节一致不等于真实性认证。'] })
      if (action === 'sources') {
        const initialActor = req.headers().authorization === `Bearer synthetic-${actor.id}`
        if (options.sourceGate && id === 'report-v1' && initialActor) await options.sourceGate.promise
        return reply({ report_id: id, report_kind: kind, frozen: true, source_state: 'captured', note: null, items: ['actual_entry', 'p6_import', 'task_plan_mapping', 'image'].map((source_kind, i) => ({ source_kind, source_id: `source-${id}-${i}`, source_version: 1, content_sha256: 'd'.repeat(64), captured_at: '2026-09-23T00:00:00', note: JSON.stringify({ snapshot: { project_id: row?.project_id, title: initialActor ? `冻结${id}` : '新账号冻结记录', quantity: '10', unit_price: '4', currency: 'USD', pricing_basis: { price_basis: '完整冻结合成价依据' } }, snapshot_sha256: 'e'.repeat(64) }), link: '' })) })
      }
      if (action === 'revisions') {
        const copy = report({ ...structuredClone(row), id: `report-manual-${++state.serial}`, revision_number: row.revision_number + 1, revision_of_id: row.id, status: 'draft', revision_reason: req.postDataJSON().reason }); state.reports.push(copy); return reply(copy)
      }
      if (action === 'submit') { if (state.failSubmit) return fail('合成提交失败'); row.status = 'submitted'; return reply(row) }
      if (!action && method === 'PATCH') { if (state.failSave) return fail('合成保存失败'); Object.assign(row, req.postDataJSON()); return reply(row) }
      if (!action && row) return reply(row)
    }
    if (method === 'GET') return reply({ items: [], total: 0, unread_count: 0, trend_data: [] })
    return route.fulfill({ status: 422, contentType: 'application/json', body: JSON.stringify({ code: 422, message: `Unhandled synthetic write ${path}` }) })
  })
  const page = await context.newPage(); page.setDefaultTimeout(10000); page.on('pageerror', e => state.errors.push(e.message))
  return { context, page, state }
}
async function open(s, focus = '', kind = 'weekly') { await s.page.goto(`${base}/project-control/reports?period=${kind}&date=2026-09-22${focus ? `&focus=${focus}` : ''}`); await s.page.getByLabel('进展摘要', { exact: true }).waitFor() }
async function version(s, number, status = '草稿') { await s.page.getByLabel('报告版本').click(); await s.page.getByRole('option', { name: `v${number} · ${status}`, exact: true }).click() }
async function checks(s) { await s.page.getByRole('tab', { name: '汇总核对', exact: true }).click(); await s.page.getByTestId('report-ledger-snapshot').waitFor() }
async function sources(s) { await s.page.getByRole('tab', { name: '来源与影像', exact: true }).click() }
async function clean(s, name) { assert.deepEqual(s.state.errors, [], `${name}: browser errors`); assert.deepEqual(s.state.external, [], `${name}: external requests`); cases.push(name); await s.context.close() }
async function projectSwitch(s) { await s.page.getByRole('combobox').first().click(); await s.page.getByRole('option', { name: projectB.name, exact: true }).click() }
try {
  {
    const s = await session(); await open(s, 'report-v1'); assert.equal(await s.page.getByLabel('进展摘要', { exact: true }).inputValue(), '原版本人工文字10')
    await checks(s); assert.match(await s.page.getByRole('table', { name: '本期工程量分组' }).innerText(), /10/); await version(s, 2); await checks(s); assert.match(await s.page.getByRole('table', { name: '本期工程量分组' }).innerText(), /8/)
    assert.equal(s.state.writes.length, 0); await sources(s); await s.page.getByText('P6 导入批次 · 冻结report-v2', { exact: true }).waitFor(); await s.page.getByText('查看完整冻结记录', { exact: true }).first().click(); assert.match(await s.page.locator('pre').first().innerText(), /完整冻结合成价依据/); await clean(s, '固定所选版本 / 完整来源与P6冻结数据')
  }
  {
    const row = fresh(), stats = row.ledger_snapshot.period; stats.actuals.push({ ...stats.actuals[0], work_task_id: 'second-task', work_task_name: '第二任务', unit: 'm²', source_kind: 'demo', net_quantity: '20' }); stats.amounts.push({ currency: 'EUR', source_kind: 'demo', amount: '60' }); stats.entries_without_price = 1; row.total_quantity = null; row.total_output_value = null
    const s = await session({ reports: [row] }); await open(s); await checks(s); const text = await s.page.getByTestId('report-ledger-snapshot').innerText(); assert.match(text, /m³/); assert.match(text, /m²/); assert.match(text, /40 USD/); assert.match(text, /60 EUR/); assert.match(text, /完整金额未知/); assert.doesNotMatch(text, /¥/); await s.page.getByText('旧批准未入账：1 份，未并入工程量和金额', { exact: true }).first().click(); await s.page.getByText('legacy-log · 来源未知 · task_unbound', { exact: true }).first().waitFor(); await clean(s, '跨任务单位 / 跨币种来源 / 缺价与旧未入账不混算')
  }
  {
    const row = fresh(); row.ledger_snapshot = snapshot(0); row.total_quantity = 0; row.total_output_value = 0
    const s = await session({ reports: [row] }); await open(s); await checks(s); assert.match(await s.page.getByTestId('report-ledger-snapshot').innerText(), /0 USD/); assert.equal(await s.page.getByRole('table', { name: '本期工程量分组' }).getByRole('cell', { name: '0', exact: true }).count(), 1); await s.page.getByText('上期对照（同一事实截点）', { exact: true }).click(); await s.page.getByText('无已发布实绩；数量和金额未知。', { exact: true }).waitFor(); await clean(s, '已知零仍显示 / 空账本保持未知')
  }
  {
    const s = await session({ reports: [report()] }); await open(s); await s.page.getByRole('button', { name: '创建修订', exact: true }).click(); await s.page.getByLabel('修订原因（至少 3 字）').fill('仅改人工文字'); await s.page.getByRole('button', { name: '创建修订草稿', exact: true }).click(); await s.page.getByRole('button', { name: '按当前事实重算草稿', exact: true }).waitFor(); assert.deepEqual(s.state.reports.at(-1).ledger_snapshot, s.state.reports[0].ledger_snapshot); assert.equal(s.state.writes.filter(w => w.path.endsWith('/generate')).length, 0)
    s.page.once('dialog', d => d.accept()); await s.page.getByRole('button', { name: '按当前事实重算草稿', exact: true }).click(); await s.page.getByLabel('进展摘要', { exact: true }).waitFor(); await s.page.waitForFunction(() => document.querySelector('[aria-label="进展摘要"]').value === '显式重算后人工文字8'); assert.equal(s.state.reports[0].total_quantity, 10); await clean(s, '普通修订继承原统计 / 显式确认才重算')
  }
  {
    const s = await session({ affected: true }); await open(s, 'report-v1'); await s.page.getByRole('button', { name: '查看已重算修订 v2', exact: true }).click(); assert.equal(await s.page.getByLabel('进展摘要', { exact: true }).inputValue(), '自动修订人工文字8'); assert.equal(s.state.writes.length, 0); await clean(s, '旧件动态受影响 / 打开自动新修订')
  }
  {
    const manual = report({ id: 'report-manual', revision_number: 2, revision_of_id: 'report-v1', status: 'draft', progress: '已有人工稿应保留' })
    const s = await session({ reports: [report(), manual], affected: true }); await open(s); await s.page.getByText('已有未提交人工修订，内容已保留且未自动重算。请核对后显式按当前事实重算草稿。', { exact: true }).waitFor(); await s.page.getByRole('button', { name: '提交', exact: true }).click(); await s.page.getByText('未提交：该稿仍受已发布实绩更正影响。正文已保留，请核对后显式重算草稿。', { exact: true }).waitFor(); assert.equal(s.state.writes.length, 0)
    s.page.once('dialog', d => d.dismiss()); await s.page.getByRole('button', { name: '按当前事实重算草稿', exact: true }).click(); assert.equal(await s.page.getByLabel('进展摘要', { exact: true }).inputValue(), '已有人工稿应保留'); assert.equal(s.state.writes.length, 0); await clean(s, '待人工修订不覆稿 / 原事实未重算禁止提交 / 取消重算保留')
  }
  for (const integrity of ['changed', 'unverifiable']) {
    const s = await session({ reports: [fresh()], integrity }); await open(s); await s.page.getByLabel('进展摘要', { exact: true }).fill('未保存人工内容仍保留'); await s.page.getByRole('button', { name: '提交', exact: true }).click(); await s.page.getByText(/未提交：.*正文仍保留/).waitFor(); assert.equal(s.state.writes.length, 0); assert.equal(await s.page.getByLabel('进展摘要', { exact: true }).inputValue(), '未保存人工内容仍保留'); await s.page.getByRole('button', { name: '保存草稿', exact: true }).click(); await s.page.getByLabel('进展摘要', { exact: true }).waitFor(); assert.equal(s.state.writes[0].method, 'PATCH'); await clean(s, `${integrity}完整性不冒充通过 / 人工保存仍允许`)
  }
  for (const failure of ['save', 'submit']) {
    const s = await session({ reports: [fresh()], failSave: failure === 'save', failSubmit: failure === 'submit' }); await open(s); await s.page.getByLabel('进展摘要', { exact: true }).fill('合成失败后保留'); await s.page.getByRole('button', { name: failure === 'save' ? '保存草稿' : '提交', exact: true }).click(); await s.page.getByText(new RegExp(`${failure === 'save' ? '保存' : '提交'}失败：合成`)).waitFor(); assert.equal(await s.page.getByLabel('进展摘要', { exact: true }).inputValue(), '合成失败后保留'); assert.equal(s.state.reports[0].status, 'draft'); await clean(s, `${failure}失败保留正文 / busy释放`)
  }
  {
    const s = await session({ reports: [fresh()], user: { role: 'manager' } }); await open(s); await s.page.getByLabel('进展摘要', { exact: true }).fill('正常核对后保存提交'); await s.page.getByRole('button', { name: '提交', exact: true }).click(); await s.page.getByText('已提交 · 只读', { exact: true }).waitFor(); assert.deepEqual(s.state.writes.map(w => w.method), ['PATCH', 'POST']); assert.equal(s.state.reports[0].status, 'submitted'); await clean(s, '管理岗位正常核验 / 保存 / 提交 / 只读闭环')
  }
  {
    const impactGate = deferred(), sourceGate = deferred(); const s = await session({ impactGate, sourceGate, affected: true }); await open(s, 'report-v1'); await sources(s); await s.page.waitForFunction(() => document.body.innerText.includes('正在加载来源清单'))
    await version(s, 2); await sources(s); await s.page.getByText('P6 导入批次 · 冻结report-v2', { exact: true }).waitFor(); impactGate.resolve(); sourceGate.resolve(); await s.page.waitForTimeout(100); assert.equal(await s.page.getByText('该版本受实绩更正影响，原数字与来源保留。', { exact: true }).count(), 0); assert.equal(await s.page.getByText('P6 导入批次 · 冻结report-v1', { exact: true }).count(), 0); await clean(s, '迟到影响与来源不串版本')
  }
  {
    const listGate = deferred(), rowB = report({ id: 'report-b', project_id: projectB.id, progress: '新项目报告' }); const s = await session({ listGate, reports: [report(), rowB] }); await s.page.goto(`${base}/project-control/reports?date=2026-09-22`); await projectSwitch(s); await s.page.getByLabel('进展摘要', { exact: true }).waitFor(); assert.equal(await s.page.getByLabel('进展摘要', { exact: true }).inputValue(), '新项目报告'); listGate.resolve(); await s.page.waitForTimeout(100); assert.equal(await s.page.getByLabel('进展摘要', { exact: true }).inputValue(), '新项目报告'); await clean(s, '迟到列表不串项目')
  }
  {
    const sourceGate = deferred(); const s = await session({ sourceGate, reports: [report()] }); await open(s); await sources(s); await s.page.waitForFunction(() => document.body.innerText.includes('正在加载来源清单')); await s.page.getByRole('button', { name: '打开用户菜单', exact: true }).click(); await s.page.getByRole('menuitem', { name: /退出登录/ }).click(); await s.page.goto(`${base}/project-control/reports?date=2026-09-22`); await s.page.getByLabel('用户名', { exact: true }).fill('synthetic-new-user'); await s.page.getByLabel('密码', { exact: true }).fill('synthetic-only'); await s.page.getByRole('button', { name: '登录', exact: true }).click(); await s.page.getByLabel('进展摘要', { exact: true }).waitFor(); await sources(s); await s.page.getByText('P6 导入批次 · 新账号冻结记录', { exact: true }).waitFor(); sourceGate.resolve(); await s.page.waitForTimeout(100); assert.equal(await s.page.getByText('P6 导入批次 · 冻结report-v1', { exact: true }).count(), 0); await clean(s, '换号迟到来源不串用户')
  }
  {
    const s = await session({ reports: [fresh()], user: { role: 'documenter' }, mobile: true }); await open(s); assert.equal(await s.page.getByRole('button', { name: '保存草稿', exact: true }).count(), 0); assert.equal(await s.page.getByRole('button', { name: '提交', exact: true }).count(), 0); await checks(s); assert.ok(await s.page.evaluate(() => document.documentElement.scrollWidth <= 390)); await sources(s); await s.page.getByText('冻结影像资料', { exact: true }).waitFor(); const download = s.page.waitForEvent('download'); await s.page.getByRole('button', { name: '下载完整证据包（含 manifest）', exact: true }).first().click(); const file = await download; assert.match(file.suggestedFilename(), /完整证据包/); assert.deepEqual(await readFile(await file.path()), zip); assert.equal(s.state.writes.length, 0); await clean(s, '390px资料员只读 / 同版本manifest包正常下载')
  }
  {
    const s = await session({ reports: [report()], failDownload: true }); await open(s); await s.page.getByRole('button', { name: '下载完整证据包（含 manifest）', exact: true }).click(); await s.page.getByText(/下载失败 \(503\)/).waitFor(); await clean(s, '下载失败明确显示 / 不假称完成')
  }
  {
    const downloadGate = deferred(), rowB = report({ id: 'report-b', project_id: projectB.id, progress: '新项目下载保护' }); const s = await session({ downloadGate, reports: [report(), rowB] }); await open(s); let downloaded = false; s.page.on('download', () => { downloaded = true }); await s.page.getByRole('button', { name: '下载完整证据包（含 manifest）', exact: true }).click(); await projectSwitch(s); await s.page.getByLabel('进展摘要', { exact: true }).waitFor(); downloadGate.resolve(); await s.page.waitForTimeout(100); assert.equal(downloaded, false); assert.equal(await s.page.getByLabel('进展摘要', { exact: true }).inputValue(), '新项目下载保护'); await clean(s, '迟到下载在切项目后取消')
  }
  {
    const s = await session({ reports: [report()] }); await s.page.goto(`${base}/project-control/reports?date=2026-09-22&focus=missing-version`); await s.page.getByText('所选版本不在当前范围；未替换为其他版本', { exact: true }).waitFor(); assert.equal(await s.page.getByLabel('进展摘要', { exact: true }).count(), 0); await clean(s, '失效版本不悄悄展示其他原件')
  }
  {
    const monthly = report({ month: '2026-09', next_month_plan: '冻结下月计划文字' }); monthly.ledger_snapshot.scope.start_date = '2026-09-01'
    const s = await session({ reports: [monthly] }); await open(s, '', 'monthly'); assert.equal(await s.page.getByLabel('下月计划', { exact: true }).inputValue(), '冻结下月计划文字'); await checks(s); assert.match(await s.page.getByTestId('report-ledger-snapshot').innerText(), /2026-09-01/); await sources(s); await s.page.getByText('P6 导入批次 · 冻结report-v1', { exact: true }).waitFor(); const download = s.page.waitForEvent('download'); await s.page.getByRole('button', { name: '下载完整证据包（含 manifest）', exact: true }).first().click(); assert.match((await download).suggestedFilename(), /月报_完整证据包/); assert.ok(s.state.reads.some(r => r.path === '/export/report-package' && r.query.includes('kind=monthly'))); await clean(s, '月报同口径与来源 / 正确版本包入口')
  }
  {
    const s = await session({ reports: [fresh()], failImpact: true }); await open(s); await s.page.getByText('更正影响查询失败；尚不能确认该版本是否受影响。', { exact: true }).waitFor(); await s.page.getByLabel('进展摘要', { exact: true }).fill('查询失败仍保留人工文字'); await s.page.getByRole('button', { name: '提交', exact: true }).click(); await s.page.getByText(/来源核验失败：合成影响查询失败/).waitFor(); assert.equal(s.state.writes.length, 0); assert.equal(await s.page.getByLabel('进展摘要', { exact: true }).inputValue(), '查询失败仍保留人工文字'); await clean(s, '影响查询失败不假称无影响 / 提交失败保留正文')
  }
  {
    const s = await session({ user: { role: 'technician' } }); await s.page.goto(`${base}/project-control/reports?date=2026-09-22`); await s.page.waitForURL('**/dashboard'); await s.page.getByRole('button', { name: '记录今日施工', exact: true }).waitFor(); assert.equal(s.state.writes.length, 0); assert.equal(s.state.reads.filter(r => r.path.startsWith('/reports/')).length, 0); await clean(s, '技术员既有权限不扩大 / 报告路由禁止写入')
  }
  {
    const legacy = report({ ledger_snapshot: null, total_output_value: 0, cumulative_output_value: null })
    const s = await session({ reports: [legacy] }); await open(s); await s.page.getByRole('tab', { name: '汇总核对', exact: true }).click(); await s.page.getByText('历史报告未保存账本统计快照，以下为原件口径；未知币种与来源不得补认，需在新修订中显式重算。', { exact: true }).waitFor(); await s.page.getByText('0（原记录未提供币种）', { exact: true }).waitFor(); assert.doesNotMatch(await s.page.locator('main').innerText(), /¥/); await clean(s, '旧报告未知币种不自动认CNY / 已知零保留')
  }
  console.log(JSON.stringify({ groups_passed: cases.length, cases }, null, 2))
} finally { await browser.close() }
