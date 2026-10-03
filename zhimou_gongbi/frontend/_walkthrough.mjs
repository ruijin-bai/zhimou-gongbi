/* 阶段 5 走查脚本：四角色登录 + 菜单提取 + 核心页截图 + alias 断言。
 * 运行：node _walkthrough.mjs（在 frontend 目录，npx playwright 已装 chromium）
 */
import { chromium } from 'file:///C:/Users/baiRuijin/AppData/Local/npm-cache/_npx/e41f203b7505f1fb/node_modules/playwright/index.mjs'
import fs from 'fs'

const BASE = 'http://localhost:3000'
const OUT = 'D:/桌面/CHEC/竞赛/人工智能+竞赛/作品开发/智眸工笔_产品开发_WB/outputs_wb/产品化重构-2026-09-19/walkthrough'
fs.mkdirSync(OUT, { recursive: true })

const ROLES = [
  { user: 'technician', pass: 'Zhimou@2026', label: 'technician' },
  { user: 'manager', pass: 'Zhimou@2026', label: 'manager' },
  { user: 'docs', pass: 'docs123', label: 'documenter' },
  { user: 'admin', pass: 'admin123', label: 'admin' },
]

const results = []
const log = (s) => { console.log(s); results.push(s) }

const browser = await chromium.launch()
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })

for (const role of ROLES) {
  // 登录
  await page.goto(`${BASE}/login`, { waitUntil: 'networkidle' })
  const inputs = page.locator('input')
  await inputs.nth(0).fill(role.user)
  await inputs.nth(1).fill(role.pass)
  await page.getByText('登录', { exact: true }).click()
  await page.waitForURL('**/dashboard', { timeout: 15000 }).catch(() => {})
  await page.waitForTimeout(1200)

  // 侧栏菜单提取
  const nav = await page.locator('nav a, aside a').allTextContents().catch(() => [])
  log(`\n## ${role.label} 侧栏菜单:\n${nav.map((n) => '  - ' + n.trim()).filter((n) => n.length > 3).join('\n')}`)
  await page.screenshot({ path: `${OUT}/${role.label}-dashboard.png`, fullPage: false })

  // 角色专属页面
  if (role.label === 'manager' || role.label === 'admin') {
    for (const sub of ['progress-value', 'plan', 'plan/p6', 'ledger', 'reports']) {
      await page.goto(`${BASE}/project-control/${sub}`, { waitUntil: 'networkidle' }).catch(() => {})
      await page.waitForTimeout(900)
      const url = page.url()
      const ok = url.includes(`/project-control/${sub}`)
      log(`${ok ? '✅' : '❌'} ${role.label} /project-control/${sub} → ${url}`)
      await page.screenshot({ path: `${OUT}/${role.label}-pc-${sub.replace('/', '-')}.png` })
    }
  }
  if (role.label === 'documenter') {
    // 验证 plan 与 p6 被重定向走（角色守卫 → /dashboard）
    for (const sub of ['plan', 'plan/p6']) {
      await page.goto(`${BASE}/project-control/${sub}`, { waitUntil: 'networkidle' }).catch(() => {})
      await page.waitForTimeout(600)
      const blocked = !page.url().includes(`/project-control/${sub}`)
      log(`${blocked ? '✅' : '❌'} documenter 访问 /project-control/${sub} 被拦截 → ${page.url()}`)
    }
    await page.goto(`${BASE}/project-control/ledger`, { waitUntil: 'networkidle' }).catch(() => {})
    await page.waitForTimeout(800)
    await page.screenshot({ path: `${OUT}/documenter-pc-ledger.png` })
  }
  // 登出（清 localStorage token 简化）
  await page.evaluate(() => {
    localStorage.clear()
    sessionStorage.clear()
  })
}

// alias 重定向验证（manager 已登出，用未登录状态只验证 URL 跳转链——SPA 重定向在前端发生，登录页也能观察最终 URL？不行，受保护路由先跳 login。改用最后一个角色 admin 重新登录验证 alias）
await page.goto(`${BASE}/login`, { waitUntil: 'networkidle' })
const inputs = page.locator('input')
await inputs.nth(0).fill('admin')
await inputs.nth(1).fill('admin123')
await page.getByText('登录', { exact: true }).click()
await page.waitForURL('**/dashboard', { timeout: 15000 }).catch(() => {})
const aliases = ['/records', '/data-assets', '/p6', '/reports', '/output-value', '/production-cockpit', '/project-config', '/workpoints']
for (const a of aliases) {
  await page.goto(`${BASE}${a}`, { waitUntil: 'networkidle' }).catch(() => {})
  await page.waitForTimeout(700)
  const url = page.url().replace(BASE, '')
  const landed = url.startsWith('/daily-logs') || url.startsWith('/project-control') || url.startsWith('/settings')
  log(`${landed ? '✅' : '❌'} alias ${a} → ${url}`)
}

await browser.close()
fs.writeFileSync(`${OUT}/walkthrough-result.txt`, results.join('\n'))
console.log('\nDONE → ' + OUT)
