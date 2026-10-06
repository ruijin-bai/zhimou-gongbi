import {useEffect,useRef,useState} from 'react'
const dbName='zhimou-mobile-capture-drafts-v1'
const lanes=new Map<string,Promise<unknown>>()
function transact(key:string,value:unknown,write:boolean):Promise<unknown> {
 const next=(lanes.get(key)||Promise.resolve()).catch(()=>{}).then(()=>new Promise((resolve,reject)=>{
  const request=indexedDB.open(dbName,1)
  request.onupgradeneeded=()=>request.result.createObjectStore('drafts')
  request.onerror=()=>reject(request.error)
  request.onsuccess=()=>{
   const db=request.result
   try {
    const tx=db.transaction('drafts',write?'readwrite':'readonly'),store=tx.objectStore('drafts'),op=write?store.put(value,key):store.get(key)
    tx.oncomplete=()=>{db.close();resolve(op.result)}
    tx.onabort=tx.onerror=()=>{db.close();reject(tx.error)}
   } catch(error) {db.close();reject(error)}
  }
 }))
 lanes.set(key,next)
 return next
}
export interface CaptureFile {id:string;previewUrl:string;file?:File;name?:string}
function serialize<T extends {files:CaptureFile[]}>(snapshot:T){return {...snapshot,files:snapshot.files.map(item=>({...item,name:item.file?.name||item.name,previewUrl:item.file?'':item.previewUrl}))}}
export function useCapturePersistence<T extends {files:CaptureFile[]}>(key:string,value:T,onRestore:(value:T)=>void,enabled=true,requireFiles=false){
 const latest=useRef(value);latest.current=value
 const restore=useRef(onRestore);restore.current=onRestore
 const [readable,setReadable]=useState(''),[ready,setReady]=useState(''),[saved,setSaved]=useState<{key:string;value:T}|null>(null),[error,setError]=useState('')
 useEffect(()=>{
  let alive=true;setSaved(null);setError('')
  if(!enabled)return
  transact(key,null,false).then(raw=>{
   if(!alive)return
   const data=raw as T|undefined
   if(data&&(!Array.isArray(data.files)||data.files.length>30||data.files.some((item,index)=>!item||typeof item.id!=='string'||typeof item.previewUrl!=='string'||data.files.slice(0,index).some(previous=>previous.id===item.id)||(requireFiles&&!(item.file instanceof Blob)))))throw new Error('本机草稿格式异常')
   if(data&&!latest.current.files.length){
    const files=data.files.map(item=>({...item,file:item.file instanceof Blob?new File([item.file],item.file.name||item.name||'现场照片',{type:item.file.type,lastModified:item.file.lastModified}):undefined,previewUrl:item.file instanceof Blob?URL.createObjectURL(item.file):item.previewUrl}))
    restore.current({...data,files})
   }
   setReadable(key);setReady(key)
  }).catch(()=>{if(alive){setReady(key);setError('本机草稿读取失败，请勿刷新页面。')}})
  return()=>{alive=false}
 },[key,enabled,requireFiles])
 useEffect(()=>{
  if(!enabled||ready!==key||readable!==key)return
  let alive=true;setSaved(null)
  const snapshot=value,timer=setTimeout(()=>{
   transact(key,serialize(snapshot),true).then(()=>{if(alive){setSaved({key,value:snapshot});setError('')}}).catch(()=>{if(alive)setError('本机保存失败，资料尚未安全暂存。请保持页面打开。')})
  },180)
  return()=>{alive=false;clearTimeout(timer)}
 },[key,value,enabled,ready,readable])
 return {ready:!enabled||ready===key,saved:saved?.key===key&&saved.value===value,error,flush:(snapshot:T)=>transact(key,serialize(snapshot),true)}
}
