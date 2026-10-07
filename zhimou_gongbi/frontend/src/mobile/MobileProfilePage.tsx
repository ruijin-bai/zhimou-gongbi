import './accountSheet.css'
import './profileReference.css'
import { useState, type ReactNode } from 'react'
import type {MobileIconName} from './WorkbenchIcon'
import {ProfileIcon} from './ProfileIcon'
import {MobileSheet} from './MobileWorkbench'
import type {Project} from './types'
interface Props {
 name:string;role:string;username?:string;unit?:string;duties:string;demo?:boolean;projects:Project[];projectId:string;onProject:(id:string)=>void
 queueCount:number|null;failedCount:number|null;draftCount:number|null;uploadedCount:number|null;hasCaptureDraft:boolean;hasDailyDraft?:boolean;saved:boolean;busy?:boolean
 onSceneRecords?:()=>void;onUploadSettings?:()=>void;uploadPolicyLabel?:string;onDrafts?:()=>void;onQueue:()=>void;onRecent:()=>void;onCapture:()=>void;onDaily:()=>void;onCircle:()=>void;onIssues:()=>void;onRecords?:()=>void;onTeam?:()=>void;onDevice?:()=>void;onNotificationSettings?:()=>void;onHelp?:()=>void;onLogout?:()=>void;extra?:ReactNode;history?:string[]
}
type Sheet = 'identity'|'drafts'|'records'|'project'|'device'|'upload'|'notifications'|'help'|'logout'|null
export default function MobileProfilePage(p:Props){
 const [sheet,setSheet]=useState<Sheet>(null)
 const go=(callback:()=>void)=>{setSheet(null);callback()}
 const rows=(items:{label:string;icon:MobileIconName;detail?:string;action:()=>void}[])=>items.map(item=><button type="button" className="mp-row" key={item.label} onClick={item.action}><span className="mpr-icon-tile">{item.icon==='gallery'?<img src="/assets/mobile-profile-v3/gallery.webp" alt="" aria-hidden="true"/>:<ProfileIcon name={item.icon}/>}</span><span>{item.label}</span>{item.detail&&<small>{item.detail}</small>}<ProfileIcon name="chevron"/></button>)
 const titles:Record<Exclude<Sheet,null>,string>={identity:'账号信息',drafts:'我的草稿',records:'办理记录',project:'项目与班组',device:'设备与权限',upload:'上传设置',notifications:'消息提醒',help:'使用帮助',logout:'退出登录'}
 return <section className="mp-page">
  <h1>我的</h1>
  <button type="button" className="mp-identity" onClick={()=>setSheet('identity')} aria-label="查看账号信息"><span className="mp-avatar">{p.demo?<img src="/assets/mobile-profile-v3/avatar.webp" alt="示例员工头像"/>:<ProfileIcon name="user"/>}</span><span className="mp-person"><span className="mp-name"><b>{p.name}</b>{p.demo&&<small>示例</small>}</span><span>{p.role}</span><span>{p.unit||'所属单位未提供'}</span><small>{p.duties}</small></span><span className="ma-entry">账号信息<ProfileIcon name="chevron"/></span></button>
  <div className="mp-project"><ProfileIcon name="building"/><select aria-label="个人中心当前项目" value={p.projectId} disabled={p.busy} onChange={e=>p.onProject(e.target.value)}>{!p.projects.length&&<option value="">暂无可用项目</option>}{p.projects.map(project=><option key={project.id} value={project.id}>{project.name}</option>)}</select></div>
  {!!p.failedCount&&<button type="button" className="mp-alert" onClick={p.onQueue}><ProfileIcon name="uploadFilled"/><span><b>{p.failedCount} 条资料上传失败</b><small>已保存在本机，尚未完成上传</small></span><span>查看并重试<ProfileIcon name="chevron"/></span></button>}
  <section className="mp-group mp-material"><h2>我的资料</h2><div>{([{label:'待上传',count:p.queueCount,icon:'upload',action:p.onQueue},{label:'我的草稿',count:p.draftCount,icon:'diary',action:p.onDrafts||(()=>setSheet('drafts'))},{label:'上传记录',count:p.uploadedCount,icon:'refresh',action:p.onRecent}] as const).map(item=><button type="button" key={item.label} aria-label={item.label} onClick={item.action}><ProfileIcon name={item.icon}/><span>{item.label}</span><b>{item.count===null?'查看':item.count}</b></button>)}</div>{!p.demo&&<p className="mp-count-note">上传记录为近期可读取资料，非历史总量</p>}</section>
  {(p.hasCaptureDraft||p.hasDailyDraft)&&<section className="mp-resume"><ProfileIcon name="diary"/><div><b>继续上次记录</b><p>{p.hasCaptureDraft?'现场采集草稿':'工程日报草稿'} · {p.projects.find(project=>project.id===p.projectId)?.name||'当前项目'}</p><small>{p.hasCaptureDraft?(p.saved?'已保存到本机':'保存状态待确认'):'本机草稿，可继续编辑'}</small></div><button type="button" className="secondary-button" onClick={p.hasCaptureDraft?p.onCapture:p.onDaily}>继续编辑</button></section>}
  <section className="mp-group"><h2>工作记录</h2>{rows([...(p.onSceneRecords?[{label:'现场记录',icon:'diary' as MobileIconName,action:p.onSceneRecords}]:[]),{label:'我的现场圈',icon:'gallery',action:p.onCircle},{label:'办理记录',icon:'shield',action:p.onRecords||(()=>setSheet('records'))},{label:'项目与班组',icon:'building',action:p.onTeam||(()=>setSheet('project'))}])}</section>
  <section className="mp-group"><h2>设置与帮助</h2>{rows([{label:'设备与权限',icon:'mic',detail:'使用时确认',action:p.onDevice||(()=>setSheet('device'))},{label:'上传设置',icon:'uploadFilled',detail:p.uploadPolicyLabel||'弱网续传',action:p.onUploadSettings||(()=>setSheet('upload'))},{label:'消息提醒',icon:'bell',action:p.onNotificationSettings||(()=>setSheet('notifications'))},{label:'使用帮助',icon:'todo',action:p.onHelp||(()=>setSheet('help'))}])}</section>
  <footer className="mp-footer"><span>{p.demo?'示例预览 · 数据仅存本机':'同一系统 · 手机工作入口'}<small>{p.demo?'本页为示例数据。':'账号权限与电脑端一致。'}</small></span><button type="button" disabled={p.busy} onClick={()=>setSheet('logout')}>退出登录</button></footer>
  {sheet&&<MobileSheet title={titles[sheet]} onClose={()=>setSheet(null)}>
   {sheet==='identity'&&<div className="ma-account"><div className="ma-person"><span className="ma-avatar">{p.demo?<img src="/assets/mobile-profile-v3/avatar.webp" alt="示例员工头像"/>:<ProfileIcon name="user"/>}</span><b>{p.name}</b>{p.demo&&<span className="ma-badge">示例账号</span>}</div><dl>{[['登录账号',p.demo?'示例账号':p.username||'未提供'],['当前岗位',p.role],['账号角色',p.demo?`${p.role}（示例）`:p.role],['所属单位',p.demo?'第一施工单位（示例）':p.unit||'未提供'],['所属班组',p.demo?p.unit||'示例班组':'未提供']].map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl><button className="ma-team" onClick={()=>go(p.onTeam||(()=>setSheet('project')))}><ProfileIcon name="building"/><span><b>查看项目与班组</b><small>点击查看详细工作归属</small></span><ProfileIcon name="chevron"/></button>{p.demo&&<section className="ma-demo"><div><h3>演示岗位</h3><span>仅影响预览</span></div>{p.extra}<p>正式账号的角色和责任归属由项目管理，不能在此自行切换。</p></section>}<p className="ma-help">账号信息有误，请通过项目既有渠道联系管理员。</p><button className="primary-button ma-close" onClick={()=>setSheet(null)}>关闭</button></div>}

   {sheet==='drafts'&&<><p>草稿尚未上传或提交办理；请选择继续编辑的位置。</p><button className="mw-record-row" onClick={()=>go(p.onCapture)}>采集草稿{p.hasCaptureDraft?' · 有待处理资料':''}</button><button className="mw-record-row" onClick={()=>go(p.onDaily)}>日报草稿与状态</button></>}
   {sheet==='records'&&<><p>整改提交后仍需其他人员独立复查；记录不代替人工确认。</p>{p.demo?(p.history?.length?p.history.map((row,i)=><p className="mw-history-row" key={i}>{row}</p>):<p>暂无本机模拟办理记录</p>):<p>进入当前项目问题列表，选择事项后查看其办理记录。</p>}<button className="primary-button" onClick={()=>go(p.onIssues)}>查看问题与办理记录</button></>}
   {sheet==='project'&&<><p>当前项目：{p.projects.find(project=>project.id===p.projectId)?.name||'未选择'}</p><p>岗位：{p.role}</p><p>单位：{p.unit||'所属单位未提供'}</p><p>{p.duties}</p><p>资料按账号、项目隔离；切换项目不会变更已有资料归属。</p></>}
   {sheet==='device'&&<><p>相机、麦克风和定位权限由浏览器管理，本页未检测或申请授权。</p><p>拍照：在采集页点击“拍照采集”，按设备提示开启相机。</p><p>语音：点击语音入口后授权麦克风，转写文字需人工确认。</p><p>定位：在采集页主动获取位置；拒绝授权时不会补造位置。</p><button className="primary-button" onClick={()=>go(p.onCapture)}>进入采集页</button></>}
   {sheet==='upload'&&<><p>联网上传；断网资料保存在本机待传队列，恢复网络后按现有规则续传。</p><p>请勿清除浏览器站点数据或卸载前清理资料，未上传文件可能因此丢失。</p><p>当前版本未提供“仅Wi-Fi上传”设置，不会显示未生效的开关。</p><button className="primary-button" onClick={()=>go(p.onQueue)}>检查待上传资料</button></>}
   {sheet==='notifications'&&<><p>当前使用首页待办与系统内提醒。浏览器推送设置尚未接入。</p><button className="primary-button" onClick={()=>go(p.onIssues)}>查看我的问题</button></>}
   {sheet==='help'&&<><p>1. 选择本人项目和施工部位，拍照或从相册选择资料。</p><p>2. 可语音补充说明，确认文字后再上传。</p><p>3. 上传影像不等于提交整改或日报，请返回原事项核对并提交。</p><p>4. 整改由责任人提交证据，独立复查确认后由系统按规则闭合。</p><a href={p.demo?'/dashboard?mode=demo':'/dashboard'}>打开电脑端工作台</a></>}
   {sheet==='logout'&&<><p>{p.demo?'当前为示例预览，未登录真实账号；退出预览不会清除本机示例资料。':'退出后需使用同一账号、同一浏览器重新登录，才能继续处理所属草稿和队列。'}</p><p>未上传的资料尚未进入服务器，请先检查保存状态。不要清除浏览器数据。</p><div className="mw-form-actions"><button className="secondary-button" onClick={()=>go(p.onQueue)}>先检查待上传</button><button className="primary-button" disabled={p.busy||(!p.demo&&p.hasCaptureDraft&&!p.saved)} onClick={()=>{setSheet(null);p.onLogout?.()}}>{p.demo?'退出示例预览':'确认退出登录'}</button></div>{!p.demo&&p.hasCaptureDraft&&!p.saved&&<p role="alert">采集草稿保存状态尚未确认，请先返回采集页处理。</p>}</>}
  </MobileSheet>}
 </section>
}
