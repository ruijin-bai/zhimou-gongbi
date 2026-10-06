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
test('mobile worker activation preserves desktop and other application caches',async()=>{const {handlers,removed}=worker();let completion=Promise.resolve();handlers.activate({waitUntil:(promise:Promise<void>)=>{completion=promise}});await completion;assert.deepEqual(removed,['zhimou-mobile-v1'])})
test('mobile worker never intercepts authenticated APIs or mutation requests',()=>{const {handlers}=worker();let intercepted=false;for(const request of [{method:'GET',url:'https://local.test/api/v1/issues'},{method:'POST',url:'https://local.test/mobile/'},{method:'GET',url:'https://outside.test/photo'}])handlers.fetch({request,respondWith:()=>{intercepted=true}});assert.equal(intercepted,false)})
