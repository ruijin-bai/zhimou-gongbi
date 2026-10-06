import type { DailyLog } from '../../types'
// Isolated browser fixtures, never sent to business APIs.
const base: DailyLog = {
 id:'demo-1', project_id:null, date:'2026-10-06', workpoint_id:'demo-wp', weather:'晴',
 construction_part:'K15路基填筑', process:'影像可见填筑施工', personnel:'全天人数待补充',
 machinery:'影像可见挖掘机、运输车辆', materials:null, completion:null, issues:null,
 next_day_plan:null, personnel_count:null, machinery_count:null, quantity_done:null,
 quantity_unit:'m³', completion_percent:null, daily_output_value:null, status:'draft',
 created_by:'demo', version:3, revision_number:3, image_count:1, ai_generated:true,
 counts_as_real:false, created_at:'2026-10-06T09:24:00',updated_at:'2026-10-06T09:26:00',submitted_at:null,
}
export const demoLogs: DailyLog[] = [base,
 {...base,id:'demo-2',construction_part:'承台施工',process:'现场备注：模板安装',ai_generated:false,quantity_unit:null},
 {...base,id:'demo-3',construction_part:'现场排水',process:'正在进行沟槽整理',quantity_unit:null},
]
export const demoTasks = [
 {title:'补充填筑数量与依据',note:'K15路基 · 影响日报完整性'},
 {title:'确认资料所属任务',note:'1条记录存在两个候选任务'},
 {title:'核对明日施工安排',note:'口述记录尚未包含安排'},
]
