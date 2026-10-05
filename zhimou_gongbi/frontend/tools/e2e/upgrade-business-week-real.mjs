/** Owned PG/API/browser; actual source snapshot. No business migration or final activation. */
import assert from 'node:assert/strict'
import { chromium } from 'playwright'
import { readFile, mkdir, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { createHash } from 'node:crypto'
const base='http://127.0.0.1:3160', api=`${base}/api/v1`
const fixture=JSON.parse(await readFile(resolve('../../.runtime/upgrade-ui.json'),'utf8'))
assert.equal(fixture.db_port,55439);assert.match(fixture.database,/^upgrade_ui_[a-f0-9]{32}$/)
const source=resolve('../../output/upgrade/business-week-upgrade_u03_5b9928eda4274f6f9d00b1870e415f61/source-readonly-snapshot.xlsx')
const sourceHash=createHash('sha256').update(await readFile(source)).digest('hex')
const output=resolve('../../output/playwright/upgrade-business-week-real',new Date().toISOString().replace(/[:.]/g,'-'))
await mkdir(output,{recursive:true})
async function call(path,token,method='GET',body,expected=200){
  const r=await fetch(api+path,{method,headers:{'Content-Type':'application/json',...(token?{Authorization:`Bearer ${token}`}:{})},...(body?{body:JSON.stringify(body)}:{})})
  const data=await r.json();assert.equal(r.status,expected,`${path}: ${data.message}`);return data.data
}
const users={}
for(const role of ['admin','manager','viewer'])users[role]=await call('/auth/login',null,'POST',{username:`upgrade-${role}`,password:'isolated-test-only'})
const originalProject=await call(`/projects/${fixture.project_id}`,users.admin.access_token)
const originalReports=await call(`/reports/weekly?project_id=${fixture.project_id}`,users.manager.access_token)
const original=originalReports.find(r=>r.status==='submitted'&&r.period_basis==='iso_week')
assert.ok(original,'A submitted ISO report must exist for preservation checks')
const entriesBefore=await call(`/ledger/tasks/${fixture.task_id}/entries?project_id=${fixture.project_id}`,users.manager.access_token)
const browser=await chromium.launch(),contexts=[],errors=[],results=[]
async function pageFor(role,width){
  const ctx=await browser.newContext({viewport:{width,height:1000},serviceWorkers:'block'});contexts.push(ctx)
  await ctx.addInitScript(({login,project,base})=>{if(location.origin!==base||sessionStorage.getItem('isolated-init'))return
    localStorage.setItem('token',login.access_token);localStorage.setItem('user',JSON.stringify(login.user));localStorage.setItem('currentProjectId',project);sessionStorage.setItem('isolated-init','1')
  },{login:users[role],project:fixture.project_id,base})
  await ctx.route('**/*',route=>new URL(route.request().url()).origin===base?route.continue():route.abort())
  const page=await ctx.newPage();page.on('pageerror',e=>errors.push(e.message));return page
}
try{
  const admin=await pageFor('admin',1440)
  await admin.goto(`${base}/settings/project?tab=projects`)
  await admin.getByRole('row').filter({hasText:originalProject.code}).getByRole('button',{name:'编辑',exact:true}).click()
  await admin.getByLabel('周报结算日',{exact:true}).click();await admin.getByRole('option',{name:'周四',exact:true}).click()
  const saved=admin.waitForResponse(r=>r.url().endsWith(`/projects/${fixture.project_id}`)&&r.request().method()==='PUT')
  await admin.getByRole('dialog',{name:'编辑项目',exact:true}).getByRole('button',{name:'保存',exact:true}).click()
  assert.equal((await saved).status(),200)
  assert.equal((await call(`/projects/${fixture.project_id}`,users.admin.access_token)).weekly_report_end_weekday,3)
  results.push({name:'admin-calendar-form-persisted-through-real-api',passed:true})
  const page=await pageFor('manager',1440)
  await page.goto(`${base}/project-control/reports?date=2026-10-02`)
  await page.getByText('2026-10-02 ～ 2026-10-08',{exact:true}).waitFor()
  let report=originalReports.find(r=>r.week_start==='2026-10-02'&&!r.workpoint_id&&r.status==='submitted')
  const reused=!!report
  if(!report){
    const generated=page.waitForResponse(r=>r.url().includes('/reports/weekly/generate')&&r.request().method()==='POST')
    await page.getByRole('button',{name:'生成本期草稿',exact:true}).click()
    const response=await generated;assert.equal(response.status(),200);report=(await response.json()).data
  }
  assert.deepEqual([report.week_start,report.week_end,report.period_basis],['2026-10-02','2026-10-08','business_week'])
  assert.equal(report.reporting_calendar.weekly_report_end_weekday,3)
  await page.getByTestId('value-report-main').waitFor()
  assert.equal(await page.getByText(/历史周界记录/).count(),0)
  if(!reused){
    await page.getByLabel('管理说明（可直接编辑）',{exact:true}).fill('Thursday settlement source dates confirmed; isolated UI regression')
    const submitted=page.waitForResponse(r=>r.url().endsWith(`/reports/weekly/${report.id}/submit`))
    await page.getByRole('button',{name:'提交',exact:true}).click()
    assert.equal((await submitted).status(),200)
  }
  report=await call(`/reports/weekly/${report.id}`,users.manager.access_token)
  assert.equal(report.status,'submitted')
  await page.screenshot({path:resolve(output,'thursday-report-1440.png'),fullPage:true})
  await call('/reports/weekly/generate',users.manager.access_token,'POST',{project_id:fixture.project_id,week_start:'2026-10-01'},422)
  results.push({name:'friday-thursday-report-frozen-submitted-invalid-start-refused',passed:true,report_id:report.id,reused_submitted:reused})
  const mobile=await pageFor('viewer',390)
  await mobile.goto(`${base}/project-control/reports?date=2026-10-04&focus=${original.id}`)
  await mobile.getByTestId('value-report-main').waitFor()
  await mobile.getByText(`${original.week_start} ～ ${original.week_end}`,{exact:true}).waitFor()
  assert.equal(await mobile.getByRole('button',{name:'提交',exact:true}).count(),0)
  assert.equal(await mobile.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false)
  await mobile.screenshot({path:resolve(output,'old-iso-report-390.png'),fullPage:true})
  await mobile.goto(`${base}/project-control/reports?date=2026-10-02&focus=${report.id}`)
  await mobile.getByText('2026-10-02 ～ 2026-10-08',{exact:true}).waitFor()
  await mobile.getByTestId('value-report-main').waitFor()
  await mobile.screenshot({path:resolve(output,'thursday-report-390.png'),fullPage:true})
  results.push({name:'viewer390-keeps-old-iso-deep-link-and-new-frozen-business-week',passed:true})
  const history=await pageFor('manager',1440)
  await history.goto(`${base}/settings/project?tab=history`)
  await history.getByRole('heading',{name:'历史产值与开累期初',exact:true}).waitFor()
  await history.waitForFunction(()=>!document.querySelector('[data-testid="history-file"]')?.disabled)
  await history.getByTestId('history-file').setInputFiles(source)
  const parsed=history.waitForResponse(r=>r.url().endsWith('/historical-values/preview'))
  await history.getByRole('button',{name:'解析预览',exact:true}).click()
  const preview=(await(await parsed).json()).data;assert.equal(preview.source_sha256,sourceHash)
  for(const sheet of ['LOT1','LOT2']){
    if(sheet==='LOT2'){await history.getByLabel('原表工作表').click();await history.getByRole('option',{name:'LOT2',exact:true}).click()}
    await history.getByLabel('币种（三字母）').fill('USD')
    await history.getByLabel('原表周标签与业务结算日').click();await history.getByRole('option',{name:'周四',exact:true}).click()
    await history.getByLabel('业务日期对应说明').fill('User confirmed original Oct02 label covers ThuOct01; next week Oct02-08; month/year grain unchanged; review-v2')
    await history.getByLabel('本批差异处理').click();await history.getByRole('option',{name:'接入期初采用原表开累，保留本期差异',exact:true}).click()
    await history.getByLabel('差异处理说明').fill('User confirmed source cumulative basis; original weekly amounts retained')
    if(sheet==='LOT2'){await history.getByLabel('已明确无生产的年度（可选）').fill('2025');await history.getByLabel('无生产年度确认说明').fill('User explicitly confirmed only2025 no LOT2 production;2026 preserved')}
  }
  const staged=history.waitForResponse(r=>r.url().endsWith('/historical-values/batches')&&r.request().method()==='POST')
  await history.getByRole('button',{name:'保存映射批次',exact:true}).click()
  const stageResponse=await staged;assert.equal(stageResponse.status(),200);const batch=(await stageResponse.json()).data
  assert.equal(batch.state,'staged');assert.deepEqual(batch.reconciliation.activation_blockers,[])
  assert.ok(batch.mapping.scopes.every(s=>s.task_links.length===0))
  assert.ok(batch.reconciliation.scopes.every(s=>s.cutoff_date==='2026-10-01'&&s.original_cutoff_date==='2026-10-02'))
  assert.deepEqual(batch.mapping.scopes.find(s=>s.sheet==='LOT2').confirmed_zero_production_years,[2025])
  await history.getByText(/业务期初截至 2026-10-01/).first().waitFor()
  await history.getByRole('button',{name:'原始期间与对账出处',exact:true}).click()
  await history.getByRole('table',{name:'LOT2业务期间对应',exact:true}).waitFor()
  await history.locator('.MuiCollapse-entered').filter({has:history.getByRole('table',{name:'LOT2业务期间对应',exact:true})}).waitFor()
  await history.getByRole('table',{name:'LOT2业务期间对应',exact:true}).screenshot({path:resolve(output,'LOT2-business-periods-1440.png')})
  await history.screenshot({path:resolve(output,'source-business-dates-1440.png'),fullPage:true})
  assert.equal(await history.getByRole('button',{name:/启用本批期初/}).count(),0)
  const hmobile=await pageFor('manager',390)
  await hmobile.goto(`${base}/settings/project?tab=history`)
  await hmobile.getByRole('row').filter({hasText:batch.staged_at}).getByRole('button',{name:'回看批次',exact:true}).click()
  await hmobile.getByText(/正在回看已保存/).waitFor()
  await hmobile.getByText(/业务期初截至 2026-10-01/).first().waitFor()
  await hmobile.getByRole('button',{name:'原始期间与对账出处',exact:true}).click()
  await hmobile.getByRole('table',{name:'LOT1业务期间对应',exact:true}).waitFor()
  await hmobile.locator('.MuiCollapse-entered').filter({has:hmobile.getByRole('table',{name:'LOT1业务期间对应',exact:true})}).waitFor()
  await hmobile.getByRole('table',{name:'LOT1业务期间对应',exact:true}).screenshot({path:resolve(output,'LOT1-business-periods-390.png')})
  assert.equal(await hmobile.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false)
  await hmobile.screenshot({path:resolve(output,'source-business-dates-390.png'),fullPage:true})
  await call(`/historical-values/batches/${batch.id}/activate`,users.manager.access_token,'POST',{},403)
  assert.equal((await call(`/historical-values/opening/versions?project_id=${fixture.project_id}`,users.viewer.access_token)).items.length,0)
  assert.deepEqual(await call(`/ledger/tasks/${fixture.task_id}/entries?project_id=${fixture.project_id}`,users.manager.access_token),entriesBefore)
  assert.deepEqual(await call(`/reports/weekly/${original.id}`,users.manager.access_token),original)
  results.push({name:'real-source-1440-390-original-label-to-Oct01-value-only-LOT2-2025-confirmed-no-activation-or-ledger-write',passed:true,batch_id:batch.id,source_sha256:sourceHash})
  assert.deepEqual(errors,[])
  await writeFile(resolve(output,'results.json'),JSON.stringify({database:fixture.database,results,pageErrors:errors,business_database_modified:false,real_model_used:false},null,2))
  console.log(JSON.stringify({output,passed:results.length}))
}catch(error){
  for(const [i,ctx]of contexts.entries())for(const page of ctx.pages())await page.screenshot({path:resolve(output,`failure-${i}.png`),fullPage:true}).catch(()=>{})
  await writeFile(resolve(output,'failure.json'),JSON.stringify({message:error.message,errors,results},null,2));throw error
}finally{
  await call(`/projects/${fixture.project_id}`,users.admin.access_token,'PUT',{weekly_report_end_weekday:originalProject.weekly_report_end_weekday??null})
  await browser.close()
}
