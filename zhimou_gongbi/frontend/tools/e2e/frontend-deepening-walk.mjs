/** 当前产品只读岗位走查。登录之外阻止所有业务写入。 */
import fs from 'node:fs'
import path from 'node:path'
import { chromium } from 'playwright'

const base = process.env.ZHIMOU_WALK_BASE || 'http://127.0.0.1:3000'
const phase = process.env.ZHIMOU_WALK_PHASE || 'before'
const out = path.resolve(`output/playwright/frontend-deepening/${phase}`)
fs.mkdirSync(out,{recursive:true})
const roles = process.env.ZHIMOU_WALK_ROLES?.split(',') || ['technician','manager','leader','docs','admin']
const routes = ['/dashboard','/daily-logs','/daily-logs/new','/images','/review','/issues','/project-control/plan','/project-control/plan/p6','/project-control/warnings','/project-control/progress-value','/project-control/ledger','/project-control/ledger?view=tasks','/project-control/reports?period=weekly&date=2026-09-14','/exceptions','/settings/project','/settings/users','/settings/ai-model']

const result = {phase,started_at:new Date().toISOString(),mode:'readonly-current-runtime',roles:[]}
const browser = await chromium.launch()
try {
  for (const username of roles) {
    const ctx = await browser.newContext({viewport:{width:1440,height:960}})
    const page = await ctx.newPage()
    const entry={username,pages:[],blocked_writes:[],http_errors:[],errors:[]}
    result.roles.push(entry)
    page.on('pageerror',err=>entry.errors.push(err.message))
    page.on('response',res=>{if(res.status()>=400&&new URL(res.url()).pathname.startsWith('/api/'))entry.http_errors.push({path:new URL(res.url()).pathname,status:res.status()})})
    await ctx.route('**/api/**',async route=>{
      const req=route.request()
      if (!['GET','HEAD','OPTIONS'].includes(req.method()) && !/\/auth\/(login|logout)$/.test(new URL(req.url()).pathname)) {
        entry.blocked_writes.push({method:req.method(),path:new URL(req.url()).pathname})
        return route.abort('blockedbyclient')
      }
      return route.continue()
    })
    await page.goto(`${base}/login`)
    await page.locator('input').nth(0).fill(username)
    await page.locator('input').nth(1).fill(process.env.ZHIMOU_WALK_PASSWORD || 'Zhimou@2026')
    await page.getByRole('button',{name:'登录',exact:true}).click()
    try { await page.waitForURL('**/dashboard',{timeout:10000}) } catch {entry.login='unavailable'; await ctx.close(); continue}
    entry.login='ok'
    for (const route of routes) {
      await page.goto(`${base}${route}`)
      await page.waitForLoadState('networkidle')
      await page.screenshot({path:path.join(out,`${username}-${route.replace(/[^\p{L}\p{N}_.-]/gu,'_')}.png`),fullPage:true})
      entry.pages.push({route,actual_url:new URL(page.url()).pathname,text:(await page.locator('main').innerText().catch(()=>page.locator('body').innerText())).slice(0,7000),
        buttons:await page.getByRole('button').allTextContents()})
      if (process.env.ZHIMOU_WALK_DOWNLOADS === '1' && username === 'manager' && route.includes('/reports?')) {
        entry.downloads = []
        for (const label of ['下载 Excel','下载交付材料包']) {
          const pending = page.waitForEvent('download',{timeout:15000})
          await page.getByRole('button',{name:label,exact:true}).click()
          const download = await pending
          const filename = download.suggestedFilename()
          await download.saveAs(path.join(out,filename))
          const bytes = fs.readFileSync(path.join(out,filename))
          if (bytes.readUInt32LE(0) !== 0x04034b50) throw new Error(`${label}: expected ZIP container`)
          entry.downloads.push({label,filename,size:bytes.length,failure:await download.failure()})
        }
      }
    }
    await ctx.close()
  }
} finally {
  result.finished_at=new Date().toISOString()
  fs.writeFileSync(path.join(out,'walk.json'),JSON.stringify(result,null,2))
  console.log(JSON.stringify(result.roles.map(r=>({username:r.username,login:r.login,pages:r.pages.map(p=>({route:p.route,actual:p.actual_url,buttons:p.buttons})),blocked_writes:r.blocked_writes,http_errors:r.http_errors,errors:r.errors})),null,2))
  await browser.close()
}
