import fs from 'node:fs'
import path from 'node:path'
import assert from 'node:assert/strict'
import { chromium } from 'playwright'
const base = process.env.ZHIMOU_UI_TEST_BASE || 'http://127.0.0.1:3918'
const target = new URL(base)
if (!['127.0.0.1','localhost'].includes(target.hostname) || ['3000','8000','8001'].includes(target.port)) throw new Error('Only isolated local UI transport is allowed')
const out = path.resolve('output/playwright/frontend-deepening/acceptance')
fs.mkdirSync(out,{recursive:true})
const results={mode:'real-app-synthetic-transport',cases:[],started_at:new Date().toISOString()}
const project={id:'syn-a',code:'SYNTHETIC',name:'隔离体验测试项目 A',status:'active',is_active:true,daily_log_count:3}
const wp={id:'syn-wp',project_id:'syn-a',name:'测试分项',code:'SYN-01',node_type:'subdivision',status:'active',parent_id:null}
const log={id:'syn-log',project_id:'syn-a',workpoint_id:wp.id,workpoint_name:wp.name,construction_part:wp.name,date:'2026-06-02',status:'draft',version:1,image_count:0,ready:false,missing:['影像'],images:[],field_values:{},statistics_ready:false}
const image={id:'syn-image',project_id:'syn-a',workpoint_id:wp.id,workpoint_name:wp.name,original_filename:'隔离现场照片.png',file_type:'png',capture_time:'2026-06-02T08:00:00',recognition_status:'pending',uploaded_by:'syn-user',capture_method:'phone'}
const report={id:'syn-report',project_id:'syn-a',workpoint_id:null,week_start:'2026-06-01',week_end:'2026-06-07',month:'2026-06',status:'submitted',progress:'本期已提交正文',revision_number:1,version:1,expected_days:7,reported_days:7,missing_dates:[],created_at:'2026-06-08'}
const warning={id:'syn-warning',project_id:'syn-a',title:'测试计划滞后',subject_type:'p6_task',subject_id:'P6-01',subject_label:wp.name,status:'acknowledged',severity:'warning',rule_code:'TEST',rule_version:'1',round:1,evidence_sufficient:true,evidence_label:'证据充分',evidence_refs:{workpoint_id:wp.id},owner_id:null,owner_name:null,due_date:null,events:[],detail:'需要制定跟进措施'}
const browser=await chromium.launch()
const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jS1EAAAAASUVORK5CYII=','base64')
async function session(role, options={}) {
 const context=await browser.newContext({viewport:{width:1440,height:960}})
 const user={id:'syn-user',username:'synthetic-user',full_name:'隔离测试用户',role,project_id:'syn-a'}
 if(!options.unauthenticated) await context.addInitScript(({user})=>{localStorage.setItem('token','synthetic-ui-token');localStorage.setItem('user',JSON.stringify(user));localStorage.setItem('currentProjectId','syn-a');localStorage.removeItem('zhimou.homeView')},{user})
 const state={writes:[],errors:[],reports:[{...report},{...report,id:'syn-old',week_start:'2026-05-25',week_end:'2026-05-31',progress:'上期不得串入'}],warnings:[{...warning}],uploadNumber:0}
 await context.route('**/*',async route=>{
  const req=route.request(), url=new URL(req.url()), p=url.pathname.replace('/api/v1',''), method=req.method()
  if(url.origin!==target.origin)return route.abort()
  if(!url.pathname.startsWith('/api/'))return route.continue()
  if(!['GET','HEAD','OPTIONS'].includes(method)){let payload;try{payload=req.postDataJSON()}catch{payload='multipart'}state.writes.push({path:p,method,payload})}
  const json=data=>route.fulfill({contentType:'application/json',body:JSON.stringify({code:200,data,message:'ok'})})
  if (options.handler) { const handled=await options.handler({route,url,p,method,json,state}); if(handled)return }
  if(p==='/auth/login')return json({access_token:'synthetic-ui-token',user})
  if(p==='/projects')return json(options.multiProject?[project,{...project,id:'syn-b',name:'隔离体验测试项目 B'}]:[project])
  if(p==='/workpoints'||p==='/workpoints/tree')return json([wp])
  if(p==='/daily-logs/report-candidates')return json({target_date:url.searchParams.get('date')||'2026-06-02',total:1,filled_today:0,candidates:[{workpoint_id:wp.id,name:wp.name,source_label:'合成建议',filled_today:false,log_status:null}]})
  if(p==='/daily-logs/status-counts')return json({draft:1,returned:1,pending_review:2,submitted:1})
  if(p==='/daily-logs'&&method==='GET') {const status=url.searchParams.get('status');return json({items:status==='pending_review'?[{...log,id:'syn-first',status,construction_part:'队列第一条'},{...log,id:'syn-target',status,construction_part:'目标复核件'}]:[{...log,status:status||'draft'}],total:status==='pending_review'?2:1,page:1,page_size:25})}
  if(p==='/daily-logs'&&method==='POST')return json({...log,...req.postDataJSON()})
  if(p.endsWith('/readiness'))return json({ready:false,missing:['影像'],image_count:0,statistics_ready:false})
  if(p.endsWith('/images')&&method==='POST')return json({})
  if(p.startsWith('/daily-logs/'))return json({...log,id:p.split('/')[2],construction_part:p.includes('syn-target')?'目标复核件':log.construction_part,status:p.includes('syn-target')||p.includes('syn-first')?'pending_review':'draft'})
  if(p.startsWith('/ai-observations/by-image/'))return json([])
  if(p==='/images/uploaders')return json([{id:user.id,name:user.full_name}])
  if(p==='/images')return json({items:[image],total:1,page:1,page_size:20})
  if(p.endsWith('/thumbnail')||p.endsWith('/file'))return route.fulfill({contentType:'image/png',body:png})
  if(p.endsWith('/related-logs'))return json([])
  if(p.startsWith('/images/'))return json(image)
  if(p==='/reports/weekly'||p==='/reports/monthly')return json(state.reports)
  if(p.endsWith('/revisions')){const draft={...report,id:'syn-revision',status:'draft',progress:'本期已提交正文',revision_number:2,revision_of_id:report.id,revision_reason:req.postDataJSON().reason};state.reports.unshift(draft);return json(draft)}
  if(p.startsWith('/reports/')&&method==='PATCH'){const draft=state.reports.find(r=>p.includes(r.id));Object.assign(draft,req.postDataJSON());return json(draft)}
  if(p.endsWith('/sources'))return json({items:[{source_kind:'image',source_id:image.id,link:`/images?focus=${image.id}`,note:'合成来源'}],frozen:true})
  if(p.endsWith('/integrity'))return json({verdict:'unverifiable',total_sources:1,intact:0,changed:[],unverifiable:[],limits:['合成接收器不证明真实来源']})
  if(p==='/warnings') {const st=url.searchParams.get('status');const items=state.warnings.filter(w=>!st||w.status===st);return json({items,total:items.length,counts:{open:0,acknowledged:1,in_progress:0,pending_review:0,closed:0,dismissed:0}})}
  if(p.endsWith('/transition')){state.warnings[0].status='in_progress';return json({id:warning.id,status:'in_progress',round:1})}
  if(p.includes('/outbox'))return json({pending:0,items:[]})
  if(p.includes('/issues/stats'))return json({active:1,overdue:1})
  if(p.includes('/dashboard/kpi'))return json({pending_review_count:2,active_workpoints:1,total_workpoints:1,total_images:1})
  if(p.includes('multi-project'))return json([])
  return json({items:[],total:0})
 })
 const page=await context.newPage();page.on('pageerror',e=>state.errors.push(e.message))
 return {context,page,state,user}
}
async function record(id, s) {assert.deepEqual(s.state.errors,[],`${id}: browser errors`);await s.page.screenshot({path:path.join(out,`${id}.png`),fullPage:false});results.cases.push({id,passed:true,writes:s.state.writes.map(w=>({path:w.path,method:w.method,payload:w.payload}))});await s.context.close()}
try {
 for(const role of ['technician','project_manager','manager','documenter','admin']){
  const s=await session(role);await s.page.goto(`${base}/dashboard`);await s.page.waitForLoadState('networkidle')
  if(role==='documenter'){assert.equal(await s.page.getByRole('button',{name:'记录今日施工',exact:true}).count(),0);await s.page.getByRole('button',{name:'核对与下载报告',exact:true}).waitFor()}
  if(role==='project_manager'){assert.equal(await s.page.getByRole('button',{name:/一键通过|批量通过/}).count(),0);await s.page.getByRole('button',{name:'开始证据复核',exact:true}).waitFor()}
  if(role==='technician'){await s.page.getByRole('button',{name:'修改退回件',exact:true}).waitFor();assert.equal(await s.page.getByText('今天已报完',{exact:true}).count(),0)}
  assert.equal(s.state.writes.length,0);await record(`role-${role}`,s)
 }
 {
  const s=await session('documenter');await s.page.goto(`${base}/project-control/reports?date=2026-06-02`);await s.page.getByText('周报正文',{exact:true}).waitFor()
  assert.equal(await s.page.getByRole('button',{name:/生成本期草稿|保存草稿|创建修订/}).count(),0);assert.notEqual(await s.page.locator('textarea:visible').first().getAttribute('readonly'),null)
  assert.equal(await s.page.locator('textarea:visible').first().inputValue(),'本期已提交正文')
  await s.page.goto(`${base}/images?focus=syn-image&from=${encodeURIComponent('/project-control/reports?date=2026-06-02')}`);await s.page.getByText('隔离现场照片.png',{exact:false}).first().waitFor();await s.page.getByRole('button',{name:'关闭影像详情',exact:true}).click();await s.page.getByRole('button',{name:'返回来源工作区',exact:false}).waitFor()
  assert.equal(await s.page.getByRole('tab',{name:'现场上传',exact:true}).count(),0);assert.equal(s.state.writes.length,0);await record('documenter-readonly-and-image-focus',s)
 }
 {
  const s=await session('project_manager');await s.page.goto(`${base}/review?focus=syn-target`);await s.page.locator('[data-testid="review-queue-item-syn-target"]').waitFor();await s.page.getByRole('heading',{name:'目标复核件',exact:true}).waitFor();assert.equal(s.state.writes.length,0);await record('review-focus-single-entry',s)
 }
 {
  const s=await session('project_manager');await s.page.goto(`${base}/project-control/reports?date=2026-06-02`);await s.page.getByText('周报正文',{exact:true}).waitFor();assert.equal(await s.page.locator('textarea:visible').first().inputValue(),'本期已提交正文')
  await s.page.getByRole('button',{name:'创建修订',exact:true}).click();await s.page.getByLabel('修订原因（至少 3 字）').fill('补充本期施工说明');await s.page.getByRole('button',{name:'创建修订草稿',exact:true}).click();await s.page.getByRole('combobox',{name:'报告版本'}).filter({hasText:'v2 · 草稿'}).waitFor()
  const text=s.page.locator('textarea:visible').first();await text.fill('修订后正文');await s.page.getByRole('button',{name:'保存草稿',exact:true}).click();await s.page.waitForFunction(()=>document.querySelector('textarea')?.value==='修订后正文');assert.ok(s.state.writes.some(w=>w.path.endsWith('/revisions')))
  await text.fill('这次放弃修改');s.page.once('dialog',d=>d.accept());await s.page.getByLabel('所属周（任选一周内日期）').fill('2026-06-03');await s.page.waitForFunction(()=>document.querySelector('textarea')?.value==='修订后正文')
  await s.page.getByLabel('所属周（任选一周内日期）').fill('2026-06-15');await s.page.getByText('本期尚无报告',{exact:true}).waitFor();assert.equal(await s.page.getByText('周报正文',{exact:true}).count(),0)
  await record('report-period-revision-save-discard',s)
 }
 {
  const s=await session('manager');await s.page.goto(`${base}/project-control/warnings`);await s.page.getByRole('tab',{name:'待处置 (1)',exact:true}).click();await s.page.getByText('测试计划滞后',{exact:true}).waitFor();await s.page.getByRole('button',{name:'查看办理',exact:true}).click();await s.page.getByLabel('由我负责跟进').check();await s.page.getByLabel('处理期限').fill('2026-06-10');await s.page.getByLabel('处置说明',{exact:true}).fill('已安排跟进');await s.page.getByRole('button',{name:'开始处置',exact:true}).click();await s.page.waitForFunction(()=>document.body.innerText.includes('开始处置成功'))
  const payload=s.state.writes.find(w=>w.path.endsWith('/transition')).payload;assert.equal(payload.owner_id,s.user.id);assert.equal(payload.due_date,'2026-06-10T23:59:59');await record('warning-owner-deadline',s)
 }
 {
  const s=await session('technician');await s.page.goto(`${base}/daily-logs/new?workpoint=syn-wp&date=2026-06-02&images=syn-image`);await s.page.waitForLoadState('networkidle');assert.equal(s.state.writes.length,0,'opening a new-log URL must not write');await s.page.getByRole('button',{name:'创建并填写',exact:true}).click();await s.page.waitForURL('**/daily-logs/syn-log');assert.deepEqual(s.state.writes.find(w=>w.path.endsWith('/syn-log/images')).payload,{image_ids:['syn-image']});await record('capture-to-confirmed-create-and-bind',s)
 }
 {
  const s=await session('admin',{multiProject:true});await s.page.goto(`${base}/daily-logs/syn-log`);await s.page.getByRole('button',{name:'记录操作',exact:true}).waitFor();await s.page.getByRole('combobox').first().click();await s.page.getByRole('option',{name:'隔离体验测试项目 B',exact:true}).click();await s.page.waitForURL('**/daily-logs');assert.equal(await s.page.getByRole('button',{name:'记录操作',exact:true}).count(),0);await record('project-switch-removes-entity-context',s)
 }
 {
  const s=await session('technician');await s.page.setViewportSize({width:390,height:844});await s.page.goto(`${base}/dashboard`);await s.page.waitForLoadState('networkidle');assert.ok(await s.page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'mobile horizontal overflow');await record('mobile-workbench-width',s)
 }
 {
  const s=await session('admin',{multiProject:true});await s.page.goto(`${base}/daily-logs/new?project_id=syn-b&workpoint=syn-wp&date=2026-06-02&images=syn-image`)
  await s.page.getByText(/采集记录来自另一项目/).waitFor();await s.page.waitForLoadState('networkidle');assert.equal(await s.page.getByRole('button',{name:'创建并填写',exact:true}).count(),1);assert.equal(await s.page.getByRole('button',{name:'创建并填写',exact:true}).isDisabled(),true);assert.equal(s.state.writes.length,0)
  await s.page.getByRole('button',{name:/切换到采集项目/}).click();await s.page.waitForFunction(()=>!document.body.innerText.includes('采集记录来自另一项目'));assert.equal(s.state.writes.length,0);assert.equal(new URL(s.page.url()).searchParams.get('images'),'syn-image');await record('mobile-handoff-requires-project-confirmation',s)
 }
 {
  const s=await session('technician',{unauthenticated:true})
  const dest='/daily-logs/new?project_id=syn-a&workpoint=syn-wp&date=2026-06-02&images=syn-image'
  await s.page.goto(`${base}${dest}`);await s.page.waitForURL('**/login');await s.page.locator('input').nth(0).fill('synthetic-user');await s.page.locator('input').nth(1).fill('synthetic-password');await s.page.getByRole('button',{name:'登录',exact:true}).click()
  await s.page.waitForURL(`**${dest}`);assert.equal(s.state.writes.filter(w=>w.path==='/daily-logs').length,0);await record('login-preserves-capture-handoff',s)
 }
 for (const mixedDates of [false, true]) {
  const s=await session('technician',{handler:async ({route,p,method,json,state})=>{
    if(p==='/images/upload'&&method==='POST'){
      state.uploadNumber+=1
      if(!mixedDates&&state.uploadNumber===2){await route.fulfill({status:500,contentType:'application/json',body:JSON.stringify({code:500,message:'合成上传故障'})});return true}
      const index=state.uploadNumber===1?1:2
      await json([{...image,id:`syn-upload-${index}`,capture_time:mixedDates&&index===2?'2026-06-03T08:00:00':'2026-06-02T08:00:00'}]);return true
    }
  }})
  await s.page.goto(`${base}/images?view=upload`)
  await s.page.getByRole('button',{name:/测试分项.*合成建议/}).click()
  await s.page.locator('#file-input').setInputFiles([{name:'one.png',mimeType:'image/png',buffer:png},{name:'two.png',mimeType:'image/png',buffer:png}])
  await s.page.getByRole('button',{name:'上传 2 个文件',exact:true}).click()
  if(!mixedDates){await s.page.getByRole('button',{name:'重试',exact:true}).waitFor();assert.equal(await s.page.locator('#file-input').isDisabled(),true);await s.page.getByRole('button',{name:'重试',exact:true}).click()}
  await s.page.getByRole('button',{name:'填写本批日报',exact:true}).waitFor()
  const dateInput=s.page.getByLabel('本次日报日期')
  assert.equal(await dateInput.inputValue(),mixedDates?'':'2026-06-02')
  if(mixedDates){assert.equal(await s.page.getByRole('button',{name:'填写本批日报',exact:true}).isDisabled(),true);await dateInput.fill('2026-06-03')}
  await s.page.getByRole('button',{name:'填写本批日报',exact:true}).click();assert.ok(s.page.url().includes('images=syn-upload-1,syn-upload-2'));assert.ok(s.page.url().includes(mixedDates?'date=2026-06-03':'date=2026-06-02'))
  await record(mixedDates?'mixed-capture-dates-require-choice':'upload-retry-retains-batch-and-exif-date',s)
 }
 for (const mode of ['certain-failure', 'unknown-date']) {
  const s=await session('technician',{handler:async ({route,p,method,json,state})=>{
    if(p==='/images/upload'&&method==='POST'){
      state.uploadNumber+=1
      if(mode==='certain-failure'&&state.uploadNumber===2){await route.fulfill({status:422,contentType:'application/json',body:JSON.stringify({code:422,message:'文件内容校验失败'})});return true}
      await json([{...image,id:`syn-upload-${state.uploadNumber}`,capture_time:mode==='unknown-date'&&state.uploadNumber===2?null:'2026-06-02T08:00:00'}]);return true
    }
  }})
  await s.page.goto(`${base}/images?view=upload`);await s.page.getByRole('button',{name:/测试分项.*合成建议/}).click()
  await s.page.locator('#file-input').setInputFiles([{name:'good.png',mimeType:'image/png',buffer:png},{name:'bad.png',mimeType:'image/png',buffer:png}]);await s.page.getByRole('button',{name:'上传 2 个文件',exact:true}).click()
  if(mode==='certain-failure'){
    await s.page.getByRole('button',{name:'移出本批',exact:true}).click();await s.page.getByRole('button',{name:'填写本批日报',exact:true}).waitFor()
    await s.page.getByRole('button',{name:'填写本批日报',exact:true}).click();assert.ok(s.page.url().includes('images=syn-upload-1'));assert.ok(!s.page.url().includes('syn-upload-2'));assert.equal(s.state.writes.length,2)
  }else{
    await s.page.getByText(/1 张拍摄日期未知/).waitFor();assert.equal(await s.page.getByLabel('本次日报日期').inputValue(),'');assert.equal(await s.page.getByRole('button',{name:'填写本批日报',exact:true}).isDisabled(),true)
  }
  await record(`batch-${mode}`,s)
 }
 {
  let finishPatch, startedPatch
  const pending=new Promise(resolve=>{startedPatch=resolve})
  const s=await session('project_manager',{handler:async ({p,method,json,state})=>{
    if(p==='/reports/weekly'&&method==='GET') {state.reports[0]={...state.reports[0],status:'draft',ai_narrative:{summary:'合成综述',risks:[],next_plan:'未采用的计划建议'}};await json(state.reports);return true}
    if(p==='/reports/weekly/syn-report'&&method==='PATCH') {startedPatch();await new Promise(resolve=>{finishPatch=resolve});await json(state.reports[0]);return true}
  }})
  await s.page.goto(`${base}/project-control/reports?date=2026-06-02`);await s.page.getByText('周报正文',{exact:true}).waitFor()
  await s.page.getByRole('button',{name:/^AI 综述/}).click();await s.page.getByRole('button',{name:'写入计划栏',exact:true}).waitFor()
  await s.page.locator('textarea:visible').first().fill('保存中的修订正文');await s.page.getByRole('button',{name:'保存草稿',exact:true}).click();await pending
  assert.equal(await s.page.getByRole('button',{name:'写入计划栏',exact:true}).isDisabled(),true);finishPatch();await s.page.getByRole('button',{name:'保存草稿',exact:true}).waitFor();await record('saving-locks-ai-plan-write',s)
 }
 {
  const s=await session('documenter');await s.page.goto(`${base}/project-control/reports?period=monthly&date=2026-06-01`);await s.page.getByText('月报正文',{exact:true}).waitFor();assert.equal(await s.page.getByLabel('月份').inputValue(),'2026-06');assert.equal(await s.page.locator('textarea:visible').first().inputValue(),'本期已提交正文');await record('monthly-period-and-body',s)
 }
} catch(e){results.failure=e.stack;process.exitCode=1} finally {results.finished_at=new Date().toISOString();fs.writeFileSync(path.join(out,'result.json'),JSON.stringify(results,null,2));console.log(JSON.stringify(results,null,2));await browser.close()}

