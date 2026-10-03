/** Current runtime, UI-only detail inspection. Never write business records. */
import fs from 'node:fs'
import path from 'node:path'
import assert from 'node:assert/strict'
import {chromium} from 'playwright'
const base='http://127.0.0.1:3000'
const out=path.resolve('output/playwright/frontend-deepening/details-final');fs.mkdirSync(out,{recursive:true})
const result={mode:'readonly-current-runtime',started_at:new Date().toISOString(),details:[],errors:[],http_errors:[],blocked_writes:[]}
const browser=await chromium.launch();const context=await browser.newContext({viewport:{width:1440,height:960}});const page=await context.newPage()
page.on('pageerror',e=>result.errors.push(e.message))
page.on('response',r=>{if(r.status()>=400&&new URL(r.url()).pathname.startsWith('/api/'))result.http_errors.push({path:new URL(r.url()).pathname,status:r.status()})})
await context.route('**/api/**',async route=>{const req=route.request(),p=new URL(req.url()).pathname;if(!['GET','HEAD','OPTIONS'].includes(req.method())&&!/\/auth\/login$/.test(p)){result.blocked_writes.push({method:req.method(),path:p});return route.abort()}return route.continue()})
async function go(url){await page.goto(base+url);await page.waitForLoadState('networkidle')}
async function record(name){await page.waitForTimeout(320);await page.screenshot({path:path.join(out,name+'.png'),fullPage:true});result.details.push({name,url:page.url(),height:await page.evaluate(()=>document.documentElement.scrollHeight),text:(await page.locator('body').innerText()).slice(0,14000)})}
try{
 await go('/login');await page.locator('input').nth(0).fill('manager');await page.locator('input').nth(1).fill('Zhimou@2026');await page.getByRole('button',{name:'登录',exact:true}).click();await page.waitForURL('**/dashboard')
 await go('/daily-logs');await page.locator('tbody tr').first().getByRole('button').first().click();await page.locator('[data-testid="daily-workbench"]').waitFor();await page.waitForLoadState('networkidle');await record('daily-draft')
 await go('/daily-logs?status=submitted');await page.locator('tbody tr').first().getByRole('button').first().click();await page.locator('[data-testid="daily-workbench"]').waitFor();await page.waitForLoadState('networkidle');await record('daily-approved');const approved=page.url()
 await go('/images');await page.locator('.MuiCardActionArea-root').first().click();await page.getByRole('heading',{name:'影像详情',exact:true}).waitFor();await page.waitForLoadState('networkidle');await record('image-detail');await page.getByRole('button',{name:'关闭影像详情'}).click()
 await go('/issues');const issue=page.getByRole('button',{name:'查看办理',exact:true});if(await issue.count()){await issue.first().click();await page.getByRole('dialog').waitFor();await record('issue-detail')}else result.details.push({name:'issue-detail',empty:true})
 await go('/project-control/plan/p6');await record('p6-variance-list');const p6=page.getByRole('button',{name:'核对详情',exact:true});if(await p6.count()){await p6.first().click();await page.getByRole('dialog').waitFor();await record('p6-detail');await page.getByRole('button',{name:'返回清单',exact:true}).click()}
 await page.getByRole('tab',{name:/基线与分项关联/}).click();await record('p6-baseline-list');assert.ok(await page.locator('tbody tr').count()<=25,'P6 renders at most 25 baseline rows')
 await go('/settings/project');await page.locator('main .MuiListItemButton-root').first().click();await page.getByRole('tab',{name:'清单与实绩口径',exact:true}).waitFor();await page.waitForLoadState('networkidle');await record('workpoint-detail');await page.getByRole('tab',{name:/来源日报/}).click();await record('workpoint-sources')
 await go('/project-control/reports?period=weekly&date=2026-09-14');await record('report-body');await page.getByRole('tab',{name:'汇总核对',exact:true}).click();await record('report-checks');await page.getByRole('tab',{name:'来源与影像',exact:true}).click();await page.waitForLoadState('networkidle');await record('report-sources')
 await page.setViewportSize({width:390,height:844})
 for(const [name,url] of [['daily-approved-narrow',new URL(approved).pathname],['p6-narrow','/project-control/plan/p6'],['report-narrow','/project-control/reports?period=weekly&date=2026-09-14'],['workpoint-narrow','/settings/project']]){await go(url);await record(name);const sizes=await page.evaluate(()=>({viewport:innerWidth,document:document.documentElement.scrollWidth}));result.details.at(-1).width=sizes;assert.ok(sizes.document<=sizes.viewport+2,name+' avoids whole-page horizontal overflow')}
 assert.deepEqual(result.blocked_writes,[]);assert.deepEqual(result.errors,[]);assert.deepEqual(result.http_errors,[])
}finally{result.finished_at=new Date().toISOString();fs.writeFileSync(path.join(out,'result.json'),JSON.stringify(result,null,2));console.log(JSON.stringify({...result,details:result.details.map(({text,...item})=>item)},null,2));await browser.close()}
