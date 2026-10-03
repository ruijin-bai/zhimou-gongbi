import fs from 'node:fs'
import path from 'node:path'
import {chromium} from 'playwright'
const phase=process.env.UX_PHASE||'before'
const out=path.resolve(`output/playwright/frontend-deepening/${phase}`);fs.mkdirSync(out,{recursive:true})
const browser=await chromium.launch();const context=await browser.newContext({viewport:{width:1440,height:960}});const page=await context.newPage()
const errors=[],blocked=[];page.on('pageerror',e=>errors.push(e.message))
await context.route('**/api/**',route=>!['GET','HEAD','OPTIONS'].includes(route.request().method())&&!/\/auth\/(login|logout)$/.test(new URL(route.request().url()).pathname)?(blocked.push(route.request().url()),route.abort()):route.continue())
try {
 await page.goto('http://127.0.0.1:3000/login');await page.locator('input').nth(0).fill('manager');await page.locator('input').nth(1).fill('Zhimou@2026');await page.getByRole('button',{name:'登录',exact:true}).click();await page.waitForURL('**/dashboard')
 await page.goto('http://127.0.0.1:3000/daily-logs');await page.waitForLoadState('networkidle');await page.locator('tbody tr').first().getByRole('button').first().click();await page.waitForLoadState('networkidle');await page.locator('[data-testid="daily-workbench"]').waitFor();await page.screenshot({path:path.join(out,'daily-draft.png'),fullPage:true});const draftUrl=page.url()
 await page.goto('http://127.0.0.1:3000/daily-logs?status=submitted');await page.waitForLoadState('networkidle');await page.locator('tbody tr').first().getByRole('button').first().click();await page.waitForLoadState('networkidle');await page.locator('[data-testid="daily-workbench"]').waitFor();await page.screenshot({path:path.join(out,'daily-approved.png'),fullPage:true})
 fs.writeFileSync(path.join(out,'details.json'),JSON.stringify({draftUrl,approvedUrl:page.url(),errors,blocked},null,2))
} finally {await browser.close()}

