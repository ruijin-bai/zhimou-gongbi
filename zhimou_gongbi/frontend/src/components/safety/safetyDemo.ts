// Fixed browser-only evidence and decisions. Never pass demo identifiers to APIs.
export type Subject = 'safety' | 'quality'
export type Decision = '待确认' | '确认' | '修改' | '不采纳' | '无法判断'
export type Stage = '待人工核查' | '待处置' | '整改中' | '待复查' | '已闭合'
export interface SafetyGroup { id: string; title: string; location: string; part: string; assets: number[]; files: string[]; safety: string; quality: string; initial: Record<Subject, Stage>; excerpt: string }
export const safetyGroups: SafetyGroup[] = [
 { id: 'platform', title: '桥墩作业平台检查', location: 'K15+200', part: '桥墩施工', assets: [-1, 2, 1], files: ['AQ_DEMO_PLATFORM.jpg', 'IMG_1006_1130.jpg', 'IMG_1006_1015.jpg'], safety: '疑似临边防护缺口', quality: '混凝土表观疑似缺陷', initial: { safety: '待人工核查', quality: '待人工核查' }, excerpt: '作业平台施工，防护情况待检查。' },
 { id: 'deck', title: '桥面作业检查', location: 'K16+100', part: '桥面施工', assets: [5, 2], files: ['IMG_1006_1735.jpg', 'IMG_1006_1130.jpg'], safety: '脚手架连接待核查', quality: '材料堆放范围待核查', initial: { safety: '待人工核查', quality: '待人工核查' }, excerpt: '桥面作业持续开展，现场防护及表观质量需核查。' },
]
export interface SafetyDraft { description: Decision; position: Decision; text: string; reason: string; classification: '安全' | '质量' | '待分类'; owner: string; deadline: string; measure: string; review: '待判断' | '不通过' | '证据不足'; stage: Stage; savedAt?: string; history: string[]; siteEvidence?: string; disposition?: '待研判' | '待补依据' | '不采纳' }
export const draftKey = (group: string, subject: Subject) => `${group}:${subject}`
export const newSafetyDraft = (group: SafetyGroup, subject: Subject): SafetyDraft => ({ description: '待确认', position: '待确认', text: group[subject], reason: '', classification: group.id === 'deck' && subject === 'quality' ? '待分类' : subject === 'safety' ? '安全' : '质量', owner: subject === 'quality' && group.id === 'platform' ? '示例质量员' : '', deadline: subject === 'quality' && group.id === 'platform' ? '2026-10-08' : '', measure: '', review: '待判断', stage: group.initial[subject], history: [], siteEvidence: '', disposition: '待研判' })
export const initialSafetyDrafts = () => Object.fromEntries(safetyGroups.flatMap(g => (['safety','quality'] as Subject[]).map(s => [draftKey(g.id, s), newSafetyDraft(g, s)])))
export function readSafetyDrafts(key: string): Record<string, SafetyDraft> {
 const base = initialSafetyDrafts()
 try { const saved = JSON.parse(localStorage.getItem(key) || '{}'); for (const [id, value] of Object.entries(saved)) {
  const v = value as SafetyDraft
  if (base[id] && v && ['待确认','确认','修改','不采纳','无法判断'].includes(v.description) && ['待确认','确认','修改','不采纳','无法判断'].includes(v.position) && ['安全','质量','待分类'].includes(v.classification) && ['待人工核查','待处置','整改中','待复查','已闭合'].includes(v.stage) && ['待判断','不通过','证据不足'].includes(v.review) && ['text','reason','owner','deadline','measure'].every(k => typeof v[k as keyof SafetyDraft] === 'string') && Array.isArray(v.history) && v.history.every(x => typeof x === 'string')) base[id] = { ...v, siteEvidence: typeof v.siteEvidence === 'string' ? v.siteEvidence : '', disposition: ['待研判','待补依据','不采纳'].includes(v.disposition || '') ? v.disposition : '待研判' }
 } } catch { /* Invalid local records are ignored, never interpreted as business data. */ }
 return base
}
