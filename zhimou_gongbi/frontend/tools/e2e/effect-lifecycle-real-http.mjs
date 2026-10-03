/** Current frozen full App + migrated owned PG. No business API fulfilment, seeded effects or model calls. */
import assert from 'node:assert/strict'
import { readFile,mkdir,writeFile } from 'node:fs/promises'
import { resolve,dirname,basename } from 'node:path'
import { createHash } from 'node:crypto'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'
const fixturePath=resolve(process.env.ZHIMOU_DECISION_FIXTURE),fixture=JSON.parse(await readFile(fixturePath,'utf8')),root=resolve(fixture.run_root)
const repo=resolve(dirname(fileURLToPath(import.meta.url)),'../../../..')
assert.equal(dirname(root),resolve(repo,'.runtime'));assert.match(basename(root),/^mainline-pg-\d{8}T\d{6}Z-[a-f0-9]{12}$/)
assert.equal(fixture.scope,'R28 owned synthetic migrated PostgreSQL full App only');assert.equal(fixturePath,resolve(root,'r28-fixture.json'))
const ui=new URL(process.env.ZHIMOU_DECISION_UI_BASE),api=new URL(`http://127.0.0.1:${process.env.ZHIMOU_DECISION_HTTP_PORT}`)
for(const url of [ui,api]){assert.equal(url.hostname,'127.0.0.1');assert.ok(Number(url.port)>1024&&!['3000','3100','8000','8001','8101'].includes(url.port))}
const marker=await(await fetch(new URL('/_isolated/effect-lifecycle',api))).json();assert.equal(marker.scope,fixture.scope);assert.equal(resolve(marker.run_root),root);assert.ok(marker.pid>0)
const output=resolve(root,`effect-lifecycle-real-ui-${new Date().toISOString().replace(/[:.]/g,'-')}`);await mkdir(output)
const input=resolve(root,'r28-input.txt'),inputHash=createHash('sha256').update(await readFile(input)).digest('hex'),[a,b]=fixture.projects
const codes=['dictionary','units','p6_source','roles','ai','report_template','backup','restore','trial']
const phaseLabels={dictionary:'字典配置',units:'单位核对',p6_source:'P6来源绑定',roles:'岗位核对',ai:'AI使用配置',report_template:'报告模板',backup:'备份记录',restore:'恢复验证',trial:'试运行'}
const tokens=new Map(),result={status:'running',scope:fixture.scope,cases:[],api_errors:[],browser_errors:[],external_requests:[],unexpected_mutations:[],requests:[],negative_checks:[],marker}
const browser=await chromium.launch(),contexts=[]
const esc=text=>text.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')
async function session(role,mobile,project,studyId){
 const context=await browser.newContext({serviceWorkers:'block',acceptDownloads:true,viewport:mobile?{width:390,height:844}:{width:1440,height:960}});contexts.push(context)
 await context.addInitScript(({origin,id})=>{if(location.origin===origin)localStorage.setItem('currentProjectId',id)},{origin:ui.origin,id:project.id})
 await context.route('**/*',async route=>{const url=new URL(route.request().url());if(url.origin!==ui.origin){result.external_requests.push(url.origin);return route.abort()}return route.continue()})
 const page=await context.newPage();page.setDefaultTimeout(15000);page.on('pageerror',error=>result.browser_errors.push(error.message))
 page.on('response',async response=>{const req=response.request(),url=new URL(response.url());if(!url.pathname.startsWith('/api/'))return;result.requests.push({role,method:req.method(),path:url.pathname,status:response.status()});if(response.status()>=400)result.api_errors.push({role,path:url.pathname,status:response.status()});if(req.method()!=='GET'&&url.pathname!=='/api/v1/auth/login'&&!url.pathname.startsWith('/api/v1/effects/'))result.unexpected_mutations.push({role,path:url.pathname});if(url.pathname==='/api/v1/auth/login'&&response.ok()){const body=await response.json();assert.equal(body.data.user.id,fixture.users[role].id);tokens.set(role,body.data.access_token)}})
 await page.goto(`${ui.origin}/project-control/ledger?view=effects${studyId?`&study_id=${studyId}`:''}`)
 await page.getByRole('textbox',{name:'用户名',exact:true}).fill(fixture.users[role].username);await page.getByLabel('密码',{exact:true}).fill('R28-Only-Synthetic-2026!');await page.getByRole('button',{name:'登录',exact:true}).click()
 await page.getByRole('heading',{name:'使用效果与复用',exact:true}).waitFor();await ready(page);return page
}
async function ready(page){await page.waitForFunction(()=>{const buttons=[...document.querySelectorAll('button')];const refresh=buttons.find(b=>b.textContent==='刷新');return refresh&&!refresh.disabled})}
async function select(page,label,option,scope=page){await scope.getByRole('combobox',{name:new RegExp(`^${esc(label)}`)}).click();await page.getByRole('option',{name:option,exact:typeof option==='string'}).click()}
async function people(page,dialog){await dialog.getByRole('combobox',{name:/^实际参与人员/}).click();for(const role of ['tech_a','tech_b'])await page.getByRole('option',{name:fixture.users[role].full_name,exact:true}).click();await page.keyboard.press('Escape')}
async function submit(page,suffix,operation){const wait=page.waitForResponse(r=>new URL(r.url()).pathname===`/api/v1/effects${suffix}`&&r.request().method()!=='GET');await operation();const response=await wait;assert.equal(response.status(),200);const body=await response.json();assert.equal(body.code,200);await ready(page);return body.data}
async function read(role,project,suffix,method='GET',data,expected=200){assert.ok(tokens.has(role));const url=new URL('/api/v1/effects'+suffix,api);url.searchParams.set('project_id',project.id);const response=await fetch(url,{method,redirect:'error',headers:{Authorization:`Bearer ${tokens.get(role)}`,...(data===undefined?{}:{'Content-Type':'application/json'})},body:data===undefined?undefined:JSON.stringify(data)});assert.equal(response.status,expected);const body=await response.json();if(expected!==200)result.negative_checks.push({role,suffix,status:expected});return body.data}
const queue=page=>page.getByTestId('effect-record-queue')
async function pair(page,value){await select(page,'配对组',value,queue(page));return queue(page).getByTestId('effect-record-card')}
async function protocol(page,title,project,index,editing=false){
 await page.getByRole('button',{name:editing?'编辑协议草稿':'新建使用研究',exact:true}).click();const dialog=page.getByRole('dialog')
 await dialog.getByLabel('研究名称',{exact:false}).fill(title)
 if(!editing){await select(page,'测量工作','项目配置',dialog);await select(page,'资料来源性质','合成',dialog)}
 await select(page,'关联施工任务',`${fixture.tasks[index].name} · m³`,dialog);await people(page,dialog)
 if(!editing){await dialog.getByLabel('测量步骤（每行一步）',{exact:false}).fill('合成输入按冻结要求操作\n独立岗位逐项核对');await dialog.getByLabel('相同质量条件（每行一条）',{exact:false}).fill('合成资料与配置逐项一致');await dialog.getByRole('checkbox',{name:'建立可复用配置模板',exact:true}).check()}
 await dialog.getByLabel('软件版本（未知可空）',{exact:true}).fill('b8569600');await dialog.getByLabel('数据库版本（未知可空）',{exact:true}).fill('046_measure_decisions')
 const suffix=editing?`/studies/${editing.id}`:'/studies',value=await submit(page,suffix,()=>dialog.getByRole('button',{name:'保存草稿',exact:true}).click());await dialog.waitFor({state:'hidden'});assert.equal(value.project_id,project.id);return value
}
async function freeze(page,study){const value=await submit(page,`/studies/${study.id}/freeze`,()=>page.getByRole('button',{name:'冻结协议，开始采集',exact:true}).click());assert.equal(value.status,'frozen');return value}
async function attempt(page,study,pairId,options={}){
 if(options.step){const row=page.getByText(phaseLabels[options.step],{exact:true}).locator('..').locator('..');await row.getByRole('button',{name:'登记本步工作',exact:true}).click()}else await page.getByRole('button',{name:'记录实际尝试',exact:true}).click()
 const dialog=page.getByRole('dialog',{name:'记录一次实际尝试',exact:true});await dialog.getByRole('textbox',{name:/^配对名称/}).fill(pairId)
 if(options.system)await select(page,'完成方法','使用智眸工笔',dialog)
 if(options.status)await select(page,'实际结果',{failed:'失败',refused:'拒答',not_run:'未执行'}[options.status],dialog)
 if(options.fallback)await select(page,'失败后人工回退',new RegExp(`${esc(pairId)} · 系统失败`),dialog)
 else {await select(page,'共用资料依据','选择本机资料计算摘要',dialog);await dialog.locator('input[type="file"]').setInputFiles(input);await dialog.getByText(`SHA256：${inputHash}`,{exact:true}).waitFor()}
 if(!options.unknown)for(const [label,value]of Object.entries({主动工作:options.active||'1',被动等待:'0',人工复核:'0',返工:'0'})){await dialog.getByLabel(`${label}（分钟）`,{exact:true}).fill(value);await dialog.getByLabel(`${label}实测依据`,{exact:true}).fill('SYNTHETIC ONLY: independent workflow acceptance')}
 if(options.zeroCost){await dialog.getByLabel('实际费用声明（未知留空）',{exact:true}).fill('0');await dialog.getByLabel('账单币种',{exact:true}).fill('NGN');await dialog.getByLabel('实际账单引用（可空）',{exact:true}).fill('R28-SYNTHETIC-ZERO')}
 await dialog.getByLabel('实际操作与失败说明',{exact:true}).fill('仅合成软件流程验证，不证明真实现场、费用或推广。')
 const row=await submit(page,`/studies/${study.id}/measurements`,()=>dialog.getByRole('button',{name:'保存实际尝试',exact:true}).click());await dialog.waitFor({state:'hidden'});assert.equal(row.input_sha256,inputHash);if(options.unknown)assert.equal(row.active_minutes,null);return row
}
async function review(page,study,row,accepted=true){
 const cards=await pair(page,row.pair_id);let card=cards.filter({has:page.getByText(`版本 ${row.revision} · 当前`,{exact:true})}).filter({hasText:fixture.users[row.operator_id===fixture.users.tech_b.id?'tech_b':'tech_a'].full_name}).filter({hasText:row.method==='manual'?'人工方法':'使用智眸工笔'});card=row.fallback_for_id?card.filter({hasText:'失败后人工回退'}):card.filter({hasNotText:'失败后人工回退'})
 await card.getByRole('button',{name:'独立质量复核',exact:true}).click();const dialog=page.getByRole('dialog',{name:`独立质量复核 · 版本 ${row.revision}`,exact:true});await dialog.getByText(`被复核记录摘要：${row.measurement_sha256}`,{exact:true}).waitFor()
 if(accepted)for(let i=1;i<=study.quality_criteria.length;i++)await select(page,`条件${i}结论`,'通过',dialog)
 await select(page,'总体质量结论',accepted?'质量条件全部通过':'依据不足',dialog);await dialog.getByLabel('复核依据引用（可空）',{exact:true}).fill('R28 synthetic independent evidence')
 const saved=await submit(page,`/studies/${study.id}/measurements/${row.id}/reviews`,()=>dialog.getByRole('button',{name:'保存独立复核',exact:true}).click());await dialog.waitFor({state:'hidden'});assert.equal(saved.measurement_sha256,row.measurement_sha256);assert.notEqual(saved.reviewed_by,row.operator_id)
}
async function screenshot(page,name){await page.waitForFunction(()=>{const d=document.querySelector('[role="dialog"]');if(!d)return true;for(let e=d;e;e=e.parentElement)if(Number(getComputedStyle(e).opacity)<1)return false;return true});await page.screenshot({path:resolve(output,name),fullPage:false});assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))}
async function exported(page,format){const wait=page.waitForEvent('download');await page.getByRole('button',{name:`导出完整${format.toUpperCase()}`,exact:true}).click();const download=await wait,stream=await download.createReadStream();let bytes='';for await(const chunk of stream)bytes+=chunk.toString('utf8');await writeFile(resolve(output,`${format}-${Date.now()}.${format}`),bytes);return bytes}
try{
 for(const mobile of [false,true]){
  const label=mobile?'390':'1440',item={name:`native lifecycle and controlled nine-step reuse ${label}`,passed:false},title=`R28合成协议·${label}`,targetTitle=`R28合成目标·${label}`;let page
  try{
   page=await session('manager_a',mobile,a);let source=await protocol(page,title,a,0);assert.equal(source.protocol.implementation_steps.length,9);source=await freeze(page,source)
   const manualPage=await session('tech_a',mobile,a,source.id);const manual=await attempt(manualPage,source,'configuration:trial:shared',{active:'10'})
   const systemPage=await session('tech_b',mobile,a,source.id);await systemPage.getByRole('button',{name:'刷新',exact:true}).click();await ready(systemPage);const failed=await attempt(systemPage,source,'configuration:trial:shared',{system:true,status:'failed',unknown:true})
   await manualPage.getByRole('button',{name:'刷新',exact:true}).click();await ready(manualPage);const fallback=await attempt(manualPage,source,'configuration:trial:shared',{fallback:true,active:'3'})
   assert.equal(fallback.fallback_for_id,failed.id)
   const reviewer=await session('manager_b',mobile,a,source.id);source=await read('manager_b',a,`/studies/${source.id}`);await review(reviewer,source,manual);await review(reviewer,source,failed,false);await review(reviewer,source,fallback)
   await page.getByRole('button',{name:'刷新',exact:true}).click();await ready(page);await select(page,'记录筛选','已独立通过',queue(page));assert.equal(await queue(page).getByTestId('effect-record-card').count(),2)
   await page.getByRole('button',{name:'结束采集',exact:true}).click();let dialog=page.getByRole('dialog',{name:'结束本次采集',exact:true});await dialog.getByText('当前尝试 3',{exact:true}).waitFor();await dialog.getByText('失败、拒答或未执行 1 条',{exact:true}).waitFor();await screenshot(page,`native-close-${label}.png`)
   await dialog.getByRole('button',{name:'继续采集',exact:true}).click();await dialog.waitFor({state:'hidden'});assert.equal((await read('manager_a',a,`/studies/${source.id}`)).status,'frozen')
   await page.getByRole('button',{name:'结束采集',exact:true}).click();source=await submit(page,`/studies/${source.id}/close`,()=>page.getByRole('dialog',{name:'结束本次采集',exact:true}).getByRole('button',{name:'确认结束',exact:true}).click());assert.equal(source.status,'closed');assert.equal((await read('manager_a',a,`/studies/${source.id}/measurements`)).length,3)
   await page.getByRole('button',{name:'复用到其他项目',exact:true}).click();dialog=page.getByRole('dialog',{name:'复用配置到其他项目',exact:true});await select(page,'目标项目',b.name,dialog);await dialog.getByText('九项计划选项 · 尚未在目标项目实施',{exact:true}).waitFor();await dialog.getByLabel('目标研究名称',{exact:false}).fill(targetTitle);await select(page,'目标资料来源性质','合成',dialog)
   let target=await submit(page,`/studies/${source.id}/reuse`,()=>dialog.getByRole('button',{name:'创建目标项目草稿',exact:true}).click());assert.equal(target.project_id,b.id);assert.equal(target.status,'draft');assert.deepEqual(target.participant_ids,[]);assert.equal(target.work_task_id,null);assert.equal(target.git_version,null);assert.equal(target.configuration_applied,false);assert.equal(target.measurements_copied,0);assert.equal(target.attachments_copied,0)
   assert.equal((await read('manager_a',b,`/studies/${target.id}/measurements`)).length,0)
   await page.getByRole('button',{name:'前往目标项目完善协议',exact:true}).click();await page.getByText(targetTitle,{exact:true}).waitFor();await ready(page);target=await protocol(page,targetTitle,b,1,target);target=await freeze(page,target)
   const targetTech=await session('tech_a',mobile,b,target.id),targetRows=[]
   for(const code of codes)targetRows.push(await attempt(targetTech,target,`configuration:${code}`,{step:code,...(code==='units'?{system:true,status:'failed'}:code==='ai'?{system:true,status:'refused',unknown:true}:code==='p6_source'?{status:'not_run',unknown:true}:{}),zeroCost:code==='backup'}))
   assert.equal((await read('tech_a',b,`/studies/${target.id}/measurements`)).length,9)
   await select(targetTech,'配对组','configuration:dictionary',queue(targetTech));const oldRow=targetRows[0];const targetReviewer=await session('manager_b',mobile,b,target.id);await review(targetReviewer,target,oldRow)
   await targetTech.getByRole('button',{name:'刷新',exact:true}).click();await ready(targetTech);await queue(targetTech).getByRole('button',{name:'追加修订',exact:true}).click();dialog=targetTech.getByRole('dialog',{name:'追加修订 · 原版本 1',exact:true});await dialog.getByLabel('主动工作（分钟）',{exact:true}).fill('2');await dialog.getByLabel('主动工作实测依据',{exact:true}).fill('R28 synthetic corrected timing')
   const revisionResponse=await submit(targetTech,`/studies/${target.id}/measurements/${oldRow.id}/revisions`,()=>dialog.getByRole('button',{name:'追加修订记录',exact:true}).click());assert.equal(revisionResponse.revision,2)
   let records=await read('tech_a',b,`/studies/${target.id}/measurements`);const revised=records.find(r=>r.id===revisionResponse.id);assert.equal(revised.quality_review,null);assert.equal(records.length,10);assert.equal(records.filter(r=>r.current_revision).length,9);assert.equal(records.find(r=>r.id===oldRow.id).quality_review.quality_result,'accepted');assert.equal(records.find(r=>r.id===oldRow.id).current_revision,false)
   await targetReviewer.getByRole('button',{name:'刷新',exact:true}).click();await ready(targetReviewer);await review(targetReviewer,target,revised)
   const documenter=await session('documenter',mobile,b,target.id);assert.equal(await documenter.getByRole('button',{name:'记录实际尝试',exact:true}).count(),0);assert.equal(await queue(documenter).getByRole('button',{name:'独立质量复核',exact:true}).count(),0);assert.equal(await documenter.getByRole('button',{name:'结束采集',exact:true}).count(),0)
   await select(documenter,'记录筛选','已独立通过',queue(documenter));assert.equal(await queue(documenter).getByTestId('effect-record-card').count(),1)
   const json=JSON.parse(await exported(documenter,'json'));assert.ok(JSON.stringify(json).includes(oldRow.id)&&JSON.stringify(json).includes(revised.id));const csv=await exported(documenter,'csv');assert.ok(csv.includes(oldRow.id)&&csv.includes(revised.id));assert.ok(csv.includes('refused')&&csv.includes('not_run')&&csv.includes('failed'));assert.equal((await read('documenter',b,`/studies/${target.id}/summary`)).strict_savings_percent,null)
   const before=await read('documenter',b,`/studies/${target.id}`);await read('documenter',b,`/studies/${target.id}/close`,'POST',{expected_version:before.version},403);assert.equal((await read('documenter',b,`/studies/${target.id}`)).version,before.version)
   await session('outsider',mobile,b,target.id);await read('outsider',a,`/studies/${source.id}/summary`,'GET',undefined,403)
   const targetListBefore=await read('manager_a',b,'/studies');await read('manager_a',b,`/studies/${source.id}/reuse?source_project_id=${a.id}`,'POST',{expected_source_version:source.version-1,expected_source_protocol_sha256:source.protocol_sha256,expected_template_sha256:'0'.repeat(64),title:'stale must not create',source_kind:'synthetic'},409).catch(error=>{throw error});assert.equal((await read('manager_a',b,'/studies')).length,targetListBefore.length)
   await screenshot(documenter,`native-complete-export-${label}.png`);item.readback={source_status:source.status,source_records:3,target_current:9,target_all_revisions:10,copy_records:0,real_cost_certified:false,strict_savings_percent:null};item.passed=true
  }catch(error){item.error=error.stack;await page?.screenshot({path:resolve(output,`failure-${label}.png`),fullPage:true}).catch(()=>{})}
  finally{for(const context of contexts.splice(0))await context.close()}
  result.cases.push(item);console.log(`${item.passed?'PASS':'FAIL'} ${item.name}${item.error?': '+item.error.split('\n')[0]:''}`);await writeFile(resolve(output,'result.json'),JSON.stringify(result,null,2)+'\n')
 }
 result.status=result.cases.every(c=>c.passed)&&['api_errors','browser_errors','external_requests','unexpected_mutations'].every(k=>result[k].length===0)?'passed':'failed'
}finally{await browser.close();await writeFile(resolve(output,'result.json'),JSON.stringify(result,null,2)+'\n');console.log(JSON.stringify({status:result.status,cases:result.cases.length,output,requests:result.requests.length}));if(result.status!=='passed')process.exitCode=1}
