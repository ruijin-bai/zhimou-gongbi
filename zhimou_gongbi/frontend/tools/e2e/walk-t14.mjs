/**
 * T14 岗位走查（真实浏览器 + 真实写入，仅允许指向隔离的一次性环境）
 *
 * ## 与 tools/walk-readonly.mjs 的分工
 * walk-readonly.mjs 是**只读**视觉走查底座：拦掉一切业务写请求，用于对着正式库截图。
 * 本脚本相反，它要跑完整业务链（采集→提交→复核退回→再提交→预警处置→报表发布），
 * 因此**必须**在一次性环境里运行。安全闸门写在下面 assertIsDisposableTarget()：
 * 未显式声明 ZHIMOU_E2E_ALLOW_WRITES=1、或目标不是本机回环地址、或命中日常端口
 * （3000/8000/8001）时，脚本直接拒绝启动——避免"对着正式库点了一遍业务按钮"。
 *
 * ## 为什么用浏览器而不是只打接口
 * T14 的验收条件本身就是"业务角色能不能各自独立干完一件事"：
 * 技术员一次采集到提交、复核人证据比对与退回、经理定位预警并处置、资料员发布报告。
 * 接口全绿不代表这些人在界面上点得通——本脚本第一次运行时正是靠真实浏览器才发现
 * 生产包 manualChunks 循环导致整站白屏（构建/tsc/单测全绿也照样白屏）。
 *
 * 用法（先在 .runtime/t14-e2e 起好 8021 后端 + 3917 preview）：
 *   ZHIMOU_E2E_ALLOW_WRITES=1 node tools/e2e/walk-t14.mjs
 *   ZHIMOU_E2E_ALLOW_WRITES=1 WB_ONLY=S1,S2 node tools/e2e/walk-t14.mjs   # 只跑指定场景
 */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

/* ───────────────────────── 安全闸门 ───────────────────────── */

const BASE = process.env.WB_BASE || 'http://127.0.0.1:3917'
const OUT = process.env.WB_OUT || path.resolve(process.cwd(), 'walkthrough-t14')
const SHOTS = path.join(OUT, 'screens')
const API = `${BASE}/api/v1`
const ONLY = (process.env.WB_ONLY || '').split(',').map((s) => s.trim()).filter(Boolean)

/** 日常在用的端口：绝不允许对着它们跑写入走查 */
const FORBIDDEN_PORTS = new Set(['3000', '8000', '8001'])

function assertIsDisposableTarget() {
  if (process.env.ZHIMOU_E2E_ALLOW_WRITES !== '1') {
    throw new Error(
      '拒绝启动：本脚本会真实写入业务数据。\n' +
        '请确认目标是隔离的一次性环境后，显式设置 ZHIMOU_E2E_ALLOW_WRITES=1。',
    )
  }
  const url = new URL(BASE)
  if (!['127.0.0.1', 'localhost', '::1'].includes(url.hostname)) {
    throw new Error(`拒绝启动：目标 ${BASE} 不是本机回环地址`)
  }
  const port = url.port || (url.protocol === 'https:' ? '443' : '80')
  if (FORBIDDEN_PORTS.has(port)) {
    throw new Error(
      `拒绝启动：端口 ${port} 属于日常开发/演示环境。隔离环境请另起端口（默认 3917 → 后端 8021）。`,
    )
  }
}

/* ───────────────────────── 小工具 ───────────────────────── */

const report = { base: BASE, started_at: new Date().toISOString(), scenarios: [] }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

function newScenario(id, title, actor) {
  const sc = { id, title, actor, ok: false, steps: [], screenshots: [], net: [] }
  report.scenarios.push(sc)
  return sc
}

function skipScenario(id, title, why) {
  const sc = newScenario(id, title, '-')
  sc.steps.push({ desc: `跳过：${why}`, ok: false, detail: why })
  return sc
}

function step(sc, desc, ok, detail = '') {
  sc.steps.push({ desc, ok: !!ok, detail: String(detail).slice(0, 800) })
  console.log(`${ok ? '  ✅' : '  ❌'} ${desc}${detail ? ` — ${String(detail).slice(0, 200)}` : ''}`)
  return !!ok
}

async function shot(page, sc, name) {
  const file = path.join(SHOTS, `${sc.id}-${name}.png`)
  await page.screenshot({ path: file, fullPage: false }).catch(() => {})
  sc.screenshots.push(path.relative(OUT, file).replaceAll('\\', '/'))
}

