import assert from 'node:assert/strict'
import {createServer} from 'node:http'
import {readFile} from 'node:fs/promises'
import {chromium} from 'playwright'
const worker=await readFile(new URL('../public/mobile/sw.js',import.meta.url),'utf8')
let version='A'
const server=createServer((req,res)=>{
 res.setHeader('Cache-Control','no-store')
 if(req.url==='/mobile/sw.js'){res.setHeader('Content-Type','application/javascript');res.end(worker.replace('zhimou-mobile-v4',`zhimou-mobile-upgrade-${version}`));return}
 if(req.url?.startsWith('/assets/banner')){res.end(version);return}
 if(req.url?.startsWith('/assets/entry')){res.setHeader('Content-Type','application/javascript');res.end(`window.loadedVersion=${JSON.stringify(version)}`);return}
 if(req.url==='/mobile/'||req.url==='/mobile/index.html'){
  res.setHeader('Content-Type','text/html');res.end(`<html><body><h1>${version}</h1><script src="/assets/entry-${version}abcdefgh.js"></script><script>navigator.serviceWorker.register('/mobile/sw.js',{scope:'/mobile/',updateViaCache:'none'})</script></body></html>`);return
 }
 res.end('{}')
})
await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve))
const base=`http://127.0.0.1:${server.address().port}`,browser=await chromium.launch()
try{
 const context=await browser.newContext(),p=await context.newPage()
 await p.goto(base+'/mobile/');await p.evaluate(()=>navigator.serviceWorker.ready);await p.reload()
 await p.evaluate(async()=>{await new Promise(resolve=>{const r=indexedDB.open('zhimou-mobile-capture',1);r.onupgradeneeded=()=>r.result.createObjectStore('draft');r.onsuccess=()=>{const db=r.result,t=db.transaction('draft','readwrite');t.objectStore('draft').put('keep original photos and notes','saved');t.oncomplete=()=>{db.close();resolve()}}})})
 assert.equal(await p.evaluate(()=>fetch('/assets/banner.webp').then(r=>r.text())),'A')
 version='B'
 await p.evaluate(async()=>{const r=await navigator.serviceWorker.getRegistration();await r.update()})
 await p.waitForFunction(async()=>!!(await navigator.serviceWorker.getRegistration())?.waiting)
 assert.equal(await p.locator('h1').innerText(),'A','update must not reload current editing page')
 await p.evaluate(async()=>{(await navigator.serviceWorker.getRegistration()).waiting.postMessage({type:'ACTIVATE_UPDATE'})})
 await p.waitForFunction(async()=>!(await navigator.serviceWorker.getRegistration())?.waiting)
 await p.reload();assert.equal(await p.locator('h1').innerText(),'B')
 assert.equal(await p.evaluate(()=>fetch('/assets/banner.webp').then(r=>r.text())),'B')
 await context.setOffline(true);await p.reload()
 assert.equal(await p.locator('h1').innerText(),'B')
 assert.equal(await p.evaluate(()=>window.loadedVersion),'B')
 assert.equal(await p.evaluate(()=>fetch('/assets/banner.webp').then(r=>r.text())),'B')
 assert.equal(await p.evaluate(()=>new Promise(resolve=>{const r=indexedDB.open('zhimou-mobile-capture');r.onsuccess=()=>{const db=r.result,q=db.transaction('draft').objectStore('draft').get('saved');q.onsuccess=()=>{resolve(q.result);db.close()}}})),'keep original photos and notes')
 await context.setOffline(false)
 // Same worker version: online navigation must refresh the offline shell too.
 version='C';await p.goto(base+'/mobile/');assert.equal(await p.locator('h1').innerText(),'C')
 await p.evaluate(()=>fetch('/assets/banner.webp'))
 await context.setOffline(true);await p.reload();assert.equal(await p.locator('h1').innerText(),'C')
 console.log('PASS: A/B worker update waits, no forced reload, B offline shell/chunks/images, IndexedDB retained, online shell refresh')
}finally{await browser.close();await new Promise(resolve=>server.close(resolve))}
