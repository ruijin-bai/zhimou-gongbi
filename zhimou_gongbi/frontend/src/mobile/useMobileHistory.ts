import {useEffect, useRef} from 'react'

/** Keep route identifiers in history; credentials, photos and notes remain in existing stores. */
export function useMobileHistory<T>(scope:string,value:T,restore:(value:T|null)=>void,blocked:()=>boolean){
 const current=useRef({scope,value,restore,blocked});current.current={scope,value,restore,blocked}
 const restored=useRef<string|null>(null),bounce=useRef(false),consume=useRef(false)
 useEffect(()=>{
  history.replaceState({mobileRoute:{scope,value:current.current.value,dialog:false}},'')
  const observer=new MutationObserver(()=>{
   const dialog=document.querySelector('dialog[open]'),entry=history.state?.mobileRoute
   if(dialog&&!entry?.dialog)history.pushState({mobileRoute:{scope:current.current.scope,value:current.current.value,dialog:true}},'')
   else if(!dialog&&entry?.dialog&&entry.scope===current.current.scope&&JSON.stringify(entry.value)===JSON.stringify(current.current.value)){consume.current=true;history.back()}
  })
  observer.observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['open']})
  const pop=(event:PopStateEvent)=>{
   if(consume.current){consume.current=false;history.replaceState({mobileRoute:{scope:current.current.scope,value:current.current.value,dialog:false}},'');return}
   if(bounce.current){bounce.current=false;return}
   const dialog=document.querySelector<HTMLDialogElement>('dialog[open]')
   if(dialog){dialog.dispatchEvent(new Event('cancel',{cancelable:true}));return}
   if(current.current.blocked()){bounce.current=true;history.forward();return}
   const entry=event.state?.mobileRoute
   if(!entry||entry.scope!==current.current.scope){current.current.restore(null);history.replaceState({mobileRoute:{scope:current.current.scope,value:null,dialog:false}},'');return}
   restored.current=JSON.stringify(entry.value);current.current.restore(entry.value)
  }
  window.addEventListener('popstate',pop)
  return ()=>{observer.disconnect();window.removeEventListener('popstate',pop)}
 },[scope])
 const key=JSON.stringify(value)
 useEffect(()=>{
  if(restored.current===key){restored.current=null;return}
  const previous=history.state?.mobileRoute
  if(previous?.scope===scope&&JSON.stringify(previous.value)!==key){
   history[previous.dialog?'replaceState':'pushState']({mobileRoute:{scope,value,dialog:false}},'')
  }
 },[scope,key])
}