/** 记录所有"写请求 + 任何失败响应"，作为走查证据（也便于定位失败在哪一步） */
function instrument(ctx, sc) {
  ctx.on('response', (res) => {
    try {
      const url = res.url()
      if (!url.includes('/api/v1/')) return
      const method = res.request().method()
      if (method === 'GET' && res.status() < 400) return
      sc.net.push({ method, url: url.replace(BASE, ''), status: res.status() })
    } catch { /* 忽略 */ }
  })
}

/** 页面级 JS 报错必须留证：白屏/TDZ 这类问题只会出现在这里，接口日志看不到 */
function watchPageErrors(page, sc) {
  sc.jsErrors = sc.jsErrors || []
  page.on('pageerror', (e) => sc.jsErrors.push(e.message.split('\n')[0].slice(0, 300)))
  page.on('console', (m) => {
    if (m.type() === 'error') sc.jsErrors.push(`console: ${m.text().slice(0, 300)}`)
  })
  page.on('requestfailed', (r) => {
    if (r.url().includes('/api/')) sc.jsErrors.push(`requestfailed: ${r.url().replace(BASE, '')} ${r.failure()?.errorText}`)
  })
  return page
}

/** 通过浏览器 localStorage 里的 token 调 API（与界面同一条链路，经过同一个代理） */
function makeApi(ctx) {
  return async function api(token, method, p, body, opts = {}) {
    const res = await ctx.request.fetch(`${API}${p}`, {
      method,
      headers: {
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...(opts.headers || {}),
      },
      ...(body === undefined ? {} : opts.multipart ? { multipart: body } : { data: body }),
    })
    let json = null
    try { json = await res.json() } catch { /* 非 JSON */ }
    return { status: res.status(), json, ok: res.ok() }
  }
}

const text = async (page) => (await page.locator('body').innerText().catch(() => '')) || ''

async function waitForText(page, needle, timeout = 15000) {
  const deadline = Date.now() + timeout
  while (Date.now() < deadline) {
    if ((await text(page)).includes(needle)) return true
    await sleep(250)
  }
  return false
}

async function loginUI(page, username, password) {
  await page.goto(`${BASE}/login`, { waitUntil: 'domcontentloaded' })
  const inputs = page.locator('input')
  await inputs.nth(0).fill(username)
  await inputs.nth(1).fill(password)
  await page.getByRole('button', { name: /登\s*录/ }).first().click()
  await page.waitForURL('**/dashboard', { timeout: 25000 })
  await sleep(900)
}

const tokenOf = (page) => page.evaluate(() => localStorage.getItem('token'))

/** 列表类接口的 data 可能是数组，也可能是 {items:[...]} —— 两种都兼容 */
const listOf = (json) => {
  const d = json?.data
  if (Array.isArray(d)) return d
  return d?.items || []
}

const projectOf = async (api, token, codeHint) => {
  const res = await api(token, 'GET', '/projects')
  const list = listOf(res.json)
  return { list, project: list.find((p) => (p.code || '').includes(codeHint)) || list[0] }
}

/** 最小可解码 JPEG（1×1），用于走通真实上传通路 */
const TINY_JPEG = Buffer.from(
  '/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0a' +
    'HBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAA' +
    'AAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AKp//2Q==',
  'base64',
)

/* ───────────────────────── 场景 ───────────────────────── */

