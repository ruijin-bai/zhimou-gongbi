import type {CaptureRecord} from '../../types/capture'
const labels:Record<string,string>={quantity:'工程量',unit:'单位',description:'情况',location_text:'位置',process:'工序',work_task_id:'任务',kind:'记录类型'}
const text=(value:string|null)=>value==null?'未提供':value
export default function CaptureAITrace({record}:{record:CaptureRecord}){
  if(!record.ai_trace)return null
  const trace=record.ai_trace
  return <details style={{marginTop:12,overflowWrap:'anywhere'}}><summary>自动整理与修改记录</summary>
    <p>整理模型：{trace.model||'未提供'} · 完成时间：{trace.finished_at||'未提供'}</p>
    <p>原话、AI建议和人工填报分别保留；采纳不代表批准。</p>
    {record.items.map((item,index)=><div key={item.id}><strong>第{index+1}项</strong>
      {Object.entries(item.field_origins?.fields||{}).filter(([,value])=>value.origin==='human_edit').map(([key,value])=>
        <p key={key}>{labels[key]||key}：建议 {text(value.proposed)} → 填报 {text(value.accepted)}</p>)}
    </div>)}
    <p>运行编号：{trace.run_id} · 提示版本：{trace.prompt_version} · 结构版本：{trace.schema_version}</p>
  </details>
}
