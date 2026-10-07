import {request,uploadFiles,ApiError} from './api'
import type {CaptureFile} from './capturePersistence'
export interface ServerSceneRecord {
 id:string;project_id:string;owner_id:string;workpoint_id:string;title:string;note:string;recorded_at:string;record_date:string;content_sha256:string
 images:{id:string;name:string;type:string}[];documents:{id:string;name:string;bytes:number;sha256:string;type:string}[];links:{kind:'daily'|'issue';target_id:string}[]
}
export interface SyncedSceneFile extends CaptureFile {imageId?:string;documentId?:string}
export interface SceneRecordInput {id:string;title:string;note:string;part:string;time:string;files:SyncedSceneFile[];server?:ServerSceneRecord}
export const readScenes=(token:string,projectId:string,page=1,filter?:{daily_log_id?:string;issue_id?:string})=>request<{items:ServerSceneRecord[];total:number}>(`/scene-records?${new URLSearchParams({project_id:projectId,page:String(page),...filter})}`,{},token)
export const readScene=(token:string,id:string)=>request<ServerSceneRecord>(`/scene-records/${encodeURIComponent(id)}`,{},token)
export const linkScene=(token:string,id:string,kind:'daily'|'issue',target_id:string)=>request<ServerSceneRecord>(`/scene-records/${encodeURIComponent(id)}/links`,{method:'POST',body:JSON.stringify({kind,target_id})},token)
export async function sceneDocumentUrl(token:string,recordId:string,fileId:string){
 const response=await fetch(`/api/v1/scene-records/${encodeURIComponent(recordId)}/files/${encodeURIComponent(fileId)}`,{headers:{Authorization:`Bearer ${token}`}})
 if(!response.ok)throw new ApiError('资料读取失败，请重试',response.status)
 return URL.createObjectURL(await response.blob())
}
export async function syncScene(token:string,projectId:string,record:SceneRecordInput,onProgress:(record:SceneRecordInput)=>Promise<void>){
 const next={...record,files:record.files.map(f=>({...f}))}
 for(const file of next.files){
  if(/\.(pdf|docx?)$/i.test(file.name||file.file?.name||''))continue
  if(file.imageId)continue
  if(!file.file)throw new ApiError('本机原文件缺失，请补充原附件')
  if(!/\.(jpe?g|png|mp4|mov)$/i.test(file.file.name))throw new ApiError('服务器影像目前支持JPG、PNG、MP4、MOV；请先转换HEIC/WebP')
  const images=await uploadFiles(token,[file.file],{projectId,workpointId:record.part,captureTime:record.time,remark:record.note,location:null,idempotencyKey:`scene:${record.id}:${file.id}`})
  if(images.length!==1||images[0].project_id!==projectId||images[0].workpoint_id!==record.part)throw new ApiError('上传归属校验失败')
  file.imageId=images[0].id
  await onProgress({...next,files:next.files.map(f=>({...f}))})
 }
 const form=new FormData()
 // 日报现有日期口径为capture_time的日期；保留原记录时间，不改成同步日期。
 form.set('record',JSON.stringify({project_id:projectId,workpoint_id:record.part,title:record.title,note:record.note,recorded_at:record.time,record_date:record.time.slice(0,10),image_ids:next.files.flatMap(f=>f.imageId?[f.imageId]:[])}))
 for(const file of next.files.filter(f=>/\.(pdf|docx?)$/i.test(f.name||f.file?.name||''))){
  if(!file.file)throw new ApiError('资料原文件缺失，请按原记录重试')
  form.append('files',file.file,file.file.name)
 }
 const server=await request<ServerSceneRecord>(`/scene-records/${encodeURIComponent(record.id)}`,{method:'PUT',body:form},token)
 if(server.project_id!==projectId||server.workpoint_id!==record.part)throw new ApiError('服务器记录归属异常')
 return {...next,server}
}