async function scenarioTechnicianSubmit(browser, api) {
  const sc = newScenario('S1', '技术员：一次采集到提交（登录 → 上传影像 → 建日报 → 提交复核 → 界面回读）', 'technician')
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  instrument(ctx, sc)
  const page = watchPageErrors(await ctx.newPage(), sc)
  try {
    await loginUI(page, 'technician', 'tech123')
    await shot(page, sc, 'dashboard')
    const token = await tokenOf(page)
    step(sc, '技术员用真实表单登录成功', !!token, token ? 'localStorage.token 已写入' : '无 token')

    const { project } = await projectOf(api, token, 'IBETO')
    step(sc, '取到归属项目', !!project, project ? `${project.code} ${project.name}` : '无项目')
    if (!project) return sc

    const wps = await api(token, 'GET', `/workpoints?project_id=${project.id}`)
    const wpList = listOf(wps.json)
    const wp = wpList.find((w) => w.node_type === 'subdivision') || wpList[0]
    step(sc, '取到填报分项', !!wp, wp ? wp.name : '无分项')
    if (!wp) return sc

    const up = await api(token, 'POST', '/images/upload', {
      files: { name: 'e2e-t14.jpg', mimeType: 'image/jpeg', buffer: TINY_JPEG },
      workpoint_id: wp.id,
      project_id: project.id,
      capture_method: 'phone',
      idempotency_key: `t14-${Date.now()}`,
    }, { multipart: true })
    const image = (up.json?.data || [])[0]
    step(sc, '上传现场影像（真实字节，走幂等键）', !!image, `HTTP ${up.status} id=${image?.id || '-'}`)
    if (!image) return sc
    sc.image_id = image.id

    const today = new Date().toISOString().slice(0, 10)
    const created = await api(token, 'POST', '/daily-logs', {
      project_id: project.id,
      workpoint_id: wp.id,
      date: today,
      weather: '晴 30°C',
      construction_part: 'T14 走查-填方工程',
      process: '分层填筑碾压',
      personnel_count: 8,
      machinery_count: 2,
      quantity_done: 320,
      quantity_unit: wp.quantity_unit || 'm³',
      completion_percent: 40,
      daily_output_value: 128000,
      completion: '完成第 2 层填筑，压实度检测合格',
      issues: '',
      next_day_plan: '继续第 3 层填筑',
    })
    const log = created.json?.data
    step(sc, '创建日报草稿', !!log, `HTTP ${created.status} id=${log?.id || '-'}`)
    if (!log) return sc
    sc.log_id = log.id

    const bind = await api(token, 'POST', `/daily-logs/${log.id}/images`, { image_ids: [image.id] })
    step(sc, '把影像绑定到日报（证据链）', bind.ok || bind.json?.code === 200, `HTTP ${bind.status}`)

    const ready = await api(token, 'GET', `/daily-logs/${log.id}/readiness`)
    step(sc, '提交就绪性与缺口可查', ready.ok, JSON.stringify(ready.json?.data || {}).slice(0, 200))

    const submitted = await api(token, 'POST', `/daily-logs/${log.id}/submit`)
    step(sc, '提交复核，状态进入待复核', submitted.json?.data?.status === 'pending_review',
      `status=${submitted.json?.data?.status}`)

    await page.goto(`${BASE}/daily-logs`, { waitUntil: 'domcontentloaded' })
    const seen = await waitForText(page, 'T14 走查-填方工程')
    step(sc, '日报列表出现该记录（界面可回读）', seen)
    await shot(page, sc, 'daily-log-list')

    // AI 观察：挂在影像详情抽屉里（确认动作与"看这一张图"同一上下文）
    await page.goto(`${BASE}/images`, { waitUntil: 'domcontentloaded' })
    await sleep(1500)
    await page.getByRole('tab', { name: /影像检索/ }).click().catch(() => {})
    await sleep(1800)
    const card = page.locator('.MuiCard-root').first()
    const hasCard = await card.isVisible().catch(() => false)
    step(sc, '影像检索网格有影像卡片', hasCard)
    if (hasCard) {
      await card.click()
      const drawerOpen = await waitForText(page, '影像详情', 8000)
      step(sc, '点开影像后抽屉打开', drawerOpen)
      const body = await text(page)
      const honest =
        body.includes('AI 观察与人工确认') &&
        (body.includes('没有 AI 观察记录') || body.includes('识别失败') || body.includes('人工确认值') || body.includes('AI 只给建议'))
      step(sc, '抽屉内 AI 观察面板可见，且未知/失败状态如实呈现', honest, honest ? '' : body.slice(0, 240))
      await shot(page, sc, 'image-drawer-ai')
    }
    sc.ok = sc.steps.every((s) => s.ok)
  } catch (e) {
    step(sc, '场景执行异常', false, e.message)
  } finally {
    await ctx.close()
  }
  return sc
}

