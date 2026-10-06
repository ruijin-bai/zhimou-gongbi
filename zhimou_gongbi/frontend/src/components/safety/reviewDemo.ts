// Browser-only review rules. These cannot authorize or execute a real closure.
export type ReviewOpinion = '未选择'|'通过'|'不通过'|'证据不足'
export interface ReviewDecision { opinion:ReviewOpinion; basis:string; reviewer:string; evidence:string[]; sourceVersion:string; result:'待独立复查'|'复查退回'|'已闭合'; history:string[]; closedAt?:string; closedOwner?:string }
export function reviewConditions(input:{pending:boolean;current:boolean;owner:string;reviewer:string;submittedEvidence:number;opinion:ReviewOpinion;basis:string;reviewEvidence:number}){
 const independent=!!input.owner.trim()&&!!input.reviewer.trim()&&input.owner.trim()!==input.reviewer.trim()
 const submitted=input.submittedEvidence>0
 const ready=input.pending&&input.current&&independent&&submitted&&input.opinion!=='未选择'&&!!input.basis.trim()
 const passing=input.opinion==='通过'&&input.reviewEvidence>0
 return {independent,submitted,canSubmit:ready&&(input.opinion!=='通过'||passing),canClose:ready&&passing}
}
export function readReviewDecisions(key:string):Record<string,ReviewDecision>{try{const data=JSON.parse(localStorage.getItem(key)||'{}');if(!data||typeof data!=='object'||Array.isArray(data))return {};return Object.fromEntries(Object.entries(data).filter(([,entry])=>{const v=entry as ReviewDecision;return v&&(v.closedOwner===undefined||typeof v.closedOwner==='string')&&(v.closedAt===undefined||typeof v.closedAt==='string'&&Number.isFinite(Date.parse(v.closedAt)))&&['未选择','通过','不通过','证据不足'].includes(v.opinion)&&['basis','reviewer','sourceVersion'].every(k=>typeof v[k as keyof ReviewDecision]==='string')&&['待独立复查','复查退回','已闭合'].includes(v.result)&&Array.isArray(v.evidence)&&v.evidence.every(x=>['inspection-demo','photo-demo'].includes(x))&&Array.isArray(v.history)&&v.history.every(x=>typeof x==='string')})) as Record<string,ReviewDecision>}catch{return {}}}
