/** 审核台：数据审核员对当前日报的审批前提示 + 快报来源说明（AI整理/人工确认分列） */
import React, { useEffect, useState } from 'react'
import { Alert, Box, Chip, Stack, Typography } from '@mui/material'
import { SEVERITY_COLOR, SEVERITY_LABEL, siteloopApi, type Suggestion } from '../../api/siteloop'

const ReviewAuditHints: React.FC<{ logId: string; projectId: string; snapshot?: Record<string, any> | null }> = ({ logId, projectId, snapshot }) => {
  const [items, setItems] = useState<Suggestion[]>([])
  useEffect(() => {
    siteloopApi.suggestions({ project_id: projectId, subject_id: logId, agent_code: 'data_audit', status: 'open' }).then((r) => setItems(r.data)).catch(() => setItems([]))
  }, [logId, projectId])
  const fromCapture = snapshot?.source === 'capture_agent'
  if (!items.length && !fromCapture) return null
  return (
    <Box sx={{ mt: 2 }} data-testid="review-audit-hints">
      {fromCapture && <Typography sx={{ fontSize: 12.5, color: '#5A6675', mb: 1 }}>来源：现场快报（AI整理建议：{snapshot?.suggested_quantity ?? '—'}；数量与归属已由报量人勾选确认，批准后才入账）</Typography>}
      {items.length > 0 && <Alert severity="warning" icon={false}>
        <Typography sx={{ fontWeight: 700, fontSize: 13, mb: 0.5 }}>数据审核员提示（建议，不替你决定）</Typography>
        <Stack gap={0.5}>{items.map((s) => <Box key={s.id} sx={{ display: 'flex', gap: 1, alignItems: 'flex-start' }}>
          <Chip size="small" label={SEVERITY_LABEL[s.severity]} sx={{ bgcolor: SEVERITY_COLOR[s.severity], color: '#fff', height: 20 }} />
          <Box><Typography sx={{ fontSize: 13, fontWeight: 600 }}>{s.title}</Typography><Typography sx={{ fontSize: 12.5 }}>{s.body}</Typography></Box>
        </Box>)}</Stack>
      </Alert>}
    </Box>
  )
}
export default ReviewAuditHints