async function scenarioReviewerReturn(browser, api, logId) {
  const sc = newScenario('S2', '复核人：证据比对与退回（队列 → 键盘 R → 填原因 → 退回 → 服务端留痕）', 'project_manager(manager)')
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  instrument(ctx, sc)
  const page = watchPageErrors(await ctx.newPage(), sc)
  try {
    await loginUI(page, 'manager', 'mgr123')
    const token = await tokenOf(page)
    await page.goto(`${BASE}/review`, { waitUntil: 'domcontentloaded' })
    step(sc, '复核台加载出待复核条目', await waitForText(page, '正在复核', 20000))
    const body = await text(page)
    step(sc, '队列里能看到技术员刚提交的日报', body.includes('T14 走查-填方工程'))
    step(sc, '证据与产值口径提示可见', body.includes('结构化数据') && body.includes('尚未计入统计'))
    await shot(page, sc, 'review-desk')

    // 队列里可能还有种子日报：必须先**选中自己那一条**再操作，
    // 否则会把退回打在别人的日报上（走查脚本自身也踩过这个坑）
    const queueItem = page.getByTestId(`review-queue-item-${logId}`)
    const hasItem = await queueItem.isVisible().catch(() => false)
    step(sc, '队列中存在目标日报且可选中', hasItem)
    if (!hasItem) return sc
    await queueItem.click()
    await sleep(1500)
    step(sc, '主区详情已切到目标日报', (await text(page)).includes('T14 走查-填方工程'))

    // 键盘可操作：R 打开退回
    await page.locator('body').click({ position: { x: 5, y: 5 } }).catch(() => {})
    await page.keyboard.press('r')
    const dialogOpen = await waitForText(page, '退回日报修改', 8000)
    step(sc, '键盘 R 打开退回对话框（键盘可操作）', dialogOpen)
    if (!dialogOpen) return sc
    await page.getByText('工程量与现场不符', { exact: true }).first().click()
    await shot(page, sc, 'return-dialog')
    const confirm = page.getByRole('button', { name: '确认退回' })
    step(sc, '填原因后「确认退回」按钮可用', await confirm.isEnabled().catch(() => false))
    await confirm.click()

    // 等状态真正落库（界面提示 + 服务端回读），不靠固定 sleep 猜
    let serverStatus = ''
    let lastReturnReason = ''
    for (let i = 0; i < 20; i += 1) {
      await sleep(500)
      const detail = await api(token, 'GET', `/daily-logs/${logId}`)
      serverStatus = detail.json?.data?.status || ''
      lastReturnReason = JSON.stringify(detail.json?.data?.last_return || '')
      if (serverStatus === 'returned') break
    }
    step(sc, '服务端确认状态已退回', serverStatus === 'returned', `status=${serverStatus}`)
    step(sc, '退回原因留痕（技术员能看到）', lastReturnReason.includes('工程量与现场不符'), lastReturnReason.slice(0, 160))
    step(sc, '界面给出退回反馈', (await text(page)).includes('已退回'))
    await shot(page, sc, 'after-return')
    sc.ok = sc.steps.every((s) => s.ok)
  } catch (e) {
    step(sc, '场景执行异常', false, e.message)
  } finally {
    await ctx.close()
  }
  return sc
}

async function scenarioTechnicianResubmit(browser, api, logId) {
  const sc = newScenario('S3', '技术员：看到退回说明并重新提交（T04/T05 保护不丢）', 'technician')
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  instrument(ctx, sc)
  const page = watchPageErrors(await ctx.newPage(), sc)
  try {
    await loginUI(page, 'technician', 'tech123')
    const token = await tokenOf(page)
    await page.goto(`${BASE}/daily-logs/${logId}`, { waitUntil: 'domcontentloaded' })
    const body = (await waitForText(page, '退回', 15000)) ? await text(page) : await text(page)
    step(sc, '技术员能看到退回说明', body.includes('工程量与现场不符'), body.includes('工程量与现场不符') ? '' : body.slice(0, 200))
    await shot(page, sc, 'daily-log-edit')

    const before = await api(token, 'GET', `/daily-logs/${logId}`)
    const beforeVersion = before.json?.data?.version
    // 真实修订：技术员必须改内容再提交（原样重交不算修订），编辑会推进版本
    const patch = await api(token, 'PATCH', `/daily-logs/${logId}`, {
      completion: '已按退回意见补充：第 2 层填筑压实度检测合格（含检测报告编号）',
      personnel_count: 9,
    })
    const editedVersion = patch.json?.data?.version
    step(sc, '技术员按退回意见修订内容（版本推进，不覆盖旧修订）',
      (editedVersion ?? 0) > (beforeVersion ?? 0), `v${beforeVersion} → v${editedVersion}`)
    await page.reload({ waitUntil: 'domcontentloaded' })
    await sleep(2500)
    // 表单内容在 textarea/input 里，innerText 读不到 —— 必须读控件值
    const fieldValues = await page.locator('textarea, input').evaluateAll(
      (els) => els.map((e) => e.value || '').join('\n'),
    )
    step(sc, '修订后页面内容已更新（读控件值，不读 innerText）',
      fieldValues.includes('检测报告编号'), fieldValues.slice(0, 160).replace(/\s+/g, ' '))

    const resubmit = await api(token, 'POST', `/daily-logs/${logId}/submit`)
    const after = resubmit.json?.data
    const status = after?.status || after?.log?.status
    step(sc, '重新提交成功', status === 'pending_review', `status=${status}`)
    const verify = await api(token, 'GET', `/daily-logs/${logId}/verification`)
    step(sc, '留底签名仍可核验（T03 保护不丢）',
      ['intact', 'unsigned'].includes(verify.json?.data?.status),
      `verification=${verify.json?.data?.status}`)
    sc.ok = sc.steps.every((s) => s.ok)
  } catch (e) {
    step(sc, '场景执行异常', false, e.message)
  } finally {
    await ctx.close()
  }
  return sc
}

