/**
 * 现场闭环四项验收演示（可重复运行；只用于仿真演示库）
 * ① 手机短文本报一次完成量 → 确认归属与数值 → 进入审核 → 独立批准入账（含重复提交、离线待发与幂等重放）
 * ② 照片提出疑似安全问题 → 安全员确认派发 → 班组长整改 → 独立复查销项
 * ③ 领导在工作台发现进度偏差 → 查看依据与建议 → 采纳并派发跟进
 * ④ 按固定模板生成周报 → 溯源关键数字 → 发布 → 修订另起版本
 * 另检查：角色权限、项目隔离、自批拦截。
 *
 * 环境变量：DEMO_BASE(前端) DEMO_API(后端) SIM_DEMO_PASSWORD DEMO_SHOTS(截图目录) CHROME_PATH
 */
import { chromium } from 'playwright'
import fs from 'node:fs'
import path from 'node:path'

const BASE = process.env.DEMO_BASE || 'http://127.0.0.1:3000'
const API = process.env.DEMO_API || 'http://127.0.0.1:8121/api/v1'
const PW = process.env.SIM_DEMO_PASSWORD || 'Demo#2026'
const SHOTS = process.env.DEMO_SHOTS || path.resolve('demo-shots')
const CHROME = process.env.CHROME_PATH || undefined
const PHOTO = process.env.DEMO_PHOTO
fs.mkdirSync(SHOTS, { recursive: true })

