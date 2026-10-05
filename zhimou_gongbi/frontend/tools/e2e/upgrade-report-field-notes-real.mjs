/** Owned isolated PG/API/native UI; synthetic test texts, no model invocation or business writes. */
import assert from 'node:assert/strict'
import {chromium} from 'playwright'
import {readFile,writeFile,mkdir} from 'node:fs/promises'
import {resolve} from 'node:path'
const base='http://127.0.0.1:3160', api=base+'/api/v1', fixture=JSON.parse(await readFile(resolve('../../.runtime/upgrade-ui.json'),'utf8'))
assert.equal(fixture.db_port,55439);assert.match(fixture.database,/^upgrade_ui_[a-f0-9]{32}$/)
const output=resolve('../../output/playwright/upgrade-report-field-notes-real',new Date().toISOString().replace(/[:.]/g,'-'));await mkdir(output,{recursive:true})
async function call(path,token,method='GET',body,status=200){const r=await fetch(api+path,{method,headers:{'Content-Type':'application/json',...(token?{Authorization:`Bearer ${token}`}:{})},...(body?{body:JSON.stringify(body)}:{})});const v=await r.json();assert.equal(r.status,status,path+': '+JSON.stringify(v));return v.data}
const logins={};for(const role of ['manager','technician','viewer'])logins[role]=await call('/auth/login',null,'POST',{username:'upgrade-'+role,password:'isolated-test-only'})
const manager=logins.manager.access_token, author=logins.technician.access_token, viewer=logins.viewer.access_token
const originalReports=await call('/reports/weekly?project_id='+fixture.project_id,manager),originalActual=await call('/ledger/task-center?project_id='+fixture.project_id,manager),originalIssues=await call('/issues?project_id='+fixture.project_id,manager)
const browser=await chromium.launch(),contexts=[],results=[],errors=[];let original,updated,capture
async function check(name,action){try{await action();results.push({name,passed:true});console.log('PASS '+name)}catch(e){const p=contexts.at(-1)?.pages()[0];if(p)await p.screenshot({path:resolve(output,name+'-failed.png'),fullPage:true,animations:'disabled'});results.push({name,passed:false,error:e.message,visible:p?await p.locator('body').innerText():null});console.log('FAIL '+name+': '+e.message)}}
async function pageFor(role,width,report){const context=await browser.newContext({viewport:{width,height:1000},serviceWorkers:'block'});contexts.push(context);await context.addInitScript(({login,projectId,base})=>{if(location.origin!==base||sessionStorage.getItem('init'))return;localStorage.setItem('token',login.access_token);localStorage.setItem('user',JSON.stringify(login.user));localStorage.setItem('currentProjectId',projectId);sessionStorage.setItem('init','1')},{login:logins[role],projectId:fixture.project_id,base});await context.route('**/*',r=>new URL(r.request().url()).origin===base?r.continue():r.abort());const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));await page.goto(base+'/project-control/reports?date=2026-10-05&focus='+report.id);await page.getByTestId('value-report-main').waitFor();await page.getByRole('tab',{name:'来源与可选附件',exact:true}).click();await page.getByTestId('report-field-notes').locator(':scope > summary').click();return page}
try{
 await check('accepted-no-photo-text-and-unregistered-clue-frozen-without-ledger',async()=>{
  const draft=await call('/capture-records',author,'POST',{project_id:fixture.project_id,client_record_id:crypto.randomUUID(),occurrence_date:'2026-10-05',raw_text:'隔离验收原文字，不是现场实绩',items:[{kind:'activity_note',description:'隔离验收：现场协调，无工程量'},{kind:'quality_clue',description:'隔离验收：接缝痕迹待岗位核对'},{kind:'quantity_report',description:'隔离验收：未关联80方',quantity:'80',unit:'m3'}]})
  capture=await call('/capture-records/'+draft.id+'/submit',author,'POST',{expected_version:draft.version,request_id:crypto.randomUUID(),selected_item_ids:draft.items.map(i=>i.id)})
  assert.deepEqual(capture.items.map(i=>i.state),['submitted_note','pending_clue','pending_mapping']);assert.deepEqual(capture.image_ids,[])
  const existing=originalReports.filter(r=>r.week_start==='2026-10-05').sort((a,b)=>b.revision_number-a.revision_number)[0]
  if(existing){if(existing.status!=='submitted')await call('/reports/weekly/'+existing.id+'/submit',manager,'POST');await call('/reports/weekly/'+existing.id+'/revisions',manager,'POST',{reason:'隔离文字来源验收新版本，保留原版本'})}
  const report=await call('/reports/weekly/generate?as_of=2026-10-05',manager,'POST',{project_id:fixture.project_id,week_start:'2026-10-05',regenerate:true})
  const notes=report.ledger_snapshot.field_notes
  assert.equal(report.value_report.report_context.template_version,'internal-value-weekly-v1');assert.equal(report.value_report.report_context.timezone,'Africa/Lagos');assert.equal(report.value_report.report_context.project_code,'UPGRADE-ISOLATED');assert.equal(report.value_report.report_context.source_mode,'legacy_unknown')
  assert.ok(notes.activity_notes.some(r=>r.record_id===capture.id));assert.ok(notes.pending_text_clues.some(r=>r.record_id===capture.id));assert.ok(!JSON.stringify(notes).includes('未关联80方'))
  assert.equal(report.value_report.period.state,'no_records');assert.deepEqual(report.value_report.period.amounts,[])
  const imageRuns=await call('/ai-runs/image-clues?project_id='+fixture.project_id,manager)
  const used=[...notes.pending_image_clues,...notes.registered_image_clues,...notes.not_registered_image_clues]
  assert.ok(used.length>0,'prior synthetic image runs must be consumed with their explicit receipt day')
  for(const row of used){assert.equal(row.time_verified,false);assert.equal(row.location_verified,false);assert.equal(row.received_date,'2026-10-05');assert.ok(report.ledger_snapshot.records.some(r=>r.source_kind==='ai_run'&&r.source_id===row.run_id));if(row.decision_id)assert.ok(report.ledger_snapshot.records.some(r=>r.source_kind==='image_clue_decision'&&r.source_id===row.decision_id))}
  for(const r of imageRuns.filter(r=>r.state==='succeeded'&&r.output?.clues?.length)){assert.ok(used.some(x=>x.run_id===r.id))}
  original=await call('/reports/weekly/'+report.id+'/submit',manager,'POST')
  assert.equal((await call('/reports/weekly/'+report.id+'/integrity?facts_only=true',manager)).verdict,'intact')
  assert.deepEqual(await call('/ledger/task-center?project_id='+fixture.project_id,manager),originalActual)
  assert.deepEqual(await call('/issues?project_id='+fixture.project_id,manager),originalIssues)
 })
 await check('1440-390-frozen-original-and-readonly-counts',async()=>{
  assert.ok(original)
  for(const width of [1440,390]){const page=await pageFor('manager',width,original);await page.getByRole('tab',{name:'报告正文',exact:true}).click();await page.getByTestId('report-frozen-context').waitFor();assert.match(await page.getByTestId('report-frozen-context').innerText(),/Africa\/Lagos/);await page.getByTestId('value-report-main').screenshot({path:resolve(output,'report-context-'+width+'.png'),animations:'disabled'})}
  for(const width of [1440,390]){const page=await pageFor('manager',width,original),panel=page.getByTestId('report-field-notes');await panel.locator('summary').filter({hasText:/^已受理人员文字/}).click();await panel.locator('summary').filter({hasText:/^待核文字线索/}).click();await panel.getByText('隔离验收：现场协调，无工程量',{exact:true}).first().waitFor();await panel.getByText('隔离验收：接缝痕迹待岗位核对',{exact:true}).first().waitFor();assert.equal(await page.getByRole('button',{name:'提交',exact:true}).count(),0);assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false);await panel.screenshot({path:resolve(output,'field-notes-'+width+'.png'),animations:'disabled'})}
  const detail=await call('/reports/weekly/'+original.id,viewer);assert.ok(detail.ledger_snapshot.field_notes.counts.pending_text_clues>=1);assert.ok(!JSON.stringify(detail).includes('隔离验收：接缝痕迹'))
  const page=await pageFor('viewer',390,original);assert.equal(await page.getByTestId('report-field-notes').getByText('隔离验收：接缝痕迹待岗位核对',{exact:true}).count(),0);await page.getByText('领导只读账号显示分类汇总；原文字与办理内容按现有权限查看。',{exact:true}).waitFor();await page.getByTestId('report-field-notes').screenshot({path:resolve(output,'viewer-counts-390.png'),animations:'disabled'})
 })
 await check('human-disposition-new-revision-old-source-intact-and-exact-exports',async()=>{
  const frozen=JSON.stringify(original.ledger_snapshot)
  await call('/capture-items/'+capture.items[1].id+'/reject-clue',manager,'POST',{expected_record_version:capture.version,request_id:crypto.randomUUID(),reason:'隔离人工核对为接缝，不登记问题'})
  await call('/reports/weekly/'+original.id+'/revisions',manager,'POST',{reason:'隔离办理状态变更，旧报告保留待核状态'})
  updated=await call('/reports/weekly/generate?as_of=2026-10-05',manager,'POST',{project_id:fixture.project_id,week_start:'2026-10-05',regenerate:true})
  assert.ok(!updated.ledger_snapshot.field_notes.pending_text_clues.some(r=>r.record_id===capture.id));assert.equal(updated.ledger_snapshot.field_notes.not_registered_text_clues.find(r=>r.record_id===capture.id).disposition.reason,'隔离人工核对为接缝，不登记问题')
  updated=await call('/reports/weekly/'+updated.id+'/submit',manager,'POST')
  assert.equal(JSON.stringify((await call('/reports/weekly/'+original.id,manager)).ledger_snapshot),frozen)
  for(const report of [original,updated]){assert.equal((await call('/reports/weekly/'+report.id+'/integrity?facts_only=true',manager)).verdict,'intact');const r=await fetch(api+'/export/report-package?kind=weekly&report_id='+report.id,{headers:{Authorization:'Bearer '+manager}});assert.equal(r.status,200);await writeFile(resolve(output,report.id+'.zip'),Buffer.from(await r.arrayBuffer()));await writeFile(resolve(output,report.id+'.json'),JSON.stringify(report,null,2))}
  for(const key of ['period','annual','cumulative']){assert.deepEqual(updated.value_report[key].amounts,original.value_report[key].amounts);assert.equal(updated.value_report[key].state,original.value_report[key].state)}
 })
}finally{
 for(const old of originalReports)assert.deepEqual((await call('/reports/weekly/'+old.id,manager)).ledger_snapshot,old.ledger_snapshot)
 assert.deepEqual(await call('/ledger/task-center?project_id='+fixture.project_id,manager),originalActual);assert.deepEqual(await call('/issues?project_id='+fixture.project_id,manager),originalIssues)
 for(const c of contexts)await c.close();await browser.close();await writeFile(resolve(output,'results.json'),JSON.stringify({database:fixture.database,port:55439,results,pageErrors:errors,originalReportId:original?.id,updatedReportId:updated?.id,providerInvoked:false,fixture:'synthetic texts and existing synthetic local image runs',businessDatabaseModified:false},null,2));console.log(JSON.stringify({output,results,pageErrors:errors}))
}
assert.ok(results.every(r=>r.passed));assert.deepEqual(errors,[])
