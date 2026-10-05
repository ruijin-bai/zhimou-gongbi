/** Human text clue refusal on actual owned PG/API/UI, no AI invocation or original business data. */
import assert from 'node:assert/strict'
import {chromium} from 'playwright'
import {readFile,mkdir,writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
const base='http://127.0.0.1:3160',api=base+'/api/v1',fixture=JSON.parse(await readFile(resolve('../../.runtime/upgrade-ui.json'),'utf8'))
assert.equal(fixture.db_port,55439);assert.match(fixture.database,/^upgrade_ui_[a-f0-9]{32}$/)
const output=resolve('../../output/playwright/upgrade-clue-rejection-real',new Date().toISOString().replace(/[:.]/g,'-'));await mkdir(output,{recursive:true})
async function call(path,token,method='GET',body,status=200){const r=await fetch(api+path,{method,headers:{'Content-Type':'application/json',...(token?{Authorization:`Bearer ${token}`}:{})},...(body?{body:JSON.stringify(body)}:{})});const v=await r.json();assert.equal(r.status,status,JSON.stringify(v));return v.data}
const logins={};for(const role of ['manager','technician','viewer'])logins[role]=await call('/auth/login',null,'POST',{username:`upgrade-${role}`,password:'isolated-test-only'})
const manager=logins.manager.access_token,author=logins.technician.access_token
const browser=await chromium.launch(),results=[],errors=[]
try{for(const width of [1440,390]){
 const raw='隔离人工原话接缝 '+crypto.randomUUID(),reason='现场复核为设计接缝，本条不登记问题'
 const record=await call('/capture-records',author,'POST',{project_id:fixture.project_id,client_record_id:crypto.randomUUID(),occurrence_date:'2026-10-05',input_channel:'text',raw_text:raw,items:[{kind:'quality_clue',description:raw}]})
 const accepted=await call(`/capture-records/${record.id}/submit`,author,'POST',{expected_version:record.version,request_id:crypto.randomUUID(),selected_item_ids:record.items.map(i=>i.id)}),item=accepted.items[0]
 const revisions=await call(`/capture-records/${record.id}/revisions`,manager),issues=await call('/issues?project_id='+fixture.project_id,manager),reports=await call('/reports/weekly?project_id='+fixture.project_id,manager)
 await call(`/capture-items/${item.id}/reject-clue`,logins.viewer.access_token,'POST',{expected_record_version:accepted.version,request_id:crypto.randomUUID(),reason},403)
 const context=await browser.newContext({viewport:{width,height:1000},serviceWorkers:'block'});await context.addInitScript(({login,projectId,base})=>{if(location.origin!==base||sessionStorage.getItem('init'))return;localStorage.setItem('token',login.access_token);localStorage.setItem('user',JSON.stringify(login.user));localStorage.setItem('currentProjectId',projectId);sessionStorage.setItem('init','1')},{login:logins.manager,projectId:fixture.project_id,base});await context.route('**/*',r=>new URL(r.request().url()).origin===base?r.continue():r.abort());const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message))
 try{
  await page.goto(`${base}/dashboard?queue=clues&record_id=${record.id}`);await page.getByTestId(`clue-${item.id}`).getByRole('button',{name:'不登记并留底',exact:true}).click();assert.equal(await page.getByRole('button',{name:'保存不登记说明',exact:true}).isEnabled(),false)
  await page.getByLabel('不登记原因',{exact:true}).fill(reason)
  let originalBody,dropped=false;const cdp=await context.newCDPSession(page)
  if(width===1440){await cdp.send('Fetch.enable',{patterns:[{urlPattern:'*/capture-items/*/reject-clue',requestStage:'Response'}]});cdp.on('Fetch.requestPaused',async event=>{if(!dropped&&event.responseStatusCode===200){dropped=true;originalBody=JSON.parse(event.request.postData);await cdp.send('Fetch.failRequest',{requestId:event.requestId,errorReason:'ConnectionClosed'})}else await cdp.send('Fetch.continueRequest',{requestId:event.requestId})})}
  await page.getByRole('button',{name:'保存不登记说明',exact:true}).click()
  if(width===1440){await page.getByText('网络不可用，现场输入已保留',{exact:true}).waitFor();assert.ok(dropped);await cdp.send('Fetch.disable');await page.reload();const [response]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/reject-clue')),page.getByRole('button',{name:'回读原办理请求',exact:true}).click()]);assert.equal(response.status(),200);assert.deepEqual(response.request().postDataJSON(),originalBody)}
  await page.getByText('已保留不登记说明、办理人与时间，原话和既有受理版本仍可回看。',{exact:true}).waitFor()
  const current=await call('/capture-records/'+record.id,author);assert.equal(current.raw_text,raw);assert.equal(current.version,accepted.version+1);assert.equal(current.items[0].state,'rejected_clue');assert.equal(current.items[0].issue_id,null);assert.equal(current.items[0].clue_disposition.reason,reason);assert.deepEqual(current.items[0].confirmation_snapshot,item.confirmation_snapshot)
  const history=await call(`/capture-records/${record.id}/revisions`,manager);assert.deepEqual(history.slice(0,revisions.length),revisions);assert.equal(history.at(-1).action,'reject_clue');assert.equal(history.length,revisions.length+1)
  assert.deepEqual(await call('/issues?project_id='+fixture.project_id,manager),issues);assert.deepEqual(await call('/reports/weekly?project_id='+fixture.project_id,manager),reports)
  assert.equal(await page.evaluate(()=>Object.keys(localStorage).filter(k=>k.startsWith('zhimou:clue-action:')).length),0)
  await page.evaluate(login=>{localStorage.setItem('token',login.access_token);localStorage.setItem('user',JSON.stringify(login.user))},logins.technician)
  await page.goto(`${base}/dashboard?queue=my-records&record_id=${record.id}`);await page.getByTestId('capture-queue').getByText(raw,{exact:false}).first().waitFor();const recordRow=page.getByTestId('capture-queue').locator('div').filter({has:page.getByText(raw,{exact:false})}).filter({has:page.getByRole('button',{name:'查看记录包',exact:true})}).last();await recordRow.getByRole('button',{name:'查看记录包',exact:true}).click();await page.getByTestId('capture-source').getByText('不登记说明：'+reason,{exact:false}).waitFor()
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false);await page.getByTestId('capture-source').screenshot({path:resolve(output,'rejection-source-'+width+'.png')});await page.screenshot({path:resolve(output,'rejection-audit-'+width+'.png'),fullPage:true});results.push({width,passed:true,record_id:record.id,item_id:item.id,rejected_version:current.version,prior_revision_count:revisions.length});console.log('PASS human-refusal-receipt-'+width)
 }catch(e){await page.screenshot({path:resolve(output,'failed-'+width+'.png'),fullPage:true});results.push({width,passed:false,error:e.message,visible:await page.locator('body').innerText()});console.log('FAIL '+width+': '+e.message)}finally{await context.close()}
}
 const source=await call('/capture-records',author,'POST',{project_id:fixture.project_id,client_record_id:crypto.randomUUID(),occurrence_date:'2026-10-05',input_channel:'text',items:[{kind:'safety_clue',description:'隔离并发第一条 '+crypto.randomUUID()},{kind:'quality_clue',description:'隔离并发另一条'}]})
 const accepted=await call('/capture-records/'+source.id+'/submit',author,'POST',{expected_version:source.version,request_id:crypto.randomUUID(),selected_item_ids:source.items.map(i=>i.id)})
 const pending={ownerId:logins.manager.user.id,projectId:fixture.project_id,recordId:source.id,itemId:accepted.items[0].id,mode:'reject',body:{expected_record_version:accepted.version,request_id:crypto.randomUUID(),reason:'原请求办理原因'}}
 await call('/capture-items/'+accepted.items[1].id+'/reject-clue',manager,'POST',{expected_record_version:accepted.version,request_id:crypto.randomUUID(),reason:'另一条由岗位先办理'})
 const context=await browser.newContext({viewport:{width:390,height:1000},serviceWorkers:'block'});await context.addInitScript(({login,projectId,base,pending})=>{if(location.origin!==base||sessionStorage.getItem('init'))return;localStorage.setItem('token',login.access_token);localStorage.setItem('user',JSON.stringify(login.user));localStorage.setItem('currentProjectId',projectId);localStorage.setItem(`zhimou:clue-action:v1:${pending.ownerId}:${projectId}`,JSON.stringify(pending));sessionStorage.setItem('init','1')},{login:logins.manager,projectId:fixture.project_id,base,pending});await context.route('**/*',r=>new URL(r.request().url()).origin===base?r.continue():r.abort());const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message))
 try{
  await page.goto(base+'/dashboard?queue=clues&record_id='+source.id);await page.getByRole('button',{name:'回读原办理请求',exact:true}).click();await page.getByText(/采集版本已变化/).waitFor()
  await page.getByRole('button',{name:'核对原记录',exact:true}).click();await page.getByText('原记录版本已更新，请按当前线索重新办理。',{exact:true}).waitFor()
  assert.equal(await page.evaluate(()=>Object.keys(localStorage).filter(k=>k.startsWith('zhimou:clue-action:')).length),0)
  const current=await call('/capture-records/'+source.id,author);assert.equal(current.items[0].state,'pending_clue');assert.equal(current.items[1].state,'rejected_clue');assert.equal(current.version,accepted.version+1)
  await page.waitForFunction(id=>{const row=document.querySelector(`[data-testid="clue-${id}"]`);return row&&Array.from(row.querySelectorAll('button')).some(b=>b.textContent==='不登记并留底'&&!b.disabled)},current.items[0].id)
  assert.equal(await page.getByTestId('clue-'+current.items[0].id).getByRole('button',{name:'不登记并留底',exact:true}).isEnabled(),true)
  await page.screenshot({path:resolve(output,'reconcile-current-version.png'),fullPage:true});results.push({name:'concurrent-human-version-readonly-reconciliation',passed:true});console.log('PASS concurrent-human-version-readonly-reconciliation')
 }catch(e){await page.screenshot({path:resolve(output,'reconcile-failed.png'),fullPage:true});results.push({name:'concurrent-human-version-readonly-reconciliation',passed:false,error:e.message});console.log('FAIL reconciliation: '+e.message)}finally{await context.close()}
}finally{await browser.close();await writeFile(resolve(output,'results.json'),JSON.stringify({database:fixture.database,port:55439,results,pageErrors:errors,noModelCalls:true,businessDatabaseModified:false},null,2));console.log(JSON.stringify({output,results,pageErrors:errors}))}
assert.ok(results.every(r=>r.passed));assert.deepEqual(errors,[])
