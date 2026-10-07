/** M10 mobile React app at 390px. All API calls intercepted; no live backend. */
import assert from 'node:assert/strict'
import { chromium } from 'playwright'

const base = process.env.MOBILE_TEST_BASE || 'http://127.0.0.1:3000', origin = new URL(base).origin
const browser = await chromium.launch()
const project = { id: 'mobile-project-a', name: '手机合成项目 A', code: 'MA', status: 'active', is_active: true }
const projectB = { ...project, id: 'mobile-project-b', name: '手机合成项目 B', code: 'MB' }
const wp = { id: 'mobile-wp-a', name: '手机合成部位 A', code: 'WA', node_type: 'subdivision', status: 'active', children: [] }
const wpB = { ...wp, id: 'mobile-wp-b', name: '手机合成部位 B' }
const date = '2026-10-01'
const actor = { id: 'mobile-user-a', username: 'actor-a', full_name: '合成技术员 A', role: 'technician' }
const actorB = { ...actor, id: 'mobile-user-b', username: 'actor-b', full_name: '合成技术员 B' }
const task = { id: 'mobile-task-a', project_id: project.id, workpoint_id: wp.id, process_code: 'FILL', process_name: '手机填筑任务', unit: 'm³', target_quantity: null, status: 'open', plans: [] }
const image = { id: 'mobile-image-a', project_id: project.id, workpoint_id: wp.id, uploaded_by: actor.id, original_filename: '合成现场照片.png', capture_time: `${date}T12:00:00Z`, created_at: `${date}T12:05:00Z`, recognition_status: 'pending' }
const cases = []
async function recordNav(page, name) {
 const button = page.getByRole('button', {name, exact:true});
 if (await button.isVisible()) return button.click();
 await page.getByRole('button', {name:'我的', exact:true}).click();
 if (name === '已上传 查看记录') await page.getByRole('button', {name:'上传记录', exact:true}).click();
 else { await page.getByRole('button', {name:'首页', exact:true}).click(); await page.getByRole('button', {name:/填写日报.*支持语音转文字/}).click(); }
}
function deferred() { let resolve; const promise = new Promise(r => { resolve = r }); return { promise, resolve } }
async function session(options = {}) {
  const user = { ...actor, ...(options.user || {}) }
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, timezoneId: 'Africa/Lagos', serviceWorkers: 'block' })
  await context.addInitScript(({ user, project, projectB, wp, wpB, image, offline }) => {
    localStorage.setItem('zhimou:mobile:token', `synthetic-${user.id}`)
    localStorage.setItem('zhimou:mobile:user', JSON.stringify(user))
    localStorage.setItem('zhimou:mobile:project', project.id)
    localStorage.setItem('zhimou:mobile:projects-cache', JSON.stringify([project, projectB]))
    localStorage.setItem(`zhimou:mobile:workpoints:${project.id}`, JSON.stringify([wp]))
    localStorage.setItem(`zhimou:mobile:workpoints:${projectB.id}`, JSON.stringify([wpB]))
    if (offline && !localStorage.getItem('synthetic-mobile-offline')) localStorage.setItem('synthetic-mobile-offline', 'yes')
    Object.defineProperty(navigator, 'onLine', { configurable: true, get: () => localStorage.getItem('synthetic-mobile-offline') !== 'yes' })
    if (!offline) localStorage.setItem(`zhimou:mobile:uploaded:${user.id}:${project.id}`, JSON.stringify([image]))
  }, { user, project, projectB, wp, wpB, image: { ...image, uploaded_by: user.id }, offline: options.offline || false })
  const state = { users: [user, actorB], logs: structuredClone(options.logs || {}), reads: [], listPages: [], writes: [], errors: [], external: [], task: { ...task }, image: { ...image, uploaded_by: user.id }, serial: 0, offline: !!options.offline }
  await context.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url()), path = url.pathname.replace('/api/v1', ''), method = req.method()
    if (url.origin !== origin) { state.external.push(url.origin); return route.abort() }
    if (!url.pathname.startsWith('/api/')) return route.continue()
    if (method === 'GET') state.reads.push(path)
    else state.writes.push({ method, path, body: req.postData() ? req.postDataJSON() : null, auth: req.headers().authorization })
    if (state.offline) return route.abort()
    const reply = data => route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, message: 'synthetic', data }) })
    const pid = url.searchParams.get('project_id') || project.id
    if (path === '/auth/login') return reply({ access_token: `synthetic-${actorB.id}`, user: actorB })
    if (path === '/auth/logout' && method === 'POST') return reply(null)
    if (path === '/images/records/mobile') return reply({items:[{...state.image,kinds:['现场采集'],logs:[],issues:[]}],total:1,has_more:false})
    if (path === '/projects') return reply([project, projectB])
    if (path === '/workpoints/tree') return reply([pid === project.id ? wp : wpB])
    if (path === '/images') return reply({ items: pid === project.id ? [state.image].filter(item => item.uploaded_by === url.searchParams.get('uploader_id')) : [] })
    if (path === `/images/${image.id}`) return reply({ ...state.image, ...(options.imageOverride || {}) })
    if (path === '/daily-logs/report-candidates') return reply({ candidates: [] })
    if (path === '/ledger/tasks') {
      if (options.taskGate && pid === project.id) await options.taskGate.promise
      return reply({ items: pid === project.id ? [state.task] : [] })
    }
    if (path === '/daily-logs' && method === 'GET') {
      const page = Number(url.searchParams.get('page') || 1), size = Number(url.searchParams.get('page_size') || 20)
      state.listPages.push(page)
      const items = Object.values(state.logs).filter(item => item.project_id === pid && (!url.searchParams.get('workpoint_id') || item.workpoint_id === url.searchParams.get('workpoint_id'))).sort((a, b) => b.date.localeCompare(a.date))
      const pageItems = options.brokenPagination && page > 1 ? (options.brokenPagination === 'repeat' ? items.slice(0, size) : []) : items.slice((page - 1) * size, page * size)
      return reply({ items: pageItems, total: items.length })
    }
    if (path === '/daily-logs' && method === 'POST') {
      if (options.failCreate) return route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ code: 503, message: '合成保存失败' }) })
      const body = req.postDataJSON(), id = `mobile-log-${++state.serial}`
      const record = { ...body, id, project_id: body.workpoint_id === wp.id ? project.id : projectB.id, created_by: req.headers().authorization?.replace('Bearer synthetic-', ''), status: 'draft', version: 1, updated_at: `${date}T12:10:${String(state.serial).padStart(2, '0')}Z`, image_count: body.image_ids.length, images: body.image_ids.map(id => ({ id })), last_return: null }
      state.logs[id] = record
      if (options.unknownCreate && state.serial === 1) return route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ code: 503, message: '合成创建回包丢失' }) })
      if (options.createGate) await options.createGate.promise
      return reply(record)
    }
    const diary = path.match(/^\/daily-logs\/([^/]+)(?:\/(.+))?$/)
    if (diary && state.logs[diary[1]]) {
      const record = state.logs[diary[1]]
      if (diary[2] === 'readiness') return reply(options.readiness || { ready: true, missing: [], ledger_ready: true, ledger_missing: [] })
      if (diary[2] === 'submit') {
        if (options.failSubmit) return route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ code: 503, message: '合成提交失败' }) })
        record.status = 'pending_review'; record.updated_at = `${date}T12:20:00Z`; return reply(record)
      }
      if (diary[2] === 'bind-images') { const body = req.postDataJSON(); record.images.push(...body.image_ids.map(id => ({ id }))); return reply({ image_count: record.images.length }) }
      if (!diary[2] && method === 'PATCH') { Object.assign(record, req.postDataJSON()); record.version++; record.updated_at = `${date}T12:11:${String(++state.serial).padStart(2, '0')}Z`; return reply(record) }
      return reply(record)
    }
    if (method === 'GET') return reply({ items: [], total: 0 })
    return route.fulfill({ status: 422, contentType: 'application/json', body: JSON.stringify({ code: 422, message: `Unhandled synthetic write ${path}` }) })
  })
  const page = await context.newPage(); page.setDefaultTimeout(12000)
  page.on('pageerror', error => state.errors.push(error.message))
  return { context, page, state }
}
async function openImageDiary(s) {
  await s.page.goto(`${base}/mobile/`)
  await recordNav(s.page, '已上传 查看记录')
  await s.page.getByRole('button', { name: '查看上传详情：合成现场照片.png', exact: true }).click()
  await s.page.getByRole('button', { name: '引用到日报', exact: true }).click()
  await s.page.getByLabel('施工任务', { exact: true }).selectOption(task.id)
}
async function fill(s, quantity = '6') {
  await s.page.getByLabel('完成工程量', { exact: true }).fill(quantity)
  await s.page.getByLabel('工程量单位', { exact: true }).fill('m³')
  await s.page.getByLabel('现场人数', { exact: true }).fill('4')
  await s.page.getByLabel('机械台数', { exact: true }).fill('1')
  await s.page.getByLabel('工序内容', { exact: true }).fill('人工填筑记录')
  await s.page.getByLabel('完成情况', { exact: true }).fill('已完成本日施工')
  await s.page.getByLabel('现场问题', { exact: true }).fill('无')
}
async function run(name, fn) {
  if (process.env.MOBILE_UI_CASE && !name.includes(process.env.MOBILE_UI_CASE)) return
  try { await fn(); cases.push({ name, status: 'passed' }); console.log(`PASS ${name}`) }
  catch (error) { cases.push({ name, status: 'failed', error: error.message }); throw error }
}
try {
  await run('390px uploaded evidence to manual draft submit returned correction and approved readonly', async () => {
    const s = await session()
    try {
      await openImageDiary(s); await fill(s)
      await s.page.getByRole('button', { name: '保存草稿', exact: true }).click()
      await s.page.getByText('服务端草稿已保存，尚未提交复核。', { exact: true }).waitFor()
      const created = s.state.writes.find(item => item.path === '/daily-logs')
      assert.equal(created.body.work_task_id, task.id); assert.equal(created.body.quantity_done, 6)
      assert.deepEqual(created.body.image_ids, [image.id])
      await s.page.getByRole('button', { name: '提交复核', exact: true }).click()
      await s.page.getByText('已提交复核，等待复核人核对；未批准数量不进入正式实绩。', { exact: true }).waitFor()
      assert.equal(await s.page.getByLabel('完成工程量', { exact: true }).isDisabled(), true)
      const log = Object.values(s.state.logs)[0]
      log.status = 'returned'; log.updated_at = `${date}T13:00:00Z`; log.last_return = { reason: '请核对填筑数量' }
      await s.page.getByRole('button', { name: '刷新日报状态', exact: true }).click()
      await s.page.getByText('退回原因：请核对填筑数量', { exact: true }).waitFor()
      await s.page.getByLabel('完成工程量', { exact: true }).fill('7')
      await s.page.getByRole('button', { name: '提交复核', exact: true }).click()
      await s.page.getByText('已提交复核，等待复核人核对；未批准数量不进入正式实绩。', { exact: true }).waitFor()
      assert.equal(log.quantity_done, 7)
      log.status = 'submitted'; log.updated_at = `${date}T14:00:00Z`
      await s.page.getByRole('button', { name: '刷新日报状态', exact: true }).click()
      await s.page.getByText('当前服务器状态：已批准', { exact: true }).waitFor()
      assert.equal(await s.page.getByLabel('完成工程量', { exact: true }).isDisabled(), true)
      assert.equal(await s.page.getByRole('button', { name: '提交复核', exact: true }).count(), 0)
      assert.equal(await s.page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true)
      assert.equal(await s.page.evaluate(() => !!localStorage.getItem('token') || !!localStorage.getItem('user')), false)
      assert.deepEqual(s.state.errors, []); assert.deepEqual(s.state.external, [])
    } finally { await s.context.close() }
  })
  await run('offline draft survives refresh in current user namespace without submission', async () => {
    const s = await session()
    try {
      await openImageDiary(s); await fill(s, '9')
      s.state.offline = true
      await s.page.evaluate(() => { localStorage.setItem('synthetic-mobile-offline', 'yes'); window.dispatchEvent(new Event('offline')) })
      await s.page.getByRole('button', { name: '保存本机草稿', exact: true }).click()
      await s.page.getByText(/离线：草稿已暂存在本机/).waitFor()
      assert.equal(s.state.writes.length, 0)
      await s.page.reload()
      await recordNav(s.page, '日报 填写与状态')
      assert.equal(await s.page.getByLabel('完成工程量', { exact: true }).inputValue(), '9')
      assert.equal(await s.page.getByLabel('工序内容', { exact: true }).inputValue(), '人工填筑记录')
      assert.equal(await s.page.getByRole('button', { name: '提交复核', exact: true }).isDisabled(), true)
      const drafts = await s.page.evaluate(() => Object.keys(localStorage).filter(key => key.startsWith('zhimou:mobile:daily:')).map(key => JSON.parse(localStorage.getItem(key))))
      assert.ok(drafts.some(item => item.ownerId === actor.id && item.projectId === project.id && item.taskId === task.id && item.values.quantity_done === '9'))
    } finally { await s.context.close() }
  })
  await run('expired task and mismatched image owner reject writes and preserve entered facts', async () => {
    const variants = { owner: { uploaded_by: actorB.id }, project: { project_id: projectB.id }, position: { workpoint_id: wpB.id }, date: { capture_time: '2026-09-30T12:00:00Z' } }
    for (const mismatch of ['task', ...Object.keys(variants)]) {
      const s = await session(mismatch !== 'task' ? { imageOverride: variants[mismatch] } : {})
      try {
        await openImageDiary(s); await fill(s, '11')
        if (mismatch === 'task') s.state.task.status = 'closed'
        await s.page.getByRole('button', { name: '保存草稿', exact: true }).click()
        await s.page.getByRole('alert').filter({ hasText: mismatch === 'task' ? '任务已失效或关闭' : '影像的账号、项目、部位或日期不一致' }).waitFor()
        assert.equal(s.state.writes.length, 0)
        assert.equal(await s.page.getByLabel('完成工程量', { exact: true }).inputValue(), '11')
      } finally { await s.context.close() }
    }
  })
  await run('failed save keeps inputs and local draft for retry', async () => {
    const s = await session({ failCreate: true })
    try {
      await openImageDiary(s); await fill(s, '13')
      await s.page.getByRole('button', { name: '保存草稿', exact: true }).click()
      await s.page.getByRole('alert').filter({ hasText: '合成保存失败' }).waitFor()
      assert.equal(await s.page.getByLabel('完成工程量', { exact: true }).inputValue(), '13')
      assert.equal(s.state.writes.some(item => item.path.endsWith('/submit')), false)
      await s.page.reload(); await recordNav(s.page, '日报 填写与状态')
      assert.equal(await s.page.getByLabel('完成工程量', { exact: true }).inputValue(), '13')
    } finally { await s.context.close() }
  })
  await run('late save after project or account change remains in original namespace', async () => {
    for (const change of ['project', 'account']) {
      const gate = deferred(), s = await session({ createGate: gate })
      try {
        await openImageDiary(s); await fill(s, '17')
        const requested = s.page.waitForRequest(req => req.method() === 'POST' && new URL(req.url()).pathname.endsWith('/daily-logs'))
        await s.page.getByRole('button', { name: '保存草稿', exact: true }).click(); await requested
        if (change === 'project') await s.page.getByLabel('当前项目', { exact: true }).selectOption(projectB.id)
        else {
          await s.page.getByRole('button', {name:'我的', exact:true}).click()
          await s.page.getByRole('button', { name: '退出登录', exact: true }).click()
          await s.page.getByRole('button', { name: '确认退出登录', exact: true }).click()
          await s.page.getByLabel('账号', { exact: true }).fill('synthetic-b')
          await s.page.getByLabel('密码', { exact: true }).fill('synthetic-password')
          await s.page.getByRole('button', { name: '登录并进入采集', exact: true }).click()
          await recordNav(s.page, '日报 填写与状态')
        }
        gate.resolve(); await s.page.waitForTimeout(350)
        assert.equal(await s.page.getByLabel('完成工程量', { exact: true }).inputValue(), '')
        assert.equal(await s.page.getByText('服务端草稿已保存，尚未提交复核。', { exact: true }).count(), 0)
        assert.equal(s.state.writes.filter(item => item.path.endsWith('/submit')).length, 0)
        const prior = await s.page.evaluate(() => Object.keys(localStorage).filter(key => key.startsWith('zhimou:mobile:daily:')).map(key => JSON.parse(localStorage.getItem(key))))
        assert.ok(prior.some(item => item.ownerId === actor.id && item.projectId === project.id && item.values.quantity_done === '17'))
      } finally { gate.resolve(); await s.context.close() }
    }
  })
  await run('documenter remains readonly and unuploaded evidence cannot submit', async () => {
    const s = await session({ user: { role: 'documenter' } })
    try {
      await s.page.goto(`${base}/mobile/`); await recordNav(s.page, '日报 填写与状态')
      await s.page.getByText('当前账号只读，可查看日报状态与退回原因。', { exact: true }).waitFor()
      assert.equal(await s.page.getByLabel('完成工程量', { exact: true }).isDisabled(), true)
      assert.equal(await s.page.getByRole('button', { name: '提交复核', exact: true }).count(), 0)
      assert.equal(s.state.writes.length, 0)
    } finally { await s.context.close() }
    const offline = await session({ offline: true })
    try {
      await offline.page.goto(`${base}/mobile/`); await recordNav(offline.page, '日报 填写与状态')
      await offline.page.getByText('暂无符合条件的已上传影像。请先完成上传；待上传队列不能提交日报。', { exact: true }).waitFor()
      assert.equal(await offline.page.getByRole('button', { name: '提交复核', exact: true }).isDisabled(), true)
      assert.equal(offline.state.writes.length, 0)
    } finally { await offline.context.close() }
  })
  await run('unknown creation response is recovered as the original draft on retry', async () => {
    const s = await session({ unknownCreate: true })
    try {
      await openImageDiary(s); await fill(s, '19')
      await s.page.getByRole('button', { name: '保存草稿', exact: true }).click()
      await s.page.getByRole('alert').filter({ hasText: '合成创建回包丢失' }).waitFor()
      await s.page.getByRole('button', { name: '保存草稿', exact: true }).click()
      await s.page.getByText('服务端草稿已保存，尚未提交复核。', { exact: true }).waitFor()
      assert.equal(s.state.writes.filter(item => item.method === 'POST' && item.path === '/daily-logs').length, 1)
      assert.equal(Object.keys(s.state.logs).length, 1)
      assert.equal(Object.values(s.state.logs)[0].quantity_done, 19)
    } finally { await s.context.close() }
  })
  await run('lost creation response recovers the same task draft beyond the first 100 logs', async () => {
    const logs = Object.fromEntries(Array.from({ length: 100 }, (_, index) => {
      const id = `newer-other-log-${index}`
      return [id, { id, project_id: project.id, workpoint_id: wp.id, work_task_id: 'other-task', date: '2026-10-02', created_by: actorB.id, status: 'draft', process: '其他任务合成记录' }]
    }))
    const s = await session({ logs, unknownCreate: true })
    try {
      await openImageDiary(s); await fill(s, '31')
      await s.page.getByRole('button', { name: '保存草稿', exact: true }).click()
      await s.page.getByRole('alert').filter({ hasText: '合成创建回包丢失' }).waitFor()
      await s.page.getByRole('button', { name: '保存草稿', exact: true }).click()
      await s.page.getByText('服务端草稿已保存，尚未提交复核。', { exact: true }).waitFor()
      assert.equal(s.state.writes.filter(item => item.method === 'POST' && item.path === '/daily-logs').length, 1)
      assert.equal(s.state.writes.filter(item => item.method === 'PATCH' && item.path === '/daily-logs/mobile-log-1').length, 1)
      assert.equal(s.state.listPages.includes(2), true)
      assert.equal(s.state.logs['mobile-log-1'].quantity_done, 31)
      assert.equal(Object.values(s.state.logs).filter(item => item.created_by === actor.id && item.work_task_id === task.id).length, 1)
    } finally { await s.context.close() }
  })
  await run('incomplete or repeated pagination preserves facts and blocks creating another diary', async () => {
    const logs = Object.fromEntries(Array.from({ length: 101 }, (_, index) => {
      const id = `same-day-other-log-${index}`
      return [id, { id, project_id: project.id, workpoint_id: wp.id, work_task_id: 'other-task', date, created_by: actorB.id, status: 'draft', process: '其他编制人合成记录' }]
    }))
    for (const brokenPagination of ['repeat', 'empty']) {
      const s = await session({ logs, brokenPagination })
      try {
        await openImageDiary(s); await fill(s, '37')
        await s.page.getByRole('button', { name: '保存草稿', exact: true }).click()
        await s.page.getByRole('alert').filter({ hasText: '无法核实原草稿' }).waitFor()
        assert.equal(await s.page.getByLabel('完成工程量', { exact: true }).inputValue(), '37')
        assert.equal(s.state.writes.length, 0)
      } finally { await s.context.close() }
    }
  })
  await run('failed readiness or submit never becomes pending review and keeps facts', async () => {
    for (const options of [{ readiness: { ready: false, missing: ['人工验收缺项'], ledger_ready: false } }, { failSubmit: true }]) {
      const s = await session(options)
      try {
        await openImageDiary(s); await fill(s, '23')
        await s.page.getByRole('button', { name: '提交复核', exact: true }).click()
        await s.page.getByRole('alert').filter({ hasText: options.failSubmit ? '合成提交失败' : '人工验收缺项' }).waitFor()
        assert.equal(await s.page.getByLabel('完成工程量', { exact: true }).inputValue(), '23')
        assert.equal(Object.values(s.state.logs)[0].status, 'draft')
        assert.equal(Object.values(s.state.logs)[0].quantity_done, 23)
      } finally { await s.context.close() }
    }
  })
  await run('opening another author record is readonly and preserves own unsaved draft', async () => {
    const other = { id: 'other-author-log', project_id: project.id, workpoint_id: wp.id, work_task_id: task.id, date, created_by: actorB.id, status: 'draft', version: 1, updated_at: `${date}T10:00:00Z`, process: '另一编制人记录', completion: '原完成情况', issues: '无', quantity_done: 3, quantity_unit: 'm³', personnel_count: 2, machinery_count: 1, image_count: 1, images: [{ id: image.id }] }
    const s = await session({ logs: { [other.id]: other } })
    try {
      await openImageDiary(s); await fill(s, '29')
      await s.page.getByRole('button', { name: /草稿 · 另一编制人记录/ }).click()
      await s.page.getByText('已载入服务器日报。之前的本机输入仍保留。', { exact: true }).waitFor()
      assert.equal(await s.page.getByLabel('完成工程量', { exact: true }).isDisabled(), true)
      assert.equal(await s.page.getByLabel('完成工程量', { exact: true }).inputValue(), '3')
      await recordNav(s.page, '已上传 查看记录')
      await recordNav(s.page, '日报 填写与状态')
      assert.equal(await s.page.getByLabel('完成工程量', { exact: true }).inputValue(), '29')
      assert.equal(s.state.writes.length, 0)
    } finally { await s.context.close() }
  })
  await run('manager follows current create permission without an approval action', async () => {
    const s = await session({ user: { role: 'manager' } })
    try {
      await openImageDiary(s); await fill(s)
      await s.page.getByRole('button', { name: '保存草稿', exact: true }).click()
      await s.page.getByText('服务端草稿已保存，尚未提交复核。', { exact: true }).waitFor()
      assert.equal(await s.page.getByRole('button', { name: /批准/ }).count(), 0)
      assert.equal(s.state.writes.some(item => item.path.includes('/approve')), false)
    } finally { await s.context.close() }
  })
} finally { await browser.close(); console.log(JSON.stringify({ mode: '390px-real-app-synthetic-transport', base, allApiIntercepted: true, cases }, null, 2)) }
