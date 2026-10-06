/** Built App, isolated preview and synthetic API/file responses only. */
import assert from 'node:assert/strict'
import { mkdir, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { preview } from 'vite'
import { chromium } from 'playwright'
const baseline = process.env.IMAGE_AVAILABILITY_BASELINE === 'true'
const root = resolve(process.env.IMAGE_AVAILABILITY_DIST || 'dist')
const output = resolve('output/playwright', `image-availability-${baseline ? 'baseline-' : ''}${new Date().toISOString().replace(/[:.]/g, '-')}`)
await mkdir(output, { recursive: true })
const server = await preview({ configFile: false, root, envDir: output, build: { outDir: root }, preview: { host: '127.0.0.1', port: 0, strictPort: true }, logLevel: 'error' })
const base = `http://127.0.0.1:${server.httpServer.address().port}`
const browser = await chromium.launch()
const a = '11111111-1111-4111-8111-111111111111', b = '22222222-2222-4222-8222-222222222222'
const project = { id: 'synthetic-availability-project', name: '合成文件可用性项目', code: 'SYN-I24', is_active: true, status: 'active' }
const actor = { id: 'synthetic-availability-user', username: 'synthetic-only', full_name: '合成资料员', role: 'documenter', project_ids: [project.id] }
const images = [a,b].map((id,i) => ({ id, project_id: project.id, original_filename: `合成验收图${i+1}.png`, file_type: 'image/png', created_at: '2026-10-03T08:00:00Z', uploaded_by: actor.id, uploader_name: actor.full_name, capture_time: null, recognition_status: 'pending', source_kind: 'synthetic', counts_as_real: false, source_kind_label: '合成验收资料', recognition_result: null }))
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jz0kAAAAASUVORK5CYII=', 'base64')
const results=[]
async function run(name, options, action) {
  const context=await browser.newContext({ viewport: options.phone ? {width:390,height:844} : {width:1440,height:900}, serviceWorkers:'block' })
  const state={ writes:[], unexpected:[], external:[], pageErrors:[], files:[], thumb:options.thumb||200, file:options.file||200 }
  await context.addInitScript(({actor,pid}) => { localStorage.setItem('token','synthetic-only-image-token');localStorage.setItem('user',JSON.stringify(actor));localStorage.setItem('currentProjectId',pid);window.__syntheticBlobUrls={created:[],revoked:[]};const create=URL.createObjectURL.bind(URL),revoke=URL.revokeObjectURL.bind(URL);URL.createObjectURL=(blob)=>{const url=create(blob);window.__syntheticBlobUrls.created.push(url);return url};URL.revokeObjectURL=(url)=>{window.__syntheticBlobUrls.revoked.push(url);revoke(url)} },{actor,pid:project.id})
  let release;const held=new Promise(r=>{release=r})
  await context.route('**/*',async route=>{
    const request=route.request(),url=new URL(request.url()),p=url.pathname.replace('/api/v1','')
    if(url.origin!==base){state.external.push(url.origin);return route.abort()}
    if(!url.pathname.startsWith('/api/'))return route.continue()
    if(request.method()!=='GET'){state.writes.push({p,method:request.method()});return route.abort()}
    const json=data=>route.fulfill({contentType:'application/json',body:JSON.stringify({code:200,data,message:'synthetic-only'})})
    if(p==='/projects')return json([project])
    if(p==='/warnings/inbox/messages')return json({items:[],total:0,unread:0,page:1,page_size:20})
    if(p==='/workpoints'||p==='/workpoints/tree'||p==='/images/uploaders')return json([])
    if(p==='/images')return json({items:images,total:2,page:1,page_size:20})
    if(p.endsWith('/related-logs'))return json([{id:'synthetic-log',date:'2026-10-03',status:'submitted'}])
    if(p.includes('/ai-observations'))return json([])
    if(p===`/images/${a}`||p===`/images/${b}`)return json(images.find(x=>p.endsWith(x.id)))
    const match=p.match(/^\/images\/([^/]+)\/(file|thumbnail)$/)
    if(match){
      assert.equal(request.headers().authorization,'Bearer synthetic-only-image-token');assert.equal(url.search,'')
      state.files.push({id:match[1],kind:match[2]})
      if(options.holdOriginal&&match[1]===a&&match[2]==='file')await held
      const status=match[2]==='thumbnail'&&match[1]===a?state.thumb:match[2]==='file'&&match[1]===a?state.file:200
      if(status==='network')return route.abort('failed')
      if(status==='decode')return route.fulfill({status:200,contentType:'image/png',body:Buffer.from('synthetic invalid image bytes')})
      return route.fulfill({status,contentType:'image/png',body:status===200?png:Buffer.from('synthetic unavailable')})
    }
    state.unexpected.push(p);return route.abort()
  })
  const page=await context.newPage();page.setDefaultTimeout(baseline?2000:10000);page.on('pageerror',e=>state.pageErrors.push(e.message))
  let error
  try{
    await page.goto(base+'/images?mode=real');await page.getByText(images[0].original_filename,{exact:true}).waitFor()
    await action({page,state,release,context})
    assert.deepEqual(state.writes,[]);assert.deepEqual(state.unexpected,[]);assert.deepEqual(state.external,[]);assert.deepEqual(state.pageErrors,[])
  }catch(e){error=e}
  finally{
    release();await page.screenshot({path:resolve(output,`${results.length+1}${error?'-failure':''}.png`)}).catch(()=>{})
    if(error)await writeFile(resolve(output,`${results.length+1}-failure.txt`),await page.locator('body').innerText().catch(()=>''))
    results.push({name,passed:!error,error:error?.message,files:state.files,writes:state.writes,unexpected:state.unexpected,external:state.external,pageErrors:state.pageErrors});await context.close()
  }
}
const card=s=>s.page.locator('.MuiCard-root').filter({hasText:images[0].original_filename})
const drawer=s=>s.page.locator('.MuiDrawer-paper').filter({hasText:'影像详情'})
try{
  for(const phone of [false,true]){
    await run(`thumbnail404 clears skeleton and retry works ${phone?'390':'1440'}`,{thumb:404,phone},async s=>{
      await card(s).getByText('缩略图不存在或当前存储中缺失',{exact:true}).waitFor()
      assert.equal(await card(s).locator('.MuiSkeleton-root').count(),0)
      await s.page.screenshot({path:resolve(output,`thumbnail-404-${phone?'390':'1440'}.png`)})
      s.state.thumb=200;await card(s).getByRole('button',{name:'重读缩略图',exact:true}).click()
      await card(s).getByRole('img',{name:images[0].original_filename}).waitFor({state:'visible'})
      assert.equal(await drawer(s).count(),0)
    })
    await run(`original404 visible with retained readonly reference and retry ${phone?'390':'1440'}`,{file:404,phone},async s=>{
      await s.page.getByText(images[0].original_filename,{exact:true}).click()
      await drawer(s).getByText(/原件不存在或当前存储中缺失/).waitFor()
      await drawer(s).getByText('日报 2026-10-03',{exact:true}).waitFor()
      assert.equal(await drawer(s).locator('img').count(),0)
      await s.page.screenshot({path:resolve(output,`original-404-${phone?'390':'1440'}.png`)})
      s.state.file=200;await drawer(s).getByRole('button',{name:'重读文件',exact:true}).click()
      await drawer(s).getByRole('img',{name:images[0].original_filename}).waitFor({state:'visible'})
    })
  }
  if(!baseline){
    for(const [status,expected] of [[403,'当前登录状态或权限无法读取缩略图'],[401,'当前登录状态或权限无法读取缩略图'],[503,'缩略图服务暂不可用，请稍后重读'],['network','缩略图读取失败，请检查网络后重读'],['decode','文件已读取，但当前浏览器无法预览此格式或内容']]){
      await run(`distinct thumbnail failure ${status}`,{thumb:status},async s=>{await card(s).getByText(expected,{exact:true}).waitFor();assert.equal(await card(s).locator('.MuiSkeleton-root').count(),0)})
    }
    await run('missing thumbnail does not imply missing original',{thumb:404},async s=>{await card(s).getByText(/缩略图不存在/).waitFor();await s.page.getByText(images[0].original_filename,{exact:true}).click();await drawer(s).getByRole('img',{name:images[0].original_filename}).waitFor({state:'visible'});assert.equal(await drawer(s).getByRole('alert').filter({hasText:'原件不存在'}).count(),0)})
    await run('failed file never displays successfully loaded thumbnail',{file:403},async s=>{await card(s).getByRole('img',{name:images[0].original_filename}).waitFor({state:'visible'});await s.page.getByText(images[0].original_filename,{exact:true}).click();await drawer(s).getByText(/当前登录状态或权限无法读取原件/).waitFor();assert.equal(await drawer(s).locator('img').count(),0)})
    await run('late original after switching image is revoked and cannot replace selected bytes',{holdOriginal:true},async s=>{
      const arrived=s.page.waitForRequest(request=>new URL(request.url()).pathname===`/api/v1/images/${a}/file`)
      await s.page.getByText(images[0].original_filename,{exact:true}).click()
      await arrived
      await s.page.waitForFunction(()=>document.querySelector('.MuiDrawer-paper'))
      await s.page.waitForFunction(()=>!!document.querySelector('h2'))
      await drawer(s).getByRole('button',{name:'关闭影像详情'}).click()
      await s.page.getByText(images[1].original_filename,{exact:true}).click()
      await drawer(s).getByRole('img',{name:images[1].original_filename}).waitFor({state:'visible'})
      const current=await drawer(s).locator('img').getAttribute('src');s.release()
      await s.page.waitForFunction(()=>window.__syntheticBlobUrls.revoked.length>0)
      assert.equal(await drawer(s).locator('img').getAttribute('src'),current)
      assert.equal(await drawer(s).getByRole('img',{name:images[0].original_filename}).count(),0)
    })
    await run('logout before file completion cannot expose old bytes on login page',{holdOriginal:true},async s=>{
      const arrived=s.page.waitForRequest(request=>new URL(request.url()).pathname===`/api/v1/images/${a}/file`)
      await s.page.getByText(images[0].original_filename,{exact:true}).click();await arrived
      await drawer(s).getByRole('button',{name:'关闭影像详情'}).click()
      await s.page.getByRole('button',{name:'打开用户菜单'}).click();await s.page.getByRole('menuitem',{name:'退出登录'}).click()
      await s.page.waitForURL('**/login');s.release()
      await s.page.waitForFunction(()=>window.__syntheticBlobUrls.revoked.length>0)
      assert.equal(await s.page.locator('img[src^="blob:"]').count(),0)
      assert.equal(await s.page.evaluate(()=>localStorage.getItem('token')),null)
    })
  }
}finally{
  const summary={mode:'actual-built-app/all-api-and-bytes-synthetic',baseline,root,output,cases:results.length,passed:results.filter(x=>x.passed).length,failed:results.filter(x=>!x.passed).length,results}
  await writeFile(resolve(output,'summary.json'),JSON.stringify(summary,null,2)+'\n');console.log(JSON.stringify({output,cases:summary.cases,passed:summary.passed,failed:summary.failed}))
  await browser.close();await new Promise(r=>server.httpServer.close(r));if(summary.failed&&!baseline)process.exitCode=1
}
