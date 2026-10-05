/** Repeat only the explicitly owned isolated UI fixture; preserve its actual budget. */
import assert from 'node:assert/strict'
import {readFile,mkdir,writeFile} from 'node:fs/promises'
import {spawnSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import {resolve,dirname} from 'node:path'
import {fileURLToPath} from 'node:url'
const root=resolve(dirname(fileURLToPath(import.meta.url)),'../..')
const front=resolve(root,'zhimou_gongbi/frontend')
const fixture=JSON.parse(await readFile(resolve(root,'.runtime/upgrade-ui.json'),'utf8'))
assert.equal(fixture.db_port,55439)
assert.equal(fixture.project_id,'d33dbc0f-0259-4e7a-ada5-b0a0160d6761')
assert.equal(fixture.text_conformance_fixture,true)
assert.match(fixture.database,/^upgrade_ui_[a-f0-9]{32}$/)
const base='http://127.0.0.1:3160/api/v1'
async function call(path,token,method='GET',body){
  const response=await fetch(base+path,{method,headers:{'Content-Type':'application/json',...(token?{Authorization:'Bearer '+token}:{})},...(body?{body:JSON.stringify(body)}:{})})
  const value=await response.json();assert.equal(response.status,200,path+': '+JSON.stringify(value));return value.data
}
const login=await call('/auth/login',null,'POST',{username:'upgrade-manager',password:'isolated-test-only'})
const token=login.access_token,path='/ai-runs/budget/'+fixture.project_id,original=await call(path,token)
const directory=resolve(root,'output/playwright/upgrade-final-ai-regression',new Date().toISOString().replace(/[:.]/g,'-'))
await mkdir(directory,{recursive:true})
const results=[];let restored=false
try{
  await call(path,token,'PUT',{expected_version:original.version,enabled:true,daily_calls:100,daily_reserved_tokens:1000000})
  for(const file of ['tools/e2e/upgrade-capture-ai-conformance.mjs','tools/e2e/upgrade-report-ai-real.mjs']){
    const sha=createHash('sha256').update(await readFile(resolve(front,file))).digest('hex')
    const child=spawnSync(process.execPath,[file],{cwd:front,encoding:'utf8'})
    await writeFile(resolve(directory,file.includes('capture')?'capture.log':'report.log'),child.stdout+'\n'+child.stderr)
    results.push({file,sha256:sha,exit:child.status});console.log(child.stdout)
    if(child.status!==0)console.log(child.stderr)
  }
}finally{
  const current=await call(path,token)
  const after=await call(path,token,'PUT',{expected_version:current.version,enabled:original.enabled,daily_calls:original.daily_calls,daily_reserved_tokens:original.daily_reserved_tokens})
  for(const field of ['enabled','daily_calls','daily_reserved_tokens'])assert.equal(after[field],original[field])
  restored=true
  await writeFile(resolve(directory,'results.json'),JSON.stringify({database:fixture.database,
    originalBudget:{enabled:original.enabled,daily_calls:original.daily_calls,daily_reserved_tokens:original.daily_reserved_tokens},
    temporaryOwnedTestBudgetRestored:restored,results,realModelEvaluated:false,businessDatabaseModified:false},null,2))
  console.log(JSON.stringify({directory,results,restored}))
}
assert.ok(results.every(result=>result.exit===0))
