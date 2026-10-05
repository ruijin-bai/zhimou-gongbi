import type { CaptureRecord } from '../types/capture'
import CaptureAITrace from '../components/common/CaptureAITrace'

const labels: Record<string, string> = { pending_mapping: '已受理 · 后台待关联', submitted_note: '情况已受理',
  pending_clue: '线索已受理 · 待岗位核对', pending_review: '已提交 · 等待原复核', confirmed: '服务器草稿', linked: '已关联事项', draft: '草稿' }
export default function CaptureReview({ record }: { record: CaptureRecord }) {
  return <section className="capture-receipt" aria-label="采集受理结果">
    <h3>服务端受理结果</h3>
    {record.items.map(item => <div key={item.id}><strong>{labels[item.state] || item.state}</strong><p>{item.description}</p>
      {item.quantity != null && <p>{item.quantity} {item.unit}</p>}
      {item.daily_log_id && <a href={`/daily-logs/${item.daily_log_id}`}>查看日报与复核记录</a>}
    </div>)}
    <p className="meta-line">受理不代表批准。数量通过现有独立复核后才计入实绩；情况和线索不产生数量。</p>
    <CaptureAITrace record={record}/>
  </section>
}
