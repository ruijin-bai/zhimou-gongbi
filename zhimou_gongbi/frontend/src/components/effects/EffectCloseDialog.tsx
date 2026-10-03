import React from 'react'
import { Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Stack, Typography } from '@mui/material'
import type { EffectMeasurement, EffectStudy, EffectSummary } from '../../api/effects'
import { effectQueueCounts } from '../../utils/effectRecordQueue'

interface Props {
  study: EffectStudy
  /** Always the full queue, never the visible filter or page. */
  records: EffectMeasurement[]
  summary: EffectSummary | null
  busy: boolean
  error: string
  onCancel: () => void
  onConfirm: () => void
}

const EffectCloseDialog: React.FC<Props> = ({ study, records, summary, busy, error, onCancel, onConfirm }) => {
  const counts = effectQueueCounts(records, study)
  const stale = !!summary && (summary.study.id !== study.id || summary.study.project_id !== study.project_id || summary.study.version !== study.version)
  const insufficient = !stale ? summary?.pairs.filter(pair => pair.comparison_level === 'insufficient') : undefined
  const unresolved = counts.pending > 0 || counts.follow_up > 0 || counts.unsuccessful > 0 || !summary || !!insufficient?.length
  return <Dialog open fullWidth maxWidth="sm" onClose={busy ? undefined : onCancel} aria-describedby="effect-close-consequences">
    <DialogTitle>结束本次采集</DialogTitle>
    <DialogContent><Stack spacing={1.5} data-testid="effect-close-checklist">
      <Box><Typography variant="subtitle2" sx={{ overflowWrap: 'anywhere' }}>{study.title}</Typography><Typography variant="caption" color="text.secondary">研究版本 {study.version} · 核对完整队列，包含当前页面未显示的记录</Typography></Box>
      <Alert severity="warning" id="effect-close-consequences">结束后将停止新增尝试、追加修订及独立复核，保留全部记录供查看和导出。未完成的核对不会自动通过。</Alert>
      {error && !stale && <Alert severity="error">{error}</Alert>}
      {stale ? <Alert severity="error">研究版本已变化，请选择“继续采集”，重新核对当前完整队列后再结束。本次未覆盖新版本。</Alert> : <>
      <Stack direction="row" spacing={0.75} useFlexGap flexWrap="wrap">
        <Chip size="small" label={`当前尝试 ${counts.current}`} />
        <Chip size="small" variant="outlined" label={`历史修订 ${counts.historical}`} />
        <Chip size="small" variant="outlined" label={`质量条件通过 ${counts.accepted}`} />
      </Stack>
      {!counts.current && <Alert severity="info">尚无当前尝试。结束后不能补录；这份研究不能作为已完成实际采集的证明。</Alert>}
      <Box sx={{ border: '1px solid #DDE5EF', p: 1.25 }}>
        <Typography variant="subtitle2">结束后仍保留的核对事项</Typography>
        <Typography variant="body2">待独立复核 {counts.pending} 条；需补充或修订 {counts.follow_up} 条</Typography>
        <Typography variant="body2">失败、拒答或未执行 {counts.unsuccessful} 条</Typography>
        <Typography variant="body2">对照依据不足：{insufficient ? `${insufficient.length} 组` : '统计尚未取得'}</Typography>
        <Typography variant="caption" color="text.secondary">失败状态与待复核可能重叠，不相加为样本总数。历史修订不算当前通过。</Typography>
      </Box>
      {!!insufficient?.length && <Box component="details"><Typography component="summary" variant="body2" sx={{ cursor: 'pointer', color: '#174A77' }}>查看对照依据不足的配对组</Typography><Stack spacing={0.5} sx={{ mt: 0.75 }}>{insufficient.map(pair => <Typography key={`${pair.source_kind}:${pair.pair_id}`} variant="body2" sx={{ overflowWrap: 'anywhere' }}>{pair.pair_id}</Typography>)}</Stack></Box>}
      {unresolved && <Typography variant="body2" color="warning.main">建议先继续采集，处理上述遗留项；如决定结束，这些事项仍按现状保留。</Typography>}
      </>}
      <Typography variant="body2" color="text.secondary">结束采集不代表真实来源或费用已核验，也不形成严格节省比例或项目落地结论。质量条件通过仅指精确记录版本的独立人工声明。</Typography>
    </Stack></DialogContent>
    <DialogActions sx={{ flexWrap: 'wrap' }}><Button disabled={busy} onClick={onCancel}>继续采集</Button><Button variant="contained" disabled={busy || stale} onClick={onConfirm}>确认结束</Button></DialogActions>
  </Dialog>
}
export default EffectCloseDialog
