export const roles = ['现场人员','独立复核人员','审批负责人','项目管理员'] as const
export const operations = ['查看','编辑','提交','复核','审批','导出'] as const
export type Role=typeof roles[number]
export type Operation=typeof operations[number]
export type Member={id:string;name:string;roles:Role[];scope:string;available:boolean}
export type NodeConfig={person:string;scope:string;deadline:string;returnTo:string;timeout:string}
export type ApprovalConfig={members:Member[];nodes:NodeConfig[];grants:Record<Role,Operation[]>;delegate:{enabled:boolean;from:string;to:string;start:string;end:string;scope:string;handoff:boolean};reason:string;effective:string}
export const nodeNames=['草稿核对','提交复核','独立复核','审批发布','实绩归集']
export const nodeRoles=['现场人员','现场人员','独立复核人员','审批负责人','系统归集']
export const sectionNames=['角色与成员','数据与操作权限','审批流程','独立复核约束','代理与人员交接','审计与生效']
export const scenarios=['正常提交','退回重提','办理人缺位','超时未处理','代理到期','同人职责冲突']
export function initialApproval():ApprovalConfig{return {
 members:[['zhang','张工',['现场人员','独立复核人员']],['li','李工',['独立复核人员']],['wang','王工',['审批负责人']],['chen','陈工',['项目管理员']],['zhao','赵工',['现场人员']],['liu','刘工',['独立复核人员']],['zhou','周工',['审批负责人']],['wu','吴工',['现场人员']]].map(([id,name,r])=>({id:id as string,name:name as string,roles:r as Role[],scope:'当前项目',available:true})),
 nodes:['zhang','zhang','zhang','','system'].map(person=>({person,scope:'当前项目 · 负责分项',deadline:'2',returnTo:'原提交人',timeout:'提醒并升级负责人'})),
 grants:{现场人员:['查看','编辑','提交'],独立复核人员:['查看','复核'],审批负责人:['查看','审批','导出'],项目管理员:['查看','导出']},
 delegate:{enabled:false,from:'li',to:'liu',start:'2026-10-06',end:'2026-10-10',scope:'K15分项',handoff:false},reason:'',effective:'后续新事项'
}}
export function validApproval(v:unknown):v is ApprovalConfig{
 if(!v||typeof v!=='object')return false
 const c=v as ApprovalConfig
 return Array.isArray(c.members)&&c.members.length===8&&new Set(c.members.map(m=>m?.id)).size===8&&c.members.every(m=>m&&typeof m.id==='string'&&typeof m.name==='string'&&Array.isArray(m.roles)&&m.roles.every(r=>roles.includes(r))&&typeof m.scope==='string'&&typeof m.available==='boolean')&&Array.isArray(c.nodes)&&c.nodes.length===5&&c.nodes.every(n=>n&&['person','scope','deadline','returnTo','timeout'].every(k=>typeof n[k as keyof NodeConfig]==='string'))&&!!c.grants&&roles.every(r=>Array.isArray(c.grants[r])&&c.grants[r].every(o=>operations.includes(o)))&&!!c.delegate&&typeof c.delegate.enabled==='boolean'&&typeof c.delegate.handoff==='boolean'&&['from','to','start','end','scope'].every(k=>typeof c.delegate[k as keyof ApprovalConfig['delegate']]==='string')&&typeof c.reason==='string'&&typeof c.effective==='string'
}
export type Check={node:number;text:string;kind:'conflict'|'missing'}
export function approvalChecks(c:ApprovalConfig):Check[]{
 const out:Check[]=[]
 for(let i=0;i<4;i++){
 const n=c.nodes[i],m=c.members.find(x=>x.id===n.person)
 if(!m||!m.available){out.push({node:i,text:nodeNames[i]+'未指定可用办理人',kind:'missing'});continue}
 if(!m.roles.includes(nodeRoles[i] as Role))out.push({node:i,text:m.name+'缺少'+nodeRoles[i]+'角色',kind:'conflict'})
 const op:Operation=i===0?'编辑':i===1?'提交':i===2?'复核':'审批'
 if(!m.roles.some(r=>c.grants[r].includes(op)))out.push({node:i,text:m.name+'不具备'+op+'权限',kind:'conflict'})
 if(m.scope!=='当前项目'&&m.scope!=='K15分项')out.push({node:i,text:m.name+'不在示例K15数据范围',kind:'conflict'})
 if(!n.deadline.trim()||!Number.isInteger(+n.deadline)||+n.deadline<1||+n.deadline>30)out.push({node:i,text:'处理期限须为1—30工作日',kind:'missing'})
 }
 if(c.nodes[2].person&&(c.nodes[2].person===c.nodes[1].person||c.nodes[2].person===c.nodes[0].person))out.push({node:2,text:'提交/编制人与复核人为同一人',kind:'conflict'})
 if(c.nodes[3].person&&(c.nodes[3].person===c.nodes[1].person||c.nodes[3].person===c.nodes[0].person))out.push({node:3,text:'审批人与提交/编制人为同一人',kind:'conflict'})
 if(!c.members.some(m=>m.available&&m.roles.includes('项目管理员')))out.push({node:0,text:'至少保留一名可用项目管理员',kind:'conflict'})
 const d=c.delegate
 if(d.enabled){if(d.from!==c.nodes[2].person)out.push({node:2,text:'代理原办理人须为当前独立复核人员',kind:'conflict'});const from=c.members.find(m=>m.id===d.from),to=c.members.find(m=>m.id===d.to);if(!from||!to?.available||from.id===to.id||!to.roles.includes('独立复核人员')||!to.roles.some(r=>c.grants[r].includes('复核')))out.push({node:2,text:'代理双方与接替人复核资格不满足',kind:'conflict'});if(d.to===c.nodes[0].person||d.to===c.nodes[1].person)out.push({node:2,text:'代理不能绕过独立复核约束',kind:'conflict'});if(!/^\d{4}-\d{2}-\d{2}$/.test(d.start)||!/^\d{4}-\d{2}-\d{2}$/.test(d.end)||d.start>d.end)out.push({node:2,text:'代理有效期不完整或顺序错误',kind:'missing'});if(!d.handoff)out.push({node:2,text:'代理待办尚未确认交接',kind:'missing'})}
 return out
}
export function permissionPreview(c:ApprovalConfig,id:string,op:Operation,scope:string,state:string){
 const m=c.members.find(x=>x.id===id)
 const steps=[{label:'成员在岗',ok:!!m?.available},{label:'角色具备'+op+'权限',ok:!!m?.roles.some(r=>c.grants[r].includes(op))},{label:'业务对象属于数据范围',ok:!!m&&(m.scope==='当前项目'||m.scope===scope)},{label:'业务状态允许操作',ok:op==='复核'?state==='待复核':op==='审批'?state==='待审批':op==='编辑'||op==='提交'?state==='草稿':true},{label:'实际办理人满足职责分离',ok:!['复核','审批'].includes(op)||![c.nodes[0].person,c.nodes[1].person].includes(id)}]
 return {steps,allowed:steps.every(x=>x.ok)}
}
export function walkApproval(c:ApprovalConfig,scenario:string){
 const checks=approvalChecks(c)
 if(c.delegate.enabled&&(c.delegate.start>'2026-10-06'||c.delegate.end<'2026-10-06'))checks.push({node:2,text:'代理不在试走查基准日2026-10-06的有效期内',kind:'missing'})
 if(checks.length)return {ok:false,steps:checks.map(x=>nodeNames[x.node]+'：'+x.text)}
 if(scenario==='办理人缺位')return {ok:false,steps:['模拟独立复核人员离岗：停止流转，等待有资格人员接替。']}
 if(scenario==='同人职责冲突')return {ok:false,steps:['模拟提交人与代理复核人为同一人：拒绝复核，不以角色名称代替人员独立性。']}
 if(scenario==='代理到期')return {ok:false,steps:['模拟代理已到期：撤去代理办理资格，未办事项等待重新交接。']}
 if(scenario==='超时未处理')return {ok:false,steps:['超时节点：'+c.nodes[2].timeout+'。保留待处理状态，不自动批准。']}
 if(scenario==='退回重提')return {ok:true,steps:['独立复核退回 → '+c.nodes[2].returnTo,'修改后重新提交 → 独立复核 → 审批发布','全部为试走查，未改写真实事项。']}
 return {ok:true,steps:nodeNames.map((n,i)=>n+'：'+(i===4?'仅批准后归集，不等同业主计量认证':'由'+c.members.find(m=>m.id===c.nodes[i].person)?.name+'办理 · 模拟'))}
}
export type ApprovalTrial={fingerprint:string;scenario:string;ok:boolean;steps:string[];time:string}
export function canActivateApproval(c:ApprovalConfig,saved:ApprovalConfig,t:ApprovalTrial|null,impact:boolean){return !approvalChecks(c).length&&JSON.stringify(c)===JSON.stringify(saved)&&t?.fingerprint===JSON.stringify(c)&&t.ok&&t.scenario==='正常提交'&&impact&&!!c.reason.trim()}
export function approvalChanges(c:ApprovalConfig,a:ApprovalConfig){const rows:{label:string;before:string;after:string}[]=[];c.nodes.forEach((n,i)=>{if(JSON.stringify(n)!==JSON.stringify(a.nodes[i]))rows.push({label:nodeNames[i],before:a.members.find(m=>m.id===a.nodes[i].person)?.name||'待指定',after:c.members.find(m=>m.id===n.person)?.name||'待指定'})});c.members.forEach(m=>{const old=a.members.find(x=>x.id===m.id);if(JSON.stringify(m)!==JSON.stringify(old))rows.push({label:m.name+'成员权限',before:old?old.roles.join('/')+' · '+old.scope+' · '+(old.available?'在岗':'离岗'):'无',after:m.roles.join('/')+' · '+m.scope+' · '+(m.available?'在岗':'离岗')})});roles.forEach(r=>{if(JSON.stringify(c.grants[r])!==JSON.stringify(a.grants[r]))rows.push({label:r+'操作权限',before:a.grants[r].join('、'),after:c.grants[r].join('、')})});if(JSON.stringify(c.delegate)!==JSON.stringify(a.delegate))rows.push({label:'代理与交接',before:a.delegate.enabled?'启用':'停用',after:c.delegate.enabled?`${c.delegate.from} → ${c.delegate.to} / ${c.delegate.start}—${c.delegate.end}`:'停用'});return rows}
