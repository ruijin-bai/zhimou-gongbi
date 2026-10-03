/**
 * 前端启动冒烟（真实浏览器）：桌面入口 + 手机入口都必须真正渲染出来
 *
 * ## 为什么必须有这一个
 * T14 走查发现：`npm run build` 成功、tsc/单测/可达性检查全绿、HTTP 200、HTML 也正常，
 * 但页面是**白屏** —— manualChunks 造成产物 chunk 循环，浏览器执行时报
 * `Cannot access 'Ht' before initialization`。
 * 凡是"不带浏览器"的检查都不可能发现它。所以这里用真实浏览器断言"应用起来了"：
 * 桌面 `/login` 必须出现登录表单；手机 `/mobile/` 必须出现可交互内容。
 *
 * 这是**只读**检查：只加载页面、不提交任何业务表单。
 *
 * 用法（先起一个服务该产物的静态服务器）：
 *   WB_BASE=http://127.0.0.1:4173 node tools/e2e/smoke-app-boot.mjs
 */
import { chromium } from 'playwright'

const BASE = process.env.WB_BASE || 'http://127.0.0.1:4173'
const failures = []

async function checkPage(page, url, label, assert) {
  const errors = []
  const onError = (e) => errors.push(e.message.split('\n')[0])
  page.on('pageerror', onError)
  const res = await page.goto(url, { waitUntil: 'domcontentloaded' })
  await page.waitForTimeout(2500)
  const body = (await page.locator('body').innerText().catch(() => '')) || ''
  const detail = await assert().catch((e) => { errors.push(e.message.split('\n')[0]); return false })
  page.off('pageerror', onError)
  const ok = res?.status() === 200 && errors.length === 0 && detail !== false
  if (!ok) failures.push(`${label}: HTTP ${res?.status()} errors=${errors.join(' | ')} body=${body.slice(0, 120).replace(/\s+/g, ' ')}`)
  console.log(`${ok ? '✅' : '❌'} ${label}（HTTP ${res?.status()}，文本 ${body.length} 字）${ok ? '' : ` → ${failures.at(-1)}`}`)
  return ok
}

const browser = await chromium.launch()

const desktop = await browser.newContext({ viewport: { width: 1440, height: 900 } })
const p1 = await desktop.newPage()
await checkPage(p1, `${BASE}/login`, '桌面 /login 应用启动 + 登录表单', async () => {
  const n = await p1.locator('input').count()
  if (n < 2) throw new Error(`登录表单未渲染（input=${n}）`)
  return true
})
await checkPage(p1, `${BASE}/warnings`, '桌面深链接 /warnings 不白屏', async () => {
  const t = (await p1.locator('body').innerText()) || ''
  if (t.trim().length < 10) throw new Error('页面无文本')
  return true
})
await desktop.close()

const mobile = await browser.newContext({
  viewport: { width: 390, height: 844 },
  isMobile: true,
  hasTouch: true,
})
const p2 = await mobile.newPage()
await checkPage(p2, `${BASE}/mobile/`, '手机 /mobile/ 应用启动', async () => {
  const t = (await p2.locator('body').innerText()) || ''
  if (t.trim().length < 5) throw new Error('手机端无文本')
  return true
})
await mobile.close()

await browser.close()
if (failures.length) {
  console.error(`\n❌ 启动冒烟失败 ${failures.length} 项：`)
  for (const f of failures) console.error('   ' + f)
  process.exitCode = 1
} else {
  console.log('\n✅ 启动冒烟通过：桌面与手机入口均正常渲染')
}