async function scenarioWarningManage(browser, api) {
  const sc = newScenario('S4', '管理层：定位预警并处置（导入 P6 基线 → 扫描偏差 → 确认知悉 → 留痕）', 'manager(leader)')
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  instrument(ctx, sc)
  const page = watchPageErrors(await ctx.newPage(), sc)
  try {
    await loginUI(page, 'leader', 'leader123')
    const token = await tokenOf(page)
    const { project } = await projectOf(api, token, 'IBETO')

    // 预警来自"计划 vs 实际"的偏差，所以必须先有计划基线。
    // 这里用仓库自带的**样例** XER（tests/fixtures/leki_sample.xer），报告中明确标注为样例数据。
    const xerPath = process.env.ZHIMOU_E2E_XER
      || path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../../backend/tests/fixtures/leki_sample.xer')
    if (fs.existsSync(xerPath)) {
      const imp = await api(token, 'POST', '/p6/imports', {
        file: { name: 'leki_sample.xer', mimeType: 'application/octet-stream', buffer: fs.readFileSync(xerPath) },
        project_id: project.id,
      }, { multipart: true })
      step(sc, '导入 P6 计划基线（样例 XER，非真实项目数据）', imp.status === 201 || imp.ok,
        `HTTP ${imp.status} tasks=${imp.json?.data?.task_count ?? imp.json?.data?.tasks ?? '?'}`)
    } else {
      step(sc, '找到 P6 样例基线文件', false, xerPath)
    }

    const scan = await api(token, 'POST', '/warnings/scan', { project_id: project.id, cutoff_mode: 'strict' })
    let ids = scan.json?.data?.warning_ids || []
    step(sc, '未对齐时扫描：只报事实，不凭空发明预警', scan.ok,
      `HTTP ${scan.status} created=${scan.json?.data?.created} ids=${ids.length}`)

    // P6 规定动作：导入 → **对齐到分项** → 偏差。
    // 预警规则里「应报未报/证据不足」以"作业已对齐分项"为前提（不猜未对齐的作业），
    // 所以这里必须真的做一次对齐，否则扫描结果永远是 0 条 —— 不是缺陷，是数据前置条件。
    const tasksRes = await api(token, 'GET', `/p6/tasks?project_id=${project.id}&aligned=no`)
    const unaligned = listOf(tasksRes.json)
    const wpsRes = await api(token, 'GET', `/workpoints?project_id=${project.id}`)
    const wpList = listOf(wpsRes.json)
    const alignItems = unaligned.slice(0, 2)
      .map((t, i) => (wpList[i] ? { task_id: t.id, workpoint_id: wpList[i].id, excluded: false } : null))
      .filter(Boolean)
    if (alignItems.length) {
      const al = await api(token, 'POST', '/p6/alignments', { items: alignItems })
      step(sc, 'P6 作业对齐到分项（规定动作）', al.ok || al.json?.code === 200,
        `HTTP ${al.status} 对齐 ${alignItems.length} 条`)
      const scan2 = await api(token, 'POST', '/warnings/scan', { project_id: project.id, cutoff_mode: 'strict' })
      ids = scan2.json?.data?.warning_ids || []
      step(sc, '对齐后扫描产生预警', ids.length > 0,
        `created=${scan2.json?.data?.created} updated=${scan2.json?.data?.updated} ids=${ids.length}`)
    } else {
      step(sc, '取到未对齐的 P6 作业', false, `未对齐列表 ${unaligned.length} 条`)
    }

    await page.goto(`${BASE}/warnings`, { waitUntil: 'domcontentloaded' })
    let loaded = await waitForText(page, '预警处置台', 20000)
    if (!loaded) {
      // 懒加载路由偶发首次未渲染：重载一次并留证（不掩盖成"通过"）
      sc.jsErrors.push('首次进入 /warnings 未在 20s 内渲染，已重载')
      await page.reload({ waitUntil: 'domcontentloaded' })
      loaded = await waitForText(page, '预警处置台', 20000)
    }
    step(sc, '预警处置台加载', loaded, loaded ? '' : `页面文本：${(await text(page)).slice(0, 120)}`)
    const scanBtn = page.getByRole('button', { name: /扫描计划偏差/ })
    step(sc, '管理层可见且可点「扫描计划偏差」', await scanBtn.isEnabled().catch(() => false))
    await scanBtn.click().catch(() => {})
    await sleep(2500)
    step(sc, '界面扫描不报错、不造重复', !(await text(page)).includes('扫描失败'))
    const deskBody = await text(page)
    step(sc, '证据不足单独标注（不与实际落后混计）',
      deskBody.includes('证据不足') || deskBody.includes('未报'), deskBody.slice(0, 160).replace(/\s+/g, ' '))
    await shot(page, sc, 'warning-desk')

    if (ids.length === 0) {
      step(sc, '扫描产生预警条目', false, '未产生预警，无处置对象')
      return sc
    }
    const ack = await api(token, 'POST', `/warnings/${ids[0]}/transition?project_id=${project.id}`, {
      action: 'acknowledge', note: 'T14 走查：已确认知悉',
    })
    step(sc, '确认知悉并写入处置留痕', ack.ok || ack.json?.code === 200,
      `HTTP ${ack.status} status=${ack.json?.data?.status}`)
    await page.reload({ waitUntil: 'domcontentloaded' })
    await sleep(2000)
    const body = await text(page)
    step(sc, '刷新后界面显示已确认与处置轨迹', body.includes('已确认') && body.includes('确认知悉'))
    await shot(page, sc, 'warning-after-ack')
    sc.ok = sc.steps.every((s) => s.ok)
  } catch (e) {
    step(sc, '场景执行异常', false, e.message)
  } finally {
    await ctx.close()
  }
  return sc
}