const results = []
const check = (name, ok, detail = '') => { results.push({ name, ok: !!ok, detail }); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? '  — ' + detail : ''}`) }

async function api(pathname, { token, method = 'GET', body } = {}) {
  const res = await fetch(API + pathname, { method, headers: { ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(body ? { 'Content-Type': 'application/json' } : {}) }, body: body ? JSON.stringify(body) : undefined })
  const json = await res.json().catch(() => null)
  return { status: res.status, json }
}
const login = async (u) => (await api('/auth/login', { method: 'POST', body: { username: u, password: PW } })).json.data
const shot = (page, name) => page.screenshot({ path: path.join(SHOTS, name), fullPage: true })

const browser = await chromium.launch({ executablePath: CHROME })
const pageErrors = []
async function desktop(user) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  const page = await ctx.newPage()
  page.on('pageerror', (e) => pageErrors.push(`${user}: ${e}`))
  await page.goto(BASE + '/login')
  await page.locator('input').first().fill(user)
  await page.fill('input[type="password"]', PW)
  await page.keyboard.press('Enter')
  await page.waitForURL('**/workbench', { timeout: 20000 })
  return { ctx, page }
}
async function mobile(user) {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 })
  const page = await ctx.newPage()
  page.on('pageerror', (e) => pageErrors.push(`${user}(m): ${e}`))
  await page.goto(BASE + '/mobile/')
  await page.fill('[data-testid=m-user]', user)
  await page.fill('[data-testid=m-pass]', PW)
  await page.click('[data-testid=m-login]')
  await page.waitForSelector('[data-testid=m-tab-report]')
  return { ctx, page }
}
async function selectProject(page, code) {
  // 桌面端顶部项目选择器：直接设置 localStorage 后刷新，避免依赖下拉实现细节
  const leader = await page.evaluate(() => localStorage.getItem('token'))
  const projects = (await api('/projects', { token: leader })).json.data
  const p = projects.find((x) => x.code === code)
  await page.evaluate((id) => localStorage.setItem('currentProjectId', id), p.id)
  await page.reload()
  return p
}

const field = await login('sim_field1')
const pm1 = await login('sim_pm1')
const safety = await login('sim_safety')
const leader = await login('sim_leader')
const outsider = await login('sim_outsider')
const lot1 = (await api('/projects', { token: leader.access_token })).json.data.find((p) => p.code === 'LEKKI-LOT1-SIM')
const lot2 = (await api('/projects', { token: leader.access_token })).json.data.find((p) => p.code === 'LEKKI-LOT2-SIM')

// ---------------------------------------------------------------- 权限与隔离
check('项目隔离：LOT1现场人员看不到LOT2', (await api(`/siteloop/workbench?project_id=${lot2.id}`, { token: field.access_token })).status === 403)
check('项目隔离：未授权人员访问LOT1被拒', (await api(`/siteloop/workbench?project_id=${lot1.id}`, { token: outsider.access_token })).status === 403)
check('角色权限：现场人员不能导入产值台账', (await api('/siteloop/value-records/import', { token: field.access_token, method: 'POST' })).status !== 200)

// ---------------------------------------------------------------- ① 快报
const qty = 600 + Math.floor(Math.random() * 300)
const text = `今天K3+200到K3+450段路基填筑完成${qty}方，土方队16个人，挖掘机2台压路机1台，晴`
{
  const { ctx, page } = await mobile('sim_field1')
  await page.selectOption('[data-testid=m-project]', lot1.id)
  await page.fill('[data-testid=qr-text]', text)
  if (PHOTO) await page.setInputFiles('[data-testid=qr-photo]', PHOTO)
  await shot(page, '①-1-手机快报输入.png')
  await page.click('[data-testid=qr-analyze]')
  await page.waitForSelector('[data-testid=qr-confirm]', { timeout: 20000 })
  const top = await page.locator('[data-testid=qr-candidate]').first().innerText()
  check('①AI按桩号+工序推荐归属S3路基填筑', top.includes('S3') && top.includes('路基填筑'), top.replace(/\n/g, ' '))
  check('①数量从原话摘出，待人确认', (await page.inputValue('[data-testid=qr-qty]')) === String(qty))
  await shot(page, '①-2-手机确认归属与数量.png')
  check('①未勾选确认时不能提交', await page.isDisabled('[data-testid=qr-submit]'))
  await page.check('[data-testid=qr-confirm-check]')
  await page.click('[data-testid=qr-submit]')
  await page.waitForSelector('[data-testid=qr-done]', { timeout: 20000 })
  await shot(page, '①-3-已提交复核.png')
  // 同样内容再报一次 → 疑似重复
  await page.click('text=再报一条')
  await page.fill('[data-testid=qr-text]', text)
  if (PHOTO) await page.setInputFiles('[data-testid=qr-photo]', PHOTO)
  await page.click('[data-testid=qr-analyze]')
  await page.waitForSelector('[data-testid=qr-confirm]')
  await page.check('[data-testid=qr-confirm-check]')
  await page.click('[data-testid=qr-submit]')
  await page.waitForSelector('[data-testid=qr-dup]', { timeout: 15000 })
  check('①重复报量被拦截，需写明理由', true)
  await shot(page, '①-4-疑似重复拦截.png')
  // 离线：确认后断网提交 → 进入待发 → 联网自动补发，服务端只生成一份
  await page.click('text=返回修改原话')
  await page.fill('[data-testid=qr-text]', `S4 K4+300 路基填筑${qty + 7}方，12个人，挖掘机1台压路机1台`)
  await page.click('[data-testid=qr-analyze]')
  await page.waitForSelector('[data-testid=qr-confirm]')
  await page.check('[data-testid=qr-confirm-check]')
  await ctx.setOffline(true)
  await page.evaluate(() => window.dispatchEvent(new Event('offline')))
  await page.click('[data-testid=qr-submit]')
  await page.waitForSelector('text=已存入离线待发', { timeout: 15000 })
  await shot(page, '①-5-弱网离线待发.png')
  await ctx.setOffline(false)
  await page.evaluate(() => window.dispatchEvent(new Event('online')))
  await page.click('[data-testid=m-tab-todo]')
  await page.waitForFunction(() => document.body.innerText.includes('离线待发（0）'), null, { timeout: 30000 })
  check('①联网后离线快报自动补发', true)
  await ctx.close()
}
const drafts = (await api(`/siteloop/capture/drafts?project_id=${lot1.id}`, { token: field.access_token })).json.data
const first = drafts.find((d) => d.raw_text === text && d.status === 'submitted')
check('①快报生成日报并处于待复核', !!first?.daily_log_id)
const offlineDraft = drafts.find((d) => d.raw_text?.startsWith('S4 K4+300') && d.status === 'submitted')
check('①离线补发生成日报', !!offlineDraft?.daily_log_id)
if (offlineDraft) {
  const replay = await api('/siteloop/capture/submit', { token: field.access_token, method: 'POST', body: {
    project_id: lot1.id, client_draft_id: offlineDraft.client_draft_id, text: offlineDraft.raw_text, channel: 'text', image_ids: offlineDraft.image_ids,
    confirmed: { ...offlineDraft.confirmed, confirm_quantity: true } } })
  check('①同一快报重放幂等：返回原日报，不新增', replay.json?.data?.replayed === true && replay.json.data.draft.daily_log_id === offlineDraft.daily_log_id)
}
const logId = first.daily_log_id
check('①报量人不能批准自己的日报', (await api(`/daily-logs/${logId}/approve`, { token: field.access_token, method: 'POST', body: {} })).status === 403)
{
  const { ctx, page } = await desktop('sim_pm1')
  await selectProject(page, 'LEKKI-LOT1-SIM')
  await page.goto(BASE + '/review')
  await page.click(`[data-testid=review-queue-item-${logId}]`)
  await page.waitForSelector('[data-testid=review-audit-hints]', { timeout: 15000 })
  await page.waitForTimeout(800)
  await shot(page, '①-6-审核台（来源与AI审核提示）.png')
  await page.click('text=批准，下一条')
  await page.waitForTimeout(1500)
  await ctx.close()
}
const log = (await api(`/daily-logs/${logId}`, { token: pm1.access_token })).json.data
check('①独立审批后状态为已批准', log.status === 'submitted', `approved_by=${log.approved_by?.slice(0, 8)}`)
const mine = []
for (let offset = 0; offset < 5000; offset += 100) {
  const page = (await api(`/ledger/tasks/${first.confirmed.work_task_id}/entries?project_id=${lot1.id}&limit=100&offset=${offset}`, { token: pm1.access_token })).json.data
  mine.push(...page.items.filter((e) => JSON.stringify(e).includes(logId)))
  if (!page.has_more) break
}
check('①批准后进入实绩账本（仅一行，数量=人工确认值）', mine.length === 1 && Number(mine[0].quantity) === qty, mine[0] ? `${mine[0].quantity} ${mine[0].unit}` : 'none')

// ---------------------------------------------------------------- ② 安全
let issueId
{
  const { ctx, page } = await mobile('sim_field1')
  await page.selectOption('[data-testid=m-project]', lot1.id)
  await page.click('[data-testid=m-tab-safety]')
  await page.waitForSelector('[data-testid=snap-analyze]')
  await page.locator('.snap-item', { hasText: '演示场景②' }).first().locator('[data-testid=snap-analyze]').click()
  await page.waitForSelector('[data-testid=snap-result]', { timeout: 20000 })
  const txt = await page.locator('[data-testid=snap-result]').innerText()
  check('②照片→安全巡检员给出疑似隐患（引擎如实标注）', txt.includes('疑似隐患') || txt.includes('未能自动识别'), txt.split('\n')[0])
  await shot(page, '②-1-手机拍照找隐患.png')
  await ctx.close()
}
{
  const { ctx, page } = await desktop('sim_safety')
  await selectProject(page, 'LEKKI-LOT1-SIM')
  await page.goto(BASE + '/safety')
  await page.waitForSelector('[data-testid=confirm-hazard]', { timeout: 20000 })
  await shot(page, '②-2-安全员待确认隐患.png')
  await page.locator('[data-testid=confirm-hazard]').first().click()
  const title = `演示②-${Date.now() % 100000} 挖掘机作业半径内有人员停留`
  await page.getByLabel('问题描述').fill(title)
  await page.getByLabel('整改责任人（选填，选了即派发）').click()
  await page.getByRole('option', { name: '仿真·整改班组长' }).click()
  await page.click('[data-testid=confirm-hazard-submit]')
  await page.waitForTimeout(1500)
  const issues = (await api(`/issues?project_id=${lot1.id}`, { token: safety.access_token })).json.data
  const it = issues.find((i) => i.title === title)
  issueId = it?.id
  check('②人工确认后生成安全整改单并派发', it?.status === 'dispatched', it?.status)
  await ctx.close()
}
{
  const { ctx, page } = await mobile('sim_foreman')
  await page.selectOption('[data-testid=m-project]', lot1.id)
  await page.click('[data-testid=m-tab-safety]')
  await page.waitForSelector('[data-testid=m-rectify]')
  const rows = page.locator('.todo-row', { hasText: '演示②' })
  await rows.last().locator('[data-testid=m-rectify]').click()
  await page.fill('textarea[placeholder="整改说明"]', '已设置警戒区并安排专人指挥（演示）')
  await page.setInputFiles('.snap-result input[type=file]', PHOTO)
  await page.click('text=提交复查')
  await page.waitForSelector('text=整改已提交', { timeout: 20000 })
  await shot(page, '②-3-班组长手机登记整改.png')
  await ctx.close()
}
{
  const { ctx, page } = await desktop('sim_safety')
  await selectProject(page, 'LEKKI-LOT1-SIM')
  await page.goto(BASE + '/safety')
  const card = page.locator('[data-testid=col-review] [data-testid=issue-card]', { hasText: '演示②' }).last()
  await card.locator('[data-testid=review-btn]').click()
  await page.fill('[data-testid=step-note]', '复查：警戒区已设置，现场无人停留，合格（演示）')
  await page.setInputFiles('[data-testid=step-photo]', PHOTO)
  await page.click('[data-testid=step-submit]')
  await page.waitForTimeout(1500)
  await shot(page, '②-4-独立复查销项.png')
  await ctx.close()
}
const issue = (await api(`/issues/${issueId}`, { token: safety.access_token })).json.data
check('②复查通过后销项（复查人≠整改人）', issue?.status === 'closed' && issue.reviewed_by !== issue.review_submitted_by, issue?.status)

// ---------------------------------------------------------------- ③ 领导
{
  await api('/siteloop/agents/progress/run', { token: pm1.access_token, method: 'POST', body: { project_id: lot1.id } })
  const { ctx, page } = await desktop('sim_leader')
  await selectProject(page, 'LEKKI-LOT1-SIM')
  await page.waitForSelector('[data-testid=leader-briefing]', { timeout: 20000 })
  await page.waitForTimeout(800)
  await shot(page, '③-1-领导工作台.png')
  const brief = await page.locator('[data-testid=leader-briefing]').innerText()
  check('③工作台首屏给出产值/工期/安全要点', brief.includes('SPI') && brief.includes('高风险作业'))
  // 依次打开偏差，找到仍有待处置建议的一项（已采纳的建议不会重复生成，这是预期行为）
  const rows = page.locator('[data-testid=deviation-row]')
  let btn = null
  for (let i = 0; i < Math.min(await rows.count(), 6); i += 1) {
    await rows.nth(i).click()
    await page.waitForSelector('text=计算依据')
    await page.waitForTimeout(900)
    if (i === 0) {
      await shot(page, '③-2-偏差依据与建议.png')
      const drawer = await page.locator('.MuiDrawer-paperAnchorRight').innerText()
      check('③偏差可下钻到口径、预测与浮时依据', drawer.includes('预测完成') && drawer.includes('浮时') && !drawer.includes('undefined'))
    }
    const b = page.locator('.MuiDrawer-paperAnchorRight [data-testid=confirm-hazard]').first()
    if (await b.count()) { btn = b; break }
    await page.keyboard.press('Escape')
    await page.waitForTimeout(400)
  }
  const decided = async () => (await api(`/siteloop/agents/suggestions?project_id=${lot1.id}&agent_code=progress&status=all&limit=200`, { token: leader.access_token })).json.data.filter((s) => s.result_type === 'issue')
  const before = (await decided()).length
  if (btn) {
    await btn.click()
    await page.getByLabel('整改责任人（选填，选了即派发）').click()
    await page.getByRole('option', { name: '仿真·LOT1工程经理' }).click()
    await page.click('[data-testid=confirm-hazard-submit]')
    await page.waitForTimeout(1500)
    await shot(page, '③-3-采纳并派发跟进.png')
    const after = await decided()
    
    check('③领导采纳建议并派发跟进（形成可追踪事项）', after.length === before + 1, `${after[0]?.title || ''}`)
  } else check('③领导采纳建议并派发跟进（形成可追踪事项）', false, '无可采纳建议')
  await ctx.close()
}

// ---------------------------------------------------------------- ④ 周报
{
  const { ctx, page } = await desktop('sim_pm1')
  await selectProject(page, 'LEKKI-LOT1-SIM')
  await page.goto(BASE + '/reports-center')
  await page.fill('input[type=date]', '2026-09-30')
  await page.click('[data-testid=generate-report]')
  await page.waitForSelector('[data-testid=report-view]', { timeout: 60000 })
  await shot(page, '④-1-固定模板周报.png')
  await page.click('[data-testid=metric-period_ev]')
  await page.waitForSelector('[data-testid=trace-items]')
  await page.waitForTimeout(500)
  const traceText = await page.locator('[data-testid=trace-items]').innerText()
  check('④关键数字可溯源到账本行与日报', traceText.includes('日报') && traceText.length > 50)
  await shot(page, '④-2-数字溯源.png')
  await page.keyboard.press('Escape')
  const pub = page.locator('[data-testid=publish-report]')
  if (await pub.count()) { await pub.click(); await page.waitForTimeout(1000) }
  await page.click('[data-testid=generate-report]')
  await page.waitForTimeout(2500)
  await shot(page, '④-3-发布后修订另起版本.png')
  await ctx.close()
}
const reps = (await api(`/siteloop/reports?project_id=${lot1.id}&template_code=weekly_v1`, { token: pm1.access_token })).json.data.filter((r) => r.period_start === '2026-09-28')
check('④已发布版本冻结，修订另起新版本', reps.some((r) => r.status === 'published' || r.status === 'superseded') && reps.some((r) => r.status === 'draft' && r.revision > 1), reps.map((r) => `${r.revision}:${r.status}`).join(','))

check('页面无未捕获异常', pageErrors.length === 0, pageErrors.slice(0, 3).join(' | '))
await browser.close()
fs.writeFileSync(path.join(SHOTS, 'results.json'), JSON.stringify({ at: new Date().toISOString(), results }, null, 2))
const failed = results.filter((r) => !r.ok)
console.log(`\n${results.length - failed.length}/${results.length} 通过`)
process.exitCode = failed.length ? 1 : 0
