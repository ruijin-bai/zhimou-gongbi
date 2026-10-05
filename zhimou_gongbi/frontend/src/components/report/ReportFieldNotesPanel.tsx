import { Box, Button, Stack, Typography } from '@mui/material'
import { useNavigate } from 'react-router-dom'
import type { ReportFieldNotes } from '../../types'
import { useUIContext } from '../../store/UIContext'
import { withReturnContext } from '../../utils/returnContext'

const labels = {
  activity_notes: '已受理人员文字（非批准工程量）',
  pending_text_clues: '待核文字线索（未登记问题）',
  registered_text_clues: '已人工登记的文字线索（非销项结论）',
  not_registered_text_clues: '人工不登记的文字线索（非安全结论）',
  pending_image_clues: '待核图像观察（非安全结论）',
  registered_image_clues: '已人工登记的图像线索（非销项结论）',
  not_registered_image_clues: '人工不登记的图像观察（非安全结论）',
} as const

export default function ReportFieldNotesPanel({ notes, returnTo = '/project-control/reports' }: { notes?: ReportFieldNotes; returnTo?: string }) {
  const navigate = useNavigate()
  const { requestNavigation } = useUIContext()
  if (!notes) return null
  return <Box component="details" sx={{ mb: 2, p: 1.5, border: 1, borderColor: 'divider', overflowWrap: 'anywhere' }} data-testid="report-field-notes">
    <Typography component="summary" sx={{ cursor: 'pointer' }}>现场文字与线索 · 当前报告冻结版本</Typography>
    <Typography variant="body2" color="text.secondary" sx={{ my: 1 }}>{notes.basis}</Typography>
    {Object.entries(labels).map(([group, label]) => {
      const key = group as keyof typeof labels
      const rows = notes[key] || []
      const count = notes.counts?.[key] ?? rows.length
      return <Box component="details" key={key} sx={{ my: 1.5 }}>
        <Typography component="summary" sx={{ cursor: 'pointer' }} fontWeight={600} variant="body2">{label} · {count} 条</Typography>
        {rows.map((row, index) => <Box key={`${row.item_id || row.run_id}-${index}`} sx={{ my: 1, pl: 1, borderLeft: 2, borderColor: 'divider' }}>
          <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{row.source_kind === 'synthetic' ? '【仿真来源】' : row.source_kind === 'demo' ? '【演示来源】' : ''}{row.text}</Typography>
          <Typography variant="caption" display="block">{row.occurrence_date ? `人员申报发生日 ${row.occurrence_date}` : `检查受理日 ${row.received_date}（拍摄时间、位置未核实）`}</Typography>
          {row.limitations && <Typography variant="body2">观察限制：{row.limitations}</Typography>}
          {row.suggested_check && <Typography variant="body2">建议核对：{row.suggested_check}</Typography>}
          {(row.reason || row.disposition?.reason) && <Typography variant="body2">不登记说明：{row.reason || row.disposition?.reason}</Typography>}
          <Box component="details"><Typography component="summary" variant="caption" sx={{ cursor: 'pointer' }}>冻结出处</Typography>
            <Typography variant="caption" display="block">来源 {row.record_id || row.run_id} · 冻结版本/决策 {row.capture_revision_id || row.decision_id || '本截点未办理'}</Typography>
          </Box>
          <Stack direction="row" gap={1} flexWrap="wrap">
            {row.issue_id && <Button size="small" onClick={() => requestNavigation(() => navigate(withReturnContext(`/issues?issue_id=${encodeURIComponent(row.issue_id!)}`, returnTo)))}>查看当前问题</Button>}
            {row.image_id && <Button size="small" onClick={() => requestNavigation(() => navigate(withReturnContext(`/images?image_id=${encodeURIComponent(row.image_id!)}`, returnTo)))}>查看原图</Button>}
          </Stack>
        </Box>)}
      </Box>
    })}
    {notes.counts && <Typography variant="caption">领导只读账号显示分类汇总；原文字与办理内容按现有权限查看。</Typography>}
    {notes.data_gaps?.includes('image_clue_period_timezone_unknown') && <Typography variant="body2">项目时区未确定，图像检查无法按期间归集；产值主报仍可编制。</Typography>}
  </Box>
}
