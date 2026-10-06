// Browser-only fixtures. Never pass these identifiers or decisions to business APIs.
export type DemoDecision = '待核对' | '确认可见' | '确认工序' | '无法判断' | '不采纳'
export interface DemoEvidence { id: string; filename: string; time: string; part: string; asset: number; recognition: '已识别' | '待识别' | '识别失败'; review: string; log: boolean }
export interface DemoDraft { part: string; decisions: DemoDecision[]; savedAt?: string }
export const demoParts = ['K15 路基填筑', '桥墩钢筋安装', '桥墩模板施工', '路基碾压', '桥面混凝土施工']
export const perceptionEvidence: DemoEvidence[] = [
  { id: 'perception-demo-1', filename: 'IMG_1006_0842.jpg', time: '08:42', part: '', asset: 0, recognition: '已识别', review: '待核对', log: false },
  { id: 'perception-demo-2', filename: 'IMG_1006_1015.jpg', time: '10:15', part: demoParts[1], asset: 1, recognition: '待识别', review: '无观察记录', log: false },
  { id: 'perception-demo-3', filename: 'IMG_1006_1130.jpg', time: '11:30', part: demoParts[2], asset: 2, recognition: '识别失败', review: '无观察记录', log: false },
  { id: 'perception-demo-4', filename: 'IMG_1006_1412.jpg', time: '14:12', part: demoParts[3], asset: 3, recognition: '已识别', review: '已确认', log: true },
  { id: 'perception-demo-5', filename: 'IMG_1006_1608.jpg', time: '16:08', part: '', asset: 4, recognition: '待识别', review: '无观察记录', log: false },
  { id: 'perception-demo-6', filename: 'IMG_1006_1735.jpg', time: '17:35', part: demoParts[4], asset: 5, recognition: '已识别', review: '待核对', log: false },
]
export const demoFields = ['工序', '可见机械', '工程量', '可见人员']
export const demoOptions: DemoDecision[] = ['待核对', '确认可见', '确认工序', '无法判断', '不采纳']
export const newDemoDraft = (row: DemoEvidence): DemoDraft => ({ part: row.part, decisions: row.asset === 0 ? ['待核对', '确认可见', '无法判断', '待核对'] : ['待核对', '待核对', '无法判断', '待核对'] })
export function demoObservation(row: DemoEvidence) {
  const process = ['路基填筑', '钢筋安装', '模板施工', '路基碾压', '混凝土浇筑', '桥面施工'][row.asset]
  return [
    `疑似${process}`,
    row.asset === 0 ? '挖掘机1台、运输车辆1辆' : row.asset === 3 ? '影像可见压路机1台' : row.asset === 4 ? '影像可见混凝土输送设备' : '无法可靠判断机械投入',
    '无法从单张影像判断，需补测量依据',
    '遮挡，无法可靠计数',
  ]
}
