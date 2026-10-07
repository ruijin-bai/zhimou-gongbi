import assert from 'node:assert/strict'
import test from 'node:test'
import {readFileSync} from 'node:fs'
import {runInNewContext} from 'node:vm'
function worker() {
 const handlers: Record<string,(event:any)=>void> = {}, removed: string[] = []
 const caches={keys:async()=>['zhimou-mobile-v1','zhimou-mobile-v2','desktop-app-v1','other-app'],delete:async(key:string)=>{removed.push(key);return true}}
 runInNewContext(readFileSync(new URL('../public/mobile/sw.js',import.meta.url),'utf8'),{self:{location:{origin:'https://local.test'},addEventListener:(name:string,fn:(event:any)=>void)=>{handlers[name]=fn},skipWaiting:()=>{},clients:{claim:()=>{}}},caches,URL})
 return {handlers,removed}
}
test('mobile worker activation preserves desktop and other application caches',async()=>{const {handlers,removed}=worker();let completion=Promise.resolve();handlers.activate({waitUntil:(promise:Promise<void>)=>{completion=promise}});await completion;assert.deepEqual(removed,['zhimou-mobile-v1','zhimou-mobile-v2'])})
test('mobile worker never intercepts authenticated APIs, uploaded evidence, desktop pages or mutation requests',()=>{const {handlers}=worker();let intercepted=false;for(const request of [{method:'GET',url:'https://local.test/api/v1/issues'},{method:'GET',url:'https://local.test/uploads/evidence.jpg'},{method:'GET',url:'https://local.test/'},{method:'POST',url:'https://local.test/mobile/'},{method:'GET',url:'https://outside.test/photo'}])handlers.fetch({request,respondWith:()=>{intercepted=true}});assert.equal(intercepted,false)})

test('offline mobile navigation uses shell; cache writes extend worker lifetime',async()=>{
 const handlers: Record<string,(event:any)=>void> = {};const shell={shell:true};const writes:string[]=[];let offline=true
 const response={ok:true,clone:()=>({copy:true})}
 runInNewContext(readFileSync(new URL('../public/mobile/sw.js',import.meta.url),'utf8'),{self:{location:{origin:'https://local.test'},addEventListener:(name:string,fn:any)=>{handlers[name]=fn}},URL,fetch:async()=>{if(offline)throw new Error('offline');return response},caches:{match:async(path:any)=>path==='/mobile/index.html'?shell:undefined,open:async()=>({put:async(request:any)=>{writes.push(request.url)}})}})
 let result:Promise<any>=Promise.resolve();const pending:Promise<any>[]=[]
 handlers.fetch({request:{method:'GET',url:'https://local.test/mobile/',mode:'navigate'},respondWith:(value:Promise<any>)=>{result=value}})
 assert.equal(await result,shell)
 offline=false
 handlers.fetch({request:{method:'GET',url:'https://local.test/assets/mobile.js'},respondWith:(value:Promise<any>)=>{result=value},waitUntil:(value:Promise<any>)=>pending.push(value)})
 assert.equal(await result,response);await Promise.all(pending);assert.deepEqual(writes,['https://local.test/assets/mobile.js']);assert.equal(pending.length,1)
})
