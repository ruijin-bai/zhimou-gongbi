/** Actual built App, explicitly synthetic effect APIs, no business DB/proxy/model. */
import assert from 'node:assert/strict'
import { mkdir,writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { chromium } from 'playwright'
const base=new URL(process.env.EFFECT_QUEUE_UI_BASE||'http://127.0.0.1:3204');assert.ok(base.hostname==='127.0.0.1'&&['3203','3204'].includes(base.port))
const baseline=process.env.EFFECT_QUEUE_BASELINE==='true',output=resolve('output/playwright',`effect-record-queue-${baseline?'baseline-':''}${new Date().toISOString().replace(/[:.]/g,'-')}`)
await mkdir(output,{recursive:true});const browser=await chromium.launch(),results=[]
const projects=['a','b'].map(id=>({id:`queue-${id}`,code:`SQ${id}`,name:`合成效果项目${id.toUpperCase()}`,status:'active',is_active:true}))
const study=(id='queue-study')=>({id,project_id:projects[0].id,title:id==='queue-study'?'合成完整复核研究':'合成另一研究',purpose:'review',source_kind:'synthetic',work_task_id:null,period_start:'2026-10-01',period_end:'2026-10-03',participant_ids:['queue-manager','queue-other'],git_version:'synthetic',migration_version:'synthetic',model_version:null,prompt_version:null,quality_criteria:['资料完整'],protocol:{measurement_steps:['同资料记录尝试','另一岗位核对'],independent_order_control:false},status:'frozen',version:12,created_by:'queue-manager',protocol_sha256:'p'.repeat(64),quality_sha256:'q'.repeat(64),frozen_by:'queue-manager',frozen_at:'2026-10-01T00:00:00Z',created_at:'2026-10-01T00:00:00Z',updated_at:'2026-10-03T00:00:00Z',source_evidence_status:'declared_unverified'})
function fixture(options){
 const studies=[study(),study('queue-second')];if(options.closed)studies[0].status='closed'
 const make=(i,extra={})=>({id:`queue-record-${i}`,study_id:studies[0].id,project_id:projects[0].id,logical_id:`logical-${i}`,revision:2,study_version:10,operator_id:i===2?'queue-manager':'queue-other',source_kind:'synthetic',pair_id:i<=6?'合成配对A':'合成配对B',input_sha256:'i'.repeat(64),method:i%2?'manual':'system',attempt_status:'completed',active_minutes:'10',wait_minutes:null,review_minutes:'1',rework_minutes:null,time_basis:{active_minutes:{kind:'stopwatch',reference:'合成计时'}},wall_started_at:null,wall_ended_at:null,actual_cost:null,currency:null,bill_reference:null,fallback_for_id:null,output_sha256:null,note:'仅合成使用走查',measurement_sha256:String(i).padStart(64,'0'),protocol_sha256:studies[0].protocol_sha256,quality_sha256:studies[0].quality_sha256,current_revision:true,human_labor_minutes:null,wall_elapsed_minutes:null,quality_review:null,all_reviews:[],inclusion_exclusion_reasons:['source_declared_unverified'],created_at:'2026-10-02T00:00:00Z',cost_evidence_status:'declared_unverified',verified_actual_cost:null,...extra})
 const rows=Array.from({length:11},(_,i)=>make(i+1));rows[4].attempt_status='failed';rows[5].attempt_status='refused';rows[6].attempt_status='not_run'
 const makeReview=(row,result='accepted',extra={})=>({id:`review-${row.id}`,measurement_id:row.id,measurement_revision:row.revision,measurement_sha256:row.measurement_sha256,reviewed_by:'queue-manager',quality_result:result,criteria_results:{资料完整:true},evidence_reference:'合成独立核对',note:null,created_at:'2026-10-03T00:00:00Z',review_sha256:'r'.repeat(64),study_version:11,...extra})
 for(const [index,result]of [[2,'accepted'],[3,'needs_revision'],[8,'insufficient'],[9,'rejected']])rows[index].quality_review=makeReview(rows[index],result)
 rows[7].quality_review=makeReview(rows[7],'accepted',{measurement_sha256:'old-hash'})
 rows.push(make(12,{current_revision:false,pair_id:'仅历史配对',revision:1}),make(13,{current_revision:false,pair_id:'仅历史配对',revision:1}))
 if(options.empty)rows.length=0
 if(options.allPassed)for(const row of rows){row.attempt_status='completed';row.quality_review=makeReview(row,'accepted',{reviewed_by:row.operator_id==='queue-manager'?'queue-other':'queue-manager'})}
 return{studies,rows,makeReview}
}
async function session(options={}){
 const actor={id:'queue-manager',role:options.role||'manager',username:'synthetic-queue',full_name:'合成经理',project_ids:projects.map(p=>p.id)},state={...fixture(options),reads:[],writes:[],unexpected:[],errors:[],external:[]}
 const context=await browser.newContext({serviceWorkers:'block',acceptDownloads:true,viewport:options.mobile?{width:390,height:844}:{width:1440,height:960}})
 await context.addInitScript(({actor,pid,origin})=>{if(location.origin===origin){localStorage.setItem('token','synthetic-queue-token');localStorage.setItem('user',JSON.stringify(actor));localStorage.setItem('currentProjectId',pid)}},{actor,pid:projects[0].id,origin:base.origin})
 await context.route('**/*',async route=>{
  const req=route.request(),url=new URL(req.url()),path=url.pathname.replace(/^\/api\/v1/,''),method=req.method(),pid=url.searchParams.get('project_id')||projects[0].id
  if(url.origin!==base.origin){state.external.push(url.origin);return route.abort()};if(!url.pathname.startsWith('/api/'))return route.continue()
  state.reads.push({path,method,query:url.search});const reply=(data,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify({code:status,message:'explicit synthetic queue fixture',data})})
  if(method!=='GET'){
   const payload=req.postDataJSON();state.writes.push({path,method,payload});const match=path.match(/^\/effects\/studies\/queue-study\/measurements\/([^/]+)\/reviews$/)
   if(path==='/effects/studies/queue-study/close'&&method==='POST'){
    assert.deepEqual(payload,{expected_version:state.studies[0].version})
    if(options.closeUnavailable)return reply(null,503)
    if(options.closeConflict&&!state.conflictSent){state.conflictSent=true;state.studies[0].version++;return reply(null,409)}
    state.studies[0].status='closed';state.studies[0].version++;return reply(state.studies[0])
   }
   if(match&&method==='POST'){const row=state.rows.find(r=>r.id===match[1]);assert.equal(payload.expected_measurement_sha256,row.measurement_sha256);assert.equal(payload.expected_version,state.studies[0].version);row.quality_review=state.makeReview(row,payload.quality_result,{criteria_results:payload.criteria_results});state.studies[0].version++;return reply(row.quality_review)}
   state.unexpected.push({path,method});return route.abort()
  }
  if(path==='/auth/me')return reply(actor);if(path==='/projects')return reply(projects)
  if(path==='/warnings/inbox/messages')return reply({items:[],total:0,unread:0,page:1,page_size:20})
  if(path==='/ledger/tasks')return reply({items:[]})
  if(path==='/effects/participants')return reply([actor,{id:'queue-other',role:'technician',username:'synthetic-other',full_name:'合成现场工程师'}])
  if(path==='/effects/studies')return reply(pid===projects[0].id?state.studies:[])
  const match=path.match(/^\/effects\/studies\/([^/]+)(?:\/(measurements|summary|export))?$/)
  if(match){const current=state.studies.find(s=>s.id===match[1]);const rows=match[1]==='queue-study'?state.rows:[]
   if(!match[2])return reply(current);if(match[2]==='measurements')return reply(rows)
   if(match[2]==='export')return route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({study:current,measurements:rows})})
   const currentRows=rows.filter(r=>r.current_revision),groups=Object.fromEntries(['real_capture','demo','synthetic','legacy_unknown'].map(kind=>[kind,{current_attempt_count:kind==='synthetic'?currentRows.length:0,all_revision_count:kind==='synthetic'?rows.length:0,statuses:Object.fromEntries(['completed','failed','refused','not_run'].map(status=>[status,kind==='synthetic'?currentRows.filter(r=>r.attempt_status===status).length:0]))}]))
   return reply({study:current,queue_count:currentRows.length,all_revision_count:rows.length,source_groups:groups,pairs:['合成配对A','合成配对B'].filter(pair => currentRows.some(row => row.pair_id === pair)).map(pair_id=>({pair_id,source_kind:'synthetic',comparison_level:'insufficient',manual_labor_minutes:null,system_attempt_labor_minutes:null,system_workflow_labor_minutes_including_fallback:null,observed_difference_minutes:null,recorded_difference_percent:null,strict_savings_percent:null,exclusion_reasons:['independent_same_quality_review_unknown'],measurement_ids:rows.filter(r=>r.pair_id===pair_id).map(r=>r.id)})),declared_amounts_by_currency:{},cost_records_with_unknown_currency:0,duplicate_cost_references:[],verified_actual_cost:null,strict_savings_percent:null,limitations:[],evidence_status:'declared_unverified'})
  }
  state.unexpected.push({path,method});return route.abort()
 })
 const page=await context.newPage();page.setDefaultTimeout(10000);page.on('pageerror',error=>state.errors.push(error.message))
 await page.goto(`${base.origin}/project-control/ledger?view=effects&study_id=queue-study`,{waitUntil:'domcontentloaded'})
 return{context,page,state}
}
const queue=s=>s.page.getByTestId('effect-record-queue'),cards=s=>queue(s).getByTestId('effect-record-card')
const choose=async(s,label,value)=>{await s.page.getByRole('combobox',{name:label,exact:['记录筛选','配对组'].includes(label)}).click();await s.page.getByRole('option',{name:value,exact:true}).click()}
async function run(name,options,check){if(process.env.EFFECT_QUEUE_CASE_FILTER&&!name.includes(process.env.EFFECT_QUEUE_CASE_FILTER))return;let s;try{s=await session(options);await s.page.getByText('合成完整复核研究',{exact:true}).waitFor();await check(s);assert.deepEqual(s.state.unexpected,[]);assert.deepEqual(s.state.errors,[]);assert.deepEqual(s.state.external,[]);results.push({name,passed:true});console.log(`PASS ${name}`)}catch(error){results.push({name,passed:false,error:error.message,unexpected:s?.state.unexpected,reads:s?.state.reads,browser_errors:s?.state.errors,body:s?(await s.page.locator('body').innerText()).slice(0,4500):''});console.error(`FAIL ${name}: ${error.message.split('\n')[0]}`);await s?.page.screenshot({path:resolve(output,`failure-${results.length}.png`),fullPage:true}).catch(()=>{})}finally{await s?.context.close()}}
try{
 for(const mobile of [false,true])await run(`R26 visible review queue ${mobile?'390':'1440'}`,{mobile},async s=>{
  await queue(s).waitFor({timeout:baseline?2000:10000});assert.equal(await cards(s).count(),5)
  const counts=queue(s).getByTestId('effect-queue-counts');await counts.getByText('当前尝试 11',{exact:true}).waitFor();await counts.getByText('待独立复核 7',{exact:true}).waitFor();await counts.getByText('需补充或修订 3',{exact:true}).waitFor();await counts.getByText('已独立通过 1',{exact:true}).waitFor()
  await queue(s).getByText('匹配 13 条 · 显示 1–5 条',{exact:true}).waitFor();await s.page.getByText('完整采集队列 · 当前尝试 11 条，含历史修订 13 条',{exact:true}).waitFor()
  assert.equal(await cards(s).filter({hasText:'操作人 合成经理'}).getByRole('button',{name:'独立质量复核',exact:true}).isDisabled(),true)
  if(mobile)assert.equal(await s.page.evaluate(()=>document.documentElement.scrollWidth<=390),true)
  await queue(s).evaluate(el=>window.scrollTo({top:window.scrollY+el.getBoundingClientRect().top-100,behavior:'instant'}));await s.page.screenshot({path:resolve(output,`queue-${mobile?'390':'1440'}.png`),fullPage:false});assert.equal(s.state.writes.length,0)
 })
 if(!baseline){
  for(const mobile of [false,true])await run(`R27 complete closure checklist ${mobile?'390':'1440'} ignores queue filters`,{mobile},async s=>{
   await choose(s,'记录筛选','已独立通过');assert.equal(await cards(s).count(),1)
   await s.page.getByRole('button',{name:'结束采集',exact:true}).click();const dialog=s.page.getByRole('dialog',{name:'结束本次采集',exact:true})
   await dialog.getByText('当前尝试 11',{exact:true}).waitFor();await dialog.getByText('历史修订 2',{exact:true}).waitFor();await dialog.getByText('质量条件通过 1',{exact:true}).waitFor()
   await dialog.getByText('待独立复核 7 条；需补充或修订 3 条',{exact:true}).waitFor();await dialog.getByText('失败、拒答或未执行 3 条',{exact:true}).waitFor();await dialog.getByText('对照依据不足：2 组',{exact:true}).waitFor()
   await dialog.getByText('查看对照依据不足的配对组',{exact:true}).click();await dialog.getByText('合成配对A',{exact:true}).waitFor();await dialog.getByText('合成配对B',{exact:true}).waitFor()
   assert.equal(await dialog.getByRole('button',{name:'确认结束',exact:true}).isEnabled(),true)
   if(mobile)assert.equal(await s.page.evaluate(()=>document.documentElement.scrollWidth<=390),true)
   await s.page.waitForFunction(()=>{const dialog=document.querySelector('[role="dialog"]');if(!dialog)return false;for(let node=dialog;node;node=node.parentElement)if(Number(getComputedStyle(node).opacity)<1)return false;return true})
   await s.page.screenshot({path:resolve(output,`closure-${mobile?'390':'1440'}.png`),fullPage:false})
   await dialog.getByRole('button',{name:'继续采集',exact:true}).click();await dialog.waitFor({state:'hidden'});assert.equal(s.state.writes.length,0);assert.equal(await cards(s).count(),1)
   await s.page.getByRole('button',{name:'结束采集',exact:true}).click();await s.page.getByRole('dialog',{name:'结束本次采集',exact:true}).getByRole('button',{name:'确认结束',exact:true}).click()
   await s.page.getByText('本研究已结束，完整记录仍可核对与导出。',{exact:true}).waitFor();assert.equal(s.state.writes.length,1);assert.equal(s.state.writes[0].path,'/effects/studies/queue-study/close');assert.equal(await s.page.getByRole('button',{name:'结束采集',exact:true}).count(),0)
   assert.equal(s.state.rows.length,13);assert.equal(s.state.rows.filter(r=>r.attempt_status!=='completed').length,3)
  })
  await run('R27 empty study is explicitly not completed capture', {empty:true}, async s=>{
   await s.page.getByRole('button',{name:'结束采集',exact:true}).click();const dialog=s.page.getByRole('dialog',{name:'结束本次采集',exact:true})
   await dialog.getByText('当前尝试 0',{exact:true}).waitFor();await dialog.getByText('对照依据不足：0 组',{exact:true}).waitFor();await dialog.getByText('尚无当前尝试。结束后不能补录；这份研究不能作为已完成实际采集的证明。',{exact:true}).waitFor();assert.equal(s.state.writes.length,0)
  })
  await run('R27 all quality passed still not real certified effects', {allPassed:true}, async s=>{
   await s.page.getByRole('button',{name:'结束采集',exact:true}).click();const dialog=s.page.getByRole('dialog',{name:'结束本次采集',exact:true})
   await dialog.getByText('质量条件通过 11',{exact:true}).waitFor();await dialog.getByText('待独立复核 0 条；需补充或修订 0 条',{exact:true}).waitFor();await dialog.getByText('结束采集不代表真实来源或费用已核验，也不形成严格节省比例或项目落地结论。质量条件通过仅指精确记录版本的独立人工声明。',{exact:true}).waitFor();assert.equal(s.state.writes.length,0)
  })
  await run('R27 CAS conflict retains dialog and requires fresh full queue', {closeConflict:true}, async s=>{
   await s.page.getByRole('button',{name:'结束采集',exact:true}).click();const dialog=s.page.getByRole('dialog',{name:'结束本次采集',exact:true});await dialog.getByRole('button',{name:'确认结束',exact:true}).click()
   await dialog.getByText('研究版本已变化，请选择“继续采集”，重新核对当前完整队列后再结束。本次未覆盖新版本。',{exact:true}).waitFor();assert.equal(await dialog.getByRole('button',{name:'确认结束',exact:true}).isDisabled(),true);assert.equal(s.state.studies[0].status,'frozen');assert.equal(s.state.writes.length,1)
   await dialog.getByRole('button',{name:'继续采集',exact:true}).click();await dialog.waitFor({state:'hidden'});await s.page.getByRole('button',{name:'结束采集',exact:true}).click();await s.page.getByRole('dialog',{name:'结束本次采集',exact:true}).getByText('研究版本 13 · 核对完整队列，包含当前页面未显示的记录',{exact:true}).waitFor();assert.equal(await s.page.getByRole('dialog',{name:'结束本次采集',exact:true}).getByRole('button',{name:'确认结束',exact:true}).isEnabled(),true)
  })
  await run('R27 failed close retains full checklist and can be cancelled', {closeUnavailable:true}, async s=>{
   await s.page.getByRole('button',{name:'结束采集',exact:true}).click();const dialog=s.page.getByRole('dialog',{name:'结束本次采集',exact:true});await dialog.getByRole('button',{name:'确认结束',exact:true}).click()
   await dialog.getByText('效果采集服务尚未就绪，请联系管理员核对数据库版本。',{exact:true}).waitFor();await dialog.getByText('当前尝试 11',{exact:true}).waitFor();assert.equal(s.state.studies[0].status,'frozen');assert.equal(s.state.writes.length,1)
   await dialog.getByRole('button',{name:'继续采集',exact:true}).click();await dialog.waitFor({state:'hidden'});assert.equal(s.state.rows.length,13)
  })
  await run('R26 pending filter keeps failed and stale review; current passing record excluded',{},async s=>{
   await choose(s,'记录筛选','待独立复核');await queue(s).getByText('匹配 7 条 · 显示 1–5 条',{exact:true}).waitFor()
   await s.page.getByRole('button',{name:'Go to page 2',exact:true}).click();await cards(s).filter({hasText:'版本 2 · 当前'}).first().waitFor();assert.equal(await cards(s).count(),2)
   assert.ok((await cards(s).allTextContents()).some(t=>t.includes('尚未有效独立复核')))
   await choose(s,'记录筛选','需补充或修订');assert.equal(await cards(s).count(),3)
   await choose(s,'记录筛选','失败、拒答或未执行');assert.equal(await cards(s).count(),3);await queue(s).getByTestId('effect-queue-counts').getByText('当前尝试 11',{exact:true}).waitFor();assert.equal(s.state.writes.length,0)
  })
  await run('R26 exact pair/search/page/history and no-match clear do not change complete summary',{},async s=>{
   await choose(s,'配对组','仅历史配对');assert.equal(await cards(s).count(),2);await s.page.getByLabel('显示历史修订',{exact:true}).uncheck();await queue(s).getByText('没有匹配的记录，可清除筛选查看完整队列。',{exact:true}).waitFor()
   await queue(s).getByRole('button',{name:'清除筛选',exact:true}).click();await queue(s).getByText('匹配 11 条 · 显示 1–5 条',{exact:true}).waitFor()
   await queue(s).getByLabel('查找配对或操作人',{exact:true}).fill('没有此人员');assert.equal(await cards(s).count(),0)
   await queue(s).getByRole('button',{name:'清除筛选',exact:true}).click();await s.page.getByRole('button',{name:'Go to page 3',exact:true}).click();assert.equal(await cards(s).count(),1)
   await choose(s,'配对组','合成配对A');await queue(s).getByText('匹配 6 条 · 显示 1–5 条',{exact:true}).waitFor();assert.equal(s.state.writes.length,0)
  })
  await run('R26 manager reviews exact selected pending record and filter refreshes without false pass',{},async s=>{
   await choose(s,'记录筛选','待独立复核');const card=cards(s).filter({hasText:'合成配对A · 操作人 合成现场工程师'}).first()
   await card.getByRole('button',{name:'独立质量复核',exact:true}).click();const dialog=s.page.getByRole('dialog',{name:'独立质量复核 · 版本 2',exact:true})
   await dialog.getByText(/被复核记录摘要：0{63}1/).waitFor();await choose(s,'条件1结论','通过');await choose(s,'总体质量结论','质量条件全部通过');await dialog.getByRole('button',{name:'保存独立复核',exact:true}).click()
   await queue(s).getByTestId('effect-queue-counts').getByText('待独立复核 6',{exact:true}).waitFor();assert.equal(s.state.writes.length,1);assert.equal(s.state.writes[0].payload.expected_measurement_sha256,'0'.repeat(63)+'1')
   await queue(s).getByText('匹配 6 条 · 显示 1–5 条',{exact:true}).waitFor()
  })
  for(const role of ['technician','documenter'])await run(`R26 ${role} read-only review controls respect existing role`,{role},async s=>{
   assert.equal(await s.page.getByRole('button',{name:'结束采集',exact:true}).count(),0)
   await choose(s,'记录筛选','待独立复核');assert.equal(await queue(s).getByRole('button',{name:'独立质量复核',exact:true}).count(),0)
   if(role==='technician')assert.equal(await cards(s).filter({hasText:'操作人 合成经理'}).getByRole('button',{name:'追加修订',exact:true}).count(),1)
   else assert.equal(await queue(s).getByRole('button',{name:'追加修订',exact:true}).count(),0)
   assert.equal(s.state.writes.length,0)
  })
  await run('R26 closed study retains actionable classifications without write controls',{closed:true},async s=>{
   await choose(s,'记录筛选','需补充或修订');assert.equal(await cards(s).count(),3);assert.equal(await queue(s).getByRole('button',{name:'独立质量复核',exact:true}).count(),0);assert.equal(await queue(s).getByRole('button',{name:'追加修订',exact:true}).count(),0);assert.equal(s.state.writes.length,0)
  })
  await run('R26 study/project change resets previous filters and hides previous queue',{},async s=>{
   await choose(s,'记录筛选','待独立复核');await queue(s).getByLabel('查找配对或操作人',{exact:true}).fill('没有此人员');await choose(s,'选择使用研究','合成另一研究 · 合成 · 已冻结 · 可采集')
   await queue(s).getByLabel('查找配对或操作人',{exact:true}).waitFor();assert.equal(await queue(s).getByLabel('查找配对或操作人',{exact:true}).inputValue(),'');await queue(s).getByText('当前尝试 0',{exact:true}).waitFor()
   await s.page.getByRole('combobox').filter({hasText:projects[0].name}).click();await s.page.getByRole('option',{name:projects[1].name,exact:true}).click();await s.page.getByText('当前项目还没有使用研究',{exact:true}).waitFor();assert.equal(await queue(s).count(),0);assert.equal(s.state.writes.length,0)
  })
  await run('R26 filtered view still exports complete unfiltered thirteen-record queue',{},async s=>{
   await choose(s,'记录筛选','已独立通过');assert.equal(await cards(s).count(),1)
   await s.page.getByRole('button',{name:'逐组人工与系统对照 · 2 组',exact:true}).click();await s.page.getByText('合成配对A · 对照依据不足',{exact:true}).waitFor();await s.page.getByText('合成配对B · 对照依据不足',{exact:true}).waitFor()
   const downloadPromise=s.page.waitForEvent('download');await s.page.getByRole('button',{name:'导出完整JSON',exact:true}).click();const download=await downloadPromise;const stream=await download.createReadStream();let bytes='';for await(const chunk of stream)bytes+=chunk.toString('utf8')
   const exported=JSON.parse(bytes);assert.equal(exported.measurements.length,13);assert.equal(exported.measurements.filter(r=>r.current_revision).length,11);assert.equal(s.state.writes.length,0)
   const exportRead=s.state.reads.find(r=>r.path.endsWith('/export'));assert.equal(new URLSearchParams(exportRead.query).get('format'),'json');assert.equal(new URLSearchParams(exportRead.query).has('filter'),false)
  })
 }
}finally{await browser.close();const summary={scope:'R26 built App explicit synthetic effects only',cases:results.length,passed:results.filter(r=>r.passed).length,failed:results.filter(r=>!r.passed).length,results,output};await writeFile(resolve(output,'summary.json'),JSON.stringify(summary,null,2)+'\n');console.log(JSON.stringify({cases:summary.cases,passed:summary.passed,failed:summary.failed,output}));if(summary.failed)process.exitCode=1}
