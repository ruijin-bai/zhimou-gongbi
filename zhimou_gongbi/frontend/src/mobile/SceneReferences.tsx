import {useEffect,useState} from 'react'
import {readScenes,sceneDocumentUrl,type ServerSceneRecord} from './sceneRecordApi'
import {getMobileImageUrl} from './api'
export default function SceneReferences({token,projectId,issueId,online}:{token:string;projectId:string;issueId:string;online:boolean}){
 const [rows,setRows]=useState<ServerSceneRecord[]>([]),[error,setError]=useState('')
 useEffect(()=>{let alive=true;setRows([]);setError('');if(!online)return;void (async()=>{const all:ServerSceneRecord[]=[];for(let page=1;;page++){const r=await readScenes(token,projectId,page,{issue_id:issueId});all.push(...r.items);if(all.length>=r.total)break;if(!r.items.length)throw new Error('现场资料列表不完整')}if(alive)setRows(all)})().catch(e=>{if(alive)setError(e.message)});return()=>{alive=false}},[token,projectId,issueId,online])
 const download=async(r:ServerSceneRecord,id:string,name:string,image=false)=>{try{const url=image?await getMobileImageUrl(token,id):await sceneDocumentUrl(token,r.id,id);const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),60000)}catch(e){setError(e instanceof Error?e.message:'原资料读取失败')}}
 if(!rows.length&&!error)return null
 return <section className="md-card"><h2>关联的现场记录资料</h2><p className="md-help">资料引用不代表整改提交、复查或闭合。</p>{error&&<p role="alert">{error}</p>}{rows.map(r=><div key={r.id}><b>{r.title}</b><p>{r.note}</p>{r.images.map(i=><button type="button" className="md-link" key={i.id} onClick={()=>void download(r,i.id,i.name,true)}>{i.name} · 查看原影像</button>)}{r.documents.map(d=><button type="button" className="md-link" key={d.id} onClick={()=>void download(r,d.id,d.name)}>{d.name} · 下载原资料</button>)}</div>)}</section>
}