async function scenarioWarningReadonly(browser) {
  const sc = newScenario('S4b', '项目经理：预警只读边界与权限一致性（按钮不得点了才 403）', 'project_manager(manager)')
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  instrument(ctx, sc)
  const page = watchPageErrors(await ctx.newPage(), sc)
  try {
    await loginUI(page, 'manager', 'mgr123')
    await page.goto(`${BASE}/warnings`, { waitUntil: 'domcontentloaded' })
    await waitForText(page, '预警', 15000)
    await sleep(1200)
    const body = await text(page)
    step(sc, '项目经理可查看预警处置台', body.includes('预警'))
    step(sc, '明确提示"需要管理层权限（当前角色只读）"', body.includes('需要管理层权限（当前角色只读）'))
    const scanBtn = page.getByRole('button', { name: /扫描计划偏差/ })
    step(sc, '「扫描计划偏差」对项目经理禁用', !(await scanBtn.isEnabled().catch(() => true)))
    const actionBtns = page.getByRole('button', { name: /确认知悉|开始处置|提交复查|复查通过并关闭|判为误报/ })
    const n = await actionBtns.count()
    let anyEnabled = false
    for (let i = 0; i < n; i += 1) if (await actionBtns.nth(i).isEnabled().catch(() => false)) anyEnabled = true
    step(sc, '处置按钮全部禁用（不出现"点了才 403"）', !anyEnabled, `处置按钮 ${n} 个`)
    await shot(page, sc, 'warning-readonly')
    sc.ok = sc.steps.every((s) => s.ok)
  } catch (e) {
    step(sc, '场景执行异常', false, e.message)
  } finally {
    await ctx.close()
  }
  return sc
}

async function scenarioReportPublish(browser, api) {
  const sc = newScenario('S5', '报表：生成 → 发布 → 来源可回读；资料员写权限边界同期核验', 'project_manager(manager) + documenter(docs)')
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  instrument(ctx, sc)
  const page = watchPageErrors(await ctx.newPage(), sc)
  try {
    await loginUI(page, 'manager', 'mgr123')
    const token = await tokenOf(page)
    const { project } = await projectOf(api, token, 'IBETO')

    await page.goto(`${BASE}/project-control/reports`, { waitUntil: 'domcontentloaded' })
    await sleep(3000)
    step(sc, '报表页加载（/project-control/reports）', (await text(page)).includes('报'))
    await shot(page, sc, 'report-page')

    const weekStart = (() => {
      const d = new Date(); const day = (d.getDay() + 6) % 7
      d.setDate(d.getDate() - day); return d.toISOString().slice(0, 10)
    })()
    const genBtn = page.getByRole('button', { name: /生成.*周报草稿/ }).first()
    if (await genBtn.isVisible().catch(() => false) && await genBtn.isEnabled().catch(() => false)) {
      await genBtn.click()
      await sleep(3500)
      step(sc, '界面「生成周报草稿」可点且不报错', !(await text(page)).includes('失败'))
    } else {
      step(sc, '界面生成按钮可用', false, '未匹配到可用按钮文案')
    }
    await shot(page, sc, 'report-generated')

    const gen = await api(token, 'POST', '/reports/weekly/generate', {
      week_start: weekStart, project_id: project.id, regenerate: true,
    })
    const report = gen.json?.data
    step(sc, '周报生成成功', gen.ok || !!report, `HTTP ${gen.status}`)
    const reportId = report?.id || report?.report_id
    if (!reportId) return sc

    const src = await api(token, 'GET', `/reports/weekly/${reportId}/sources`)
    const integ = await api(token, 'GET', `/reports/weekly/${reportId}/integrity`)
    const items = listOf(src.json)
    step(sc, '报告来源清单可回读', src.ok, `来源 ${items.length} 条`)
    const verdict = integ.json?.data?.verdict
    step(sc, '完整性判定返回且不谎报通过', ['intact', 'changed', 'unverifiable'].includes(verdict), `verdict=${verdict}`)

    const submit = await api(token, 'POST', `/reports/weekly/${reportId}/submit`)
    step(sc, '报表发布（提交）成功', submit.ok || submit.json?.code === 200, `HTTP ${submit.status} ${submit.json?.message || ''}`)

    // 界面上打开该报告 → 来源面板（T13 的可追溯性必须能在界面看到）
    await page.goto(`${BASE}/project-control/reports`, { waitUntil: 'domcontentloaded' })
    await sleep(3000)
    const listItem = page.getByText(new RegExp(weekStart)).first()
    await listItem.click().catch(() => {})
    await sleep(2500)
    const pageBody = await text(page)
    step(sc, '报表页显示「数据来源与完整性」面板', pageBody.includes('数据来源与完整性'), pageBody.slice(0, 200))
    await shot(page, sc, 'report-sources-panel')
    sc.ok = sc.steps.every((s) => s.ok)
  } catch (e) {
    step(sc, '场景执行异常', false, e.message)
  } finally {
    await ctx.close()
  }
  return sc
}

