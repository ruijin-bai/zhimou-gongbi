/** Read-only native join after the decision/effects and joint/report phases. */
import assert from 'node:assert/strict'
import { readFile,writeFile,realpath,mkdir,readdir } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'
const repo=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../../../..')
const root=await realpath(process.env.ZHIMOU_TEST_RUNTIME_ROOT)
assert.equal(path.dirname(root),await realpath(path.join(repo,'.runtime')));assert.match(path.basename(root),/^mainline-pg-\d{8}T\d{6}Z-[a-f0-9]{12}$/)
const base=process.env.ZHIMOU_DECISION_UI_BASE;const origin=new URL(base);assert.equal(origin.hostname,'127.0.0.1');assert.ok(![3000,3100,8000,8001,8101].includes(Number(origin.port)))
const read=async p=>JSON.parse(await readFile(p,'utf8'))
const names=await readdir(root)
const decisionDirs=names.filter(n=>n.startsWith('shared-context-decision-'));const jointDirs=names.filter(n=>n.startsWith('joint-report-ux-real-ui-'))
assert.equal(decisionDirs.length,1);assert.equal(jointDirs.length,1)
const d=await read(path.join(root,decisionDirs[0],'result.json')),j=await read(path.join(root,jointDirs[0],'result.json')),fixture=await read(path.join(root,'r07-fixture.json'))
assert.equal(d.status,'passed');assert.equal(j.status,'passed');assert.equal(d.ids.project,j.ids.project);assert.equal(d.ids.work_task,j.ids.work_task)
const output=path.join(root,'shared-context-final-readback');await mkdir(output)
const result={status:'running',project_id:d.ids.project,work_task_id:d.ids.work_task,decision_id:d.ids.decision,study_id:d.ids.study,report_id:j.ids.report,daily_log_id:j.ids.daily_log,http:[],api_errors:[],browser_errors:[],external_requests:[],unexpected_mutations:[],screens:[],business_writes:0,real_model_verified:false}
const browser=await chromium.launch();let context
try{
 context=await browser.newContext({viewport:{width:1440,height:960},serviceWorkers:'block'})
 await context.addInitScript(({id,origin})=>{if(location.origin===origin)localStorage.setItem('currentProjectId',id)},{id:d.ids.project,origin:origin.origin})
 await context.route('**/*',async route=>{if(new URL(route.request().url()).origin!==origin.origin){result.external_requests.push(new URL(route.request().url()).origin);return route.abort()}return route.continue()})
 const page=await context.newPage();page.on('pageerror',e=>result.browser_errors.push(e.message));page.on('response',r=>{const u=new URL(r.url());if(!u.pathname.startsWith('/api/'))return;const item={method:r.request().method(),path:u.pathname,status:r.status()};result.http.push(item);if(r.status()>=400)result.api_errors.push(item);if(!['GET','HEAD','OPTIONS'].includes(item.method)&&item.path!=='/api/v1/auth/login')result.unexpected_mutations.push(item)})
 await page.goto(`${base}/project-control/ledger?view=effects&study_id=${d.ids.study}`)
 await page.getByRole('textbox',{name:'用户名',exact:true}).fill(fixture.accounts.manager.username);await page.getByLabel('密码',{exact:true}).fill(fixture.accounts.manager.password);await page.getByRole('button',{name:'登录',exact:true}).click()
 await page.getByRole('heading',{name:'使用效果与复用',exact:true}).waitFor();await page.waitForFunction(()=>[...document.querySelectorAll('button')].some(b=>b.textContent==='刷新'&&!b.disabled))
 const get=async endpoint=>{const r=await page.evaluate(async p=>{const r=await fetch('/api/v1'+p,{headers:{Authorization:'Bearer '+localStorage.getItem('token')}});return{status:r.status,body:await r.json()}},endpoint);assert.equal(r.status,200);assert.equal(r.body.code,200);return r.body.data}
 const decision=await get(`/measure-decisions/${d.ids.decision}?project_id=${d.ids.project}`)
 assert.equal(decision.work_task_id,j.ids.work_task);assert.equal(decision.context_sha256,d.final_decision.context_sha256);assert.deepEqual(decision.comparison_snapshot,d.final_decision.comparison_snapshot);assert.deepEqual(decision.reviews[0].snapshot,d.review_snapshot);assert.equal(decision.issue.status,'closed')
 const entries=await get(`/ledger/tasks/${d.ids.work_task}/entries?project_id=${d.ids.project}&limit=100`);assert.deepEqual(entries,d.approved_entries_before)
 const summary=await get(`/effects/studies/${d.ids.study}/summary?project_id=${d.ids.project}`)
 assert.equal(summary.study.work_task_id,j.ids.work_task);assert.equal(summary.queue_count,1);assert.equal(summary.strict_savings_percent,null);assert.equal(summary.evidence_status,'declared_unverified')
 const report=await get(`/reports/weekly/${j.ids.report}`);assert.equal(report.project_id,d.ids.project);assert.equal(report.status,'draft');assert.equal(report.ledger_snapshot.content_sha256,j.saved_report.ledger_sha256)
 assert.equal(report.ledger_snapshot.scope.as_of,'2026-10-01');assert.equal(report.ledger_snapshot.scope.fact_cutoff,'2026-10-01T23:59:59')
 const sources=await get(`/reports/weekly/${j.ids.report}/sources`)
 const approved=sources.items.filter(s=>s.source_kind==='actual_entry').map(s=>s.source_id).sort();assert.deepEqual(approved,[...fixture.ledger_ids].sort())
 const log=await get(`/daily-logs/${j.ids.daily_log}`);assert.equal(log.project_id,d.ids.project);assert.equal(log.work_task_id,d.ids.work_task);assert.equal(log.quantity_done,null);assert.equal(log.status,'draft')
 result.verified={same_project_and_task:true,approved_entries_equal:true,original_decision_and_review_equal:true,one_sided_effect_still_unknown:true,report_uses_three_earlier_approved_sources:true,report_excludes_later_observation:true,draft_log_not_published:true,model_suggestion_did_not_write_ledger:true}
 for(const width of [1440,390]){await page.setViewportSize({width,height:960});await page.evaluate(()=>window.scrollTo(0,0));await page.screenshot({path:path.join(output,`shared-study-top-${width}.png`),fullPage:false});assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));result.screens.push(`shared-study-top-${width}.png`)}
 for(const field of ['api_errors','browser_errors','external_requests','unexpected_mutations'])assert.deepEqual(result[field],[])
 result.status='passed'
}catch(e){result.status='failed';result.error=String(e.message).replace(/eyJ[A-Za-z0-9_.-]+/g,'[token-redacted]').replaceAll(fixture.accounts.manager.password,'[synthetic-password-redacted]');process.exitCode=1}
finally{await writeFile(path.join(output,'result.json'),JSON.stringify(result,null,2)+'\n');await context?.close();await browser.close();console.log(JSON.stringify({status:result.status,http:result.http.length,verified:result.verified,error:result.error}))}
