/**
 * 只读走查模板（阶段 5 安全规范，2026-09-23 起强制）
 *
 * 用途：截图 / 视觉走查脚本的统一底座。**只读**——任何非白名单的业务写请求
 * （POST/PATCH/PUT/DELETE）都会被拦截并让脚本立即失败，避免再次出现
 * 「截图脚本误触批准按钮改变正式数据/锚点」的事故。
 *
 * 用法：复制本文件改写；不要删掉拦截逻辑。
 *   node tools/walk-readonly.mjs
 */
import { chromium } from 'playwright'

const BASE = process.env.WB_BASE || 'http://localhost:3000'
const OUT = process.env.WB_OUT || './walkthrough-output'

/** 只读场景允许的非 GET 请求（登录/登出等无业务副作用的动作） */
const MUTATING_WHITELIST = [
  /\/api\/v1\/auth\/login$/,
  /\/api\/v1\/auth\/logout$/,
]

/** 违规记录：发现非白名单业务写请求 → 收集后在脚本结束时抛错 */
const violations = []

export async function createReadonlyPage({ user = 'manager', password = 'Zhimou@2026' } = {}) {
  const browser = await chromium.launch()
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  const page = await context.newPage()

  // ── 只读守卫：拦截一切业务写请求 ──
  await page.route('**/api/v1/**', async (route) => {
    const req = route.request()
    const method = req.method().toUpperCase()
    if (['POST', 'PATCH', 'PUT', 'DELETE'].includes(method)) {
      const url = req.url()
      if (!MUTATING_WHITELIST.some((re) => re.test(url))) {
        violations.push(`${method} ${url}`)
        // 阻断请求（绝不落到后端），并让调用方明确失败
        await route.abort('blockedbyclient')
        throw new Error(
          `[走查安全] 检测到业务写请求，已被拦截：${method} ${url}\n` +
            '视觉走查必须只读；写操作请放到 tests/（disposable 库）执行。',
        )
      }
    }
    await route.continue()
  })

  await page.goto(`${BASE}/login`, { waitUntil: 'networkidle' })
  const inputs = page.locator('input')
  await inputs.nth(0).fill(user)
  await inputs.nth(1).fill(password)
  await page.getByText('登录', { exact: true }).click()
  await page.waitForURL('**/dashboard', { timeout: 20000 }).catch(() => {})

  return { browser, page, violations }
}

/** 收尾：若有违规，抛出以便 CI/人工发现 */
export function assertNoViolations(violations) {
  if (violations.length) {
    throw new Error(`[走查安全] 本次走查发生 ${violations.length} 次业务写请求：\n` + violations.join('\n'))
  }
}

// 直接运行时给出提示
if (import.meta.url === `file://${process.argv[1]?.replace(/\\/g, '/')}`) {
  console.log('这是只读走查模板，请复制后改写；导出：createReadonlyPage / assertNoViolations')
  console.log('输出目录建议：', OUT)
}
