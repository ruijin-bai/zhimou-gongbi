export const ruleNames = ['基准与截止','日报与口径','总体与权重','偏差与阈值','通知与处置','复查与关闭'] as const
export type ProgressRule = {
 baseline:string; cutoff:string; calendar:string; quantity:string; mapping:boolean;
 weights:string[]; weightsConfirmed:boolean; level:string; scope:string; inherited:boolean; reason:string;
 thresholds:string[]; recover:string[]; duration:string; recoveryDays:string;
 owner:string; deadline:string; merge:boolean; ai:boolean; reminder:string; escalation:string;
 evidence:boolean; closer:string; effective:string;
}
export const initialProgressRule = ():ProgressRule => ({baseline:'基准 V2',cutoff:'2026-10-06',calendar:'项目施工日历',quantity:'当日增量',mapping:false,weights:['50','30','20'],weightsConfirmed:true,level:'分项',scope:'全部分项',inherited:true,reason:'',thresholds:['5','10'],recover:['3','8'],duration:'2',recoveryDays:'2',owner:'分项负责人',deadline:'2',merge:true,ai:true,reminder:'24',escalation:'超期升级项目负责人',evidence:true,closer:'项目复查负责人',effective:'下一统计期'})
export function validProgressRule(v:unknown):v is ProgressRule {
 if(!v||typeof v!=='object')return false
 const c=v as ProgressRule
 return Object.entries(initialProgressRule()).every(([k,x])=>Array.isArray(x)?Array.isArray(c[k as keyof ProgressRule])&&(c[k as keyof ProgressRule] as unknown[]).length===x.length&&(c[k as keyof ProgressRule] as unknown[]).every(y=>typeof y==='string'):typeof c[k as keyof ProgressRule]===typeof x)
}
export function progressErrors(c:ProgressRule):string[]{
 const e:string[]=[]
 if(!c.mapping)e.push('K15任务关联待核查')
 if(!c.baseline||!/^\d{4}-\d{2}-\d{2}$/.test(c.cutoff))e.push('基准与截止时间不完整')
 if(!c.weightsConfirmed||c.weights.some(v=>v.trim()===''||!Number.isFinite(+v)||+v<0)||Math.abs(c.weights.reduce((a,v)=>a+ +v,0)-100)>.001)e.push('分项权重须确认且合计100%')
 if(c.thresholds.some(v=>!v.trim()||!Number.isFinite(+v)||+v<=0||+v>100)||+c.thresholds[1]<=+c.thresholds[0])e.push('预警阈值须大于关注阈值，范围0—100个百分点')
 if(c.recover.some((v,i)=>!v.trim()||!Number.isFinite(+v)||+v<0||+v>=+c.thresholds[i]))e.push('恢复阈值须小于对应触发阈值')
 for(const k of ['duration','recoveryDays','deadline','reminder'] as const)if(!c[k].trim()||!Number.isInteger(+c[k])||+c[k]<1||+c[k]>365)e.push('持续时间、处理期限与提醒间隔须为1—365的整数')
 if(!c.inherited&&!c.reason.trim())e.push('单独配置须填写覆盖原因')
 if(!c.owner||!c.closer)e.push('处理与复查角色须指定')
 if(!c.evidence)e.push('关闭必须保留复查证据要求')
 return e
}
export type TrialRow={name:string; before:string; after:string; change:string; evidence:string}
export function trialProgress(c:ProgressRule,old:ProgressRule,sample:string):TrialRow[]{
 const days=sample==='单日波动'?1:3
 const classify=(v:number,x:ProgressRule)=>days<+x.duration?'未达持续条件':v>=+x.thresholds[1]?'预警':v>=+x.thresholds[0]?'关注':'未触发'
 return [{name:'路基',gap:12},{name:'桥涵',gap:7},{name:'排水',gap:2}].filter(x=>c.scope==='全部分项'||x.name===c.scope).map(x=>{
 const eligible=c.mapping&&sample!=='单位冲突'&&sample!=='待批准数量'&&c.baseline==='基准 V2'&&c.cutoff==='2026-10-06'&&c.level==='分项'
 const before=classify(x.gap,old),after=eligible?classify(x.gap,c):'不可计算'
 return {name:x.name,before,after,change:after==='不可计算'?'核查缺项':before===after?'保持':after==='未触发'?'不再触发（待复查）':'等级变化',evidence:eligible?`示例基准V2 · 10月6日 · 落后${x.gap}个百分点 · 连续${days}日`:'示例数据仅覆盖V2/10月6日/分项；需同口径已批准数据与确认映射'}
 })
}
export function progressCanActivate(c:ProgressRule,saved:ProgressRule,checked:string,impact:boolean,rows:TrialRow[]){return !progressErrors(c).length&&JSON.stringify(c)===JSON.stringify(saved)&&checked===JSON.stringify(c)&&impact&&rows.length>0&&rows.every(r=>r.after!=='不可计算')}