async function scenarioDocumenterReadonly(browser, api) {
  const sc = newScenario('S5b', '资料员：报表可读、发布被权限矩阵拦截（T14 验收条目与既有裁决的冲突如实记录）', 'documenter(docs)')
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  instrument(ctx, sc)
  const page = watchPageErrors(await ctx.newPage(), sc)
  try {
    await loginUI(page, 'docs', 'docs123')
    const token = await tokenOf(page)
    const { project } = await projectOf(api, token, 'IBETO')
    await page.goto(`${BASE}/project-control/reports`, { waitUntil: 'domcontentloaded' })
    await sleep(2500)
    step(sc, '资料员可读报表页', (await text(page)).includes('报'))
    await shot(page, sc, 'documenter-reports')

    const weekStart = (() => {
      const d = new Date(); const day = (d.getDay() + 6) % 7
      d.setDate(d.getDate() - day); return d.toISOString().slice(0, 10)
    })()
    const docsGen = await api(token, 'POST', '/reports/weekly/generate', {
      week_start: weekStart, project_id: project.id, regenerate: false,
    })
    step(sc, '资料员发布被拦截（403，符合 2026-09-20 裁决）',
      docsGen.status === 403 || docsGen.json?.code === 403,
      `HTTP ${docsGen.status} ${docsGen.json?.message || ''}`)
    step(sc, '冲突已记录：T14 验收写"资料员发布报告"，权限矩阵为只读',
      docsGen.status === 403, '需业务裁决：改权限矩阵，或把验收条目改为项目经理发布')
    sc.ok = sc.steps.every((s) => s.ok)
  } catch (e) {
    step(sc, '场景执行异常', false, e.message)
  } finally {
    await ctx.close()
  }
  return sc
}

async function scenarioProjectSwitch(browser, api) {
  const sc = newScenario('S6', '跨项目切换不串详情', 'admin')
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  instrument(ctx, sc)
  const page = watchPageErrors(await ctx.newPage(), sc)
  try {
    await loginUI(page, 'admin', 'admin123')
    const token = await tokenOf(page)
    const { list } = await projectOf(api, token, 'IBETO')
    step(sc, '管理员可见多个项目', list.length >= 2, `${list.length} 个`)
    if (list.length < 2) return sc

    const select = page.locator('.MuiSelect-select').first()
    step(sc, '顶栏项目切换器可用', await select.isVisible().catch(() => false))
    const picked = list.slice(0, 2)
    const leaked = []
    for (const p of picked) {
      await select.click()
      await sleep(500)
      await page.getByRole('option', { name: new RegExp(p.name.slice(0, 6)) }).first().click().catch(() => {})
      await sleep(2000)
      await page.goto(`${BASE}/project-control/ledger`, { waitUntil: 'domcontentloaded' })
      await sleep(2500)
      const body = await text(page)
      const others = picked.filter((q) => q.id !== p.id).map((q) => q.name)
      const hit = others.filter((name) => body.includes(name))
      if (hit.length) leaked.push(`${p.code}→${hit.join('/')}`)
      await shot(page, sc, `switch-${p.code || picked.indexOf(p)}`)
    }
    step(sc, '切换项目后页面不出现其它项目名', leaked.length === 0, leaked.join('；') || '无串扰')
    sc.ok = sc.steps.every((s) => s.ok)
  } catch (e) {
    step(sc, '场景执行异常', false, e.message)
  } finally {
    await ctx.close()
  }
  return sc
}

