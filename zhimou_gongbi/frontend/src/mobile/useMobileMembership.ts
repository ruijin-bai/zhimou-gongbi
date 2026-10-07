import {useEffect,useState} from 'react'
import {getMobileMembership,type MobileMembership} from './api'
export function useMobileMembership(token:string,projectId:string,enabled:boolean){
 const [state,setState]=useState<{scope:string;data:MobileMembership|null;error:string}>({scope:'',data:null,error:''}),[revision,setRevision]=useState(0)
 const scope=token+':'+projectId
 useEffect(()=>{if(!enabled||!token||!projectId)return;let alive=true;setState({scope,data:null,error:''});getMobileMembership(token,projectId).then(data=>{if(!data||!Array.isArray(data.assignments)||!Number.isInteger(data.version))throw new Error('归属数据不完整');if(alive)setState({scope,data,error:''})}).catch(e=>{if(alive)setState({scope,data:null,error:e instanceof Error?e.message:'归属读取失败'})});return()=>{alive=false}},[token,projectId,enabled,revision])
 return {data:state.scope===scope?state.data:null,error:state.scope===scope?state.error:'',retry:()=>setRevision(v=>v+1)}
}
