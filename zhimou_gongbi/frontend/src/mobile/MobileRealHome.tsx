import { useEffect, useState } from 'react'
import { getMobileDailyLogs, getMobileIssueTodos } from './api'
import { MobileHome, type MobileTodo } from './MobileWorkbench'
import type { MobileDailyLogRecord, UserBrief } from './types'
import type { MobileDiaryEntry } from './MobileDailyLog'
export function localDay() {const date = new Date(); return `${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,'0')}-${String(date.getDate()).padStart(2,'0')}`}
export default function MobileRealHome({token,user,projectId,online,queueCount,canCapture,onCapture,onUploadFiles,onManual,onDaily,onIssue,onVoice,onQueue,revision}: {token: string; user: UserBrief; projectId: string; online: boolean; queueCount: number; canCapture: boolean; onCapture: () => void; onUploadFiles: () => void; onManual: () => void; onDaily: (entry?: MobileDiaryEntry) => void; onIssue: (id: string) => void; onVoice: () => void; onQueue: () => void; revision: number}) {
 const [tasks,setTasks] = useState<MobileTodo[]>([]), [daily,setDaily] = useState<MobileDailyLogRecord[]>([]), [loading,setLoading] = useState(true), [error,setError] = useState(''), [scopeNote,setScopeNote] = useState(''), [retry,setRetry] = useState(0)
 useEffect(() => {let alive = true; setTasks([]); setDaily([]); setLoading(true); setError('')
  if (!projectId || !online) {setLoading(false); setError(!projectId ? '请先选择项目，再读取本人待办。' : '当前离线，待办数量尚未核实。采集资料仍可保留到本机。'); return}
  Promise.all([getMobileIssueTodos(token,projectId),getMobileDailyLogs(token,projectId)]).then(([todo,logs]) => {
   if (!alive) return
   if (logs.some(log => log.project_id !== projectId)) throw new Error('日报列表的项目归属异常，请重试')
   const date = localDay(), own = logs.filter(log => log.created_by === user.id && ['draft','returned'].includes(log.status))
   const issueRows: MobileTodo[] = todo.items.map(item => ({id:item.id,title:item.title,status:item.overdue ? '已超期' : todo.scope === 'review' ? '待独立复查' : item.status === 'open' ? '待派发' : '待整改',tone:item.overdue ? 'red' : 'blue',due:item.deadline ? item.deadline === date ? '今日到期' : `${item.deadline} 到期` : '期限未设置',overdue:!!item.overdue,today:item.deadline === date,detail:item.control_measures || (todo.scope === 'review' ? '请核验整改证据并独立复查。' : '按原问题要求补充整改资料。'),source:todo.scope === 'review' ? '岗位复查待办，非个人指派' : '本人责任事项',action:todo.scope === 'review' ? '进行复查' : '进入整改',kind:'issue'}))
   const diaryRows: MobileTodo[] = own.map(log => ({id:log.id,title:`${log.date} 工程日报`,status:log.status === 'returned' ? '已退回' : '草稿待提交',tone:'amber',due:'期限未设置',overdue:false,today:false,detail:log.last_return?.reason || '核对已填写内容与影像引用，再提交复核。',source:`本人编制 · ${log.image_count}份影像引用`,action:log.status === 'returned' ? '补充日报' : '继续填写',kind:'daily'}))
   setTasks([...issueRows,...diaryRows].sort((a,b) => Number(b.overdue)-Number(a.overdue) || Number(b.today)-Number(a.today))); setDaily(own)
   setScopeNote(`${todo.scopeNote || '安质待办按服务端权限返回'}；仅汇集安质事项与本人日报草稿。`)
  }).catch(err => {if (alive) setError(err instanceof Error ? err.message : '待办读取失败，请重试')}).finally(() => {if (alive) setLoading(false)})
  return () => {alive = false}
 }, [token,user.id,projectId,online,revision,retry])
 return <MobileHome tasks={tasks} loading={loading} error={error} scopeNote={scopeNote} canCapture={canCapture} queueCount={queueCount} queueUnit="批" onCapture={onCapture} onUploadFiles={onUploadFiles} onManual={onManual} onDaily={() => onDaily()} onVoice={onVoice} onQueue={onQueue} onRefresh={() => setRetry(value => value+1)} onPreview={() => {}} onTask={task => {if (task.kind === 'issue') onIssue(task.id); else {const log = daily.find(item => item.id === task.id); if (log) onDaily({logId:log.id,workpointId:log.workpoint_id,date:log.date,imageIds:log.images?.map(image => image.id) || []})}}}/>
}