async function scenarioMobile(browser) {
  const sc = newScenario('S7', '手机入口：窄屏可登录、可采集（浏览器模拟窄屏，非真机验收）', 'technician')
  const ctx = await browser.newContext({
    viewport: { width: 390, height: 844 },
    userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1',
    isMobile: true,
    hasTouch: true,
  })
  instrument(ctx, sc)
  const page = watchPageErrors(await ctx.newPage(), sc)
  try {
    await page.goto(`${BASE}/mobile/`, { waitUntil: 'domcontentloaded' })
    await sleep(2500)
    const body = await text(page)
    step(sc, '手机端入口可加载', body.length > 0, body.slice(0, 100).replace(/\s+/g, ' '))
    await shot(page, sc, 'mobile-entry')

    const inputs = page.locator('input')
    step(sc, '手机端有登录表单', (await inputs.count()) >= 2, `${await inputs.count()} 个输入框`)
    await inputs.nth(0).fill('technician')
    await inputs.nth(1).fill('tech123')
    await page.getByRole('button', { name: /登\s*录/ }).first().click()
    await sleep(3500)
    const after = await text(page)
    step(sc, '手机端登录成功并进入采集界面', after.includes('采集') || after.includes('今日待填'), after.slice(0, 140).replace(/\s+/g, ' '))
    step(sc, '手机端展示当前项目（不串项目）', after.includes('伊贝托') || after.includes('IBETO') || after.includes('当前项目'))
    await shot(page, sc, 'mobile-after-login')
    sc.ok = sc.steps.every((s) => s.ok)
  } catch (e) {
    step(sc, '场景执行异常', false, e.message)
  } finally {
    await ctx.close()
  }
  return sc
}

/* ───────────────────────── 主流程 ───────────────────────── */

const SCENARIOS = {
  S1: (b, api) => scenarioTechnicianSubmit(b, api),
  S2: (b, api, logId) => (logId ? scenarioReviewerReturn(b, api, logId) : skipScenario('S2', '复核人：证据比对与退回', 'S1 未产生日报')),
  S3: (b, api, logId) => (logId ? scenarioTechnicianResubmit(b, api, logId) : skipScenario('S3', '技术员：重新提交', 'S1 未产生日报')),
  S4: (b, api) => scenarioWarningManage(b, api),
  S4b: (b) => scenarioWarningReadonly(b),
  S5: (b, api) => scenarioReportPublish(b, api),
  S5b: (b, api) => scenarioDocumenterReadonly(b, api),
  S6: (b, api) => scenarioProjectSwitch(b, api),
  S7: (b) => scenarioMobile(b),
}

async function main() {
  assertIsDisposableTarget()
  fs.mkdirSync(SHOTS, { recursive: true })
  console.log(`\n=== T14 岗位走查 ===\n目标：${BASE}\n留证：${OUT}${ONLY.length ? `\n仅跑：${ONLY.join(',')}` : ''}\n`)

  const browser = await chromium.launch()
  const ctx0 = await browser.newContext()
  const api = makeApi(ctx0)
  let logId = null

  try {
    const order = ONLY.length ? ONLY : Object.keys(SCENARIOS)
    for (const id of order) {
      const runner = SCENARIOS[id]
      if (!runner) { console.log(`  ⚠️ 未知场景 ${id}`); continue }
      const sc = await runner(browser, api, logId)
      if (id === 'S1' && sc?.log_id) logId = sc.log_id
    }
  } finally {
    await ctx0.close()
    await browser.close()
  }

  report.finished_at = new Date().toISOString()
  const total = report.scenarios.length
  const passed = report.scenarios.filter((s) => s.ok).length
  report.summary = { total, passed, failed: total - passed }
  fs.mkdirSync(OUT, { recursive: true })
  fs.writeFileSync(path.join(OUT, 'walkthrough-report.json'), JSON.stringify(report, null, 2), 'utf8')

  console.log(`\n=== 结果：${passed}/${total} 场景通过 ===`)
  for (const s of report.scenarios) {
    console.log(`${s.ok ? '✅' : '❌'} ${s.id} ${s.title}`)
    for (const st of s.steps.filter((x) => !x.ok)) console.log(`     ↳ 失败：${st.desc} — ${st.detail}`)
    if (s.net?.length) {
      console.log(`     ↳ 写请求/失败响应：${s.net.map((n) => `${n.method} ${n.url} → ${n.status}`).join('; ')}`)
    }
  }
  console.log(`\n报告：${path.join(OUT, 'walkthrough-report.json')}`)
  process.exitCode = passed === total ? 0 : 1
}

await main()
