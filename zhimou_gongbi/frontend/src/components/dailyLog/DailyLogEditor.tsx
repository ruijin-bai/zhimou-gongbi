/** DailyLogEditor — 日报编辑器（左右分栏） */
import React, { useState, useEffect } from 'react'
import { Box, Grid, Paper, Typography, Button, Chip, Dialog, DialogTitle, DialogContent, DialogActions, TextField } from '@mui/material'
import SaveIcon from '@mui/icons-material/Save'
import SendIcon from '@mui/icons-material/Send'
import CheckCircleIcon from '@mui/icons-material/CheckCircle'
import UndoIcon from '@mui/icons-material/Undo'
import type { DailyLogDetail } from '../../types'
import { dailyLogsApi } from '../../api/dailyLogs'
import { DAILY_LOG_STATUS_LABELS, DAILY_LOG_STATUS_COLORS } from '../../utils/constants'
import DailyLogForm from './DailyLogForm'
import BoundImages from './BoundImages'
import { useAuth } from '../../hooks/useAuth'

interface Props {
  log: DailyLogDetail
  onSaved?: () => void
  onStatusChange?: () => void
}

const DailyLogEditor: React.FC<Props> = ({ log, onSaved, onStatusChange }) => {
  const { canReview } = useAuth()
  const [data, setData] = useState<Record<string, any>>({})
  const [saving, setSaving] = useState(false)
  const [returnDialogOpen, setReturnDialogOpen] = useState(false)
  const [returnReason, setReturnReason] = useState('')

  useEffect(() => {
    setData({
      weather: log.weather,
      construction_part: log.construction_part,
      process: log.process,
      personnel: log.personnel,
      machinery: log.machinery,
      materials: log.materials,
      completion: log.completion,
      issues: log.issues,
      next_day_plan: log.next_day_plan,
      // 结构化字段
      personnel_count: log.personnel_count ?? '',
      machinery_count: log.machinery_count ?? '',
      quantity_done: log.quantity_done ?? '',
      quantity_unit: log.quantity_unit ?? '',
      completion_percent: log.completion_percent ?? '',
      daily_output_value: log.daily_output_value ?? '',
    })
  }, [log])

  const handleChange = (field: string, value: string) => {
    setData((prev) => ({ ...prev, [field]: value }))
  }

  const handleSave = async () => {
    setSaving(true)
    try {
      await dailyLogsApi.update(log.id, data)
      onSaved?.()
    } catch (err: any) {
      console.error('保存失败:', err)
    } finally {
      setSaving(false)
    }
  }

  const handleSubmit = async () => {
    await dailyLogsApi.submit(log.id)
    onStatusChange?.()
  }

  const handleApprove = async () => {
    await dailyLogsApi.approve(log.id)
    onStatusChange?.()
  }

  const handleReturn = async (reason: string) => {
    await dailyLogsApi.return(log.id, reason)
    setReturnDialogOpen(false)
    setReturnReason('')
    onStatusChange?.()
  }

  const handleRemoveImage = async (imageId: string) => {
    await dailyLogsApi.unbindImage(log.id, imageId)
    onSaved?.()
  }

  const canEdit = log.status === 'draft' || log.status === 'returned'
  const canSubmit = canEdit
  const canApproveOrReturn = canReview && log.status === 'pending_review'

  return (
    <Box>
      {/* 顶部信息 */}
      <Paper sx={{ p: 2, mb: 2, bgcolor: '#FFFFFF' }}>
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <Box sx={{ display: 'flex', gap: 2, alignItems: 'center' }}>
            <Typography variant="h6" sx={{ color: '#1F2933' }}>{log.date}</Typography>
            <Chip
              label={DAILY_LOG_STATUS_LABELS[log.status]}
              sx={{ bgcolor: `${DAILY_LOG_STATUS_COLORS[log.status]}20`, color: DAILY_LOG_STATUS_COLORS[log.status] }}
            />
            <Typography variant="body2" sx={{ color: '#5A6675' }}>版本 v{log.version}</Typography>
          </Box>
          <Box sx={{ display: 'flex', gap: 1 }}>
            {canEdit && (
              <Button variant="outlined" startIcon={<SaveIcon />} onClick={handleSave} disabled={saving}>
                {saving ? '保存中...' : '保存草稿'}
              </Button>
            )}
            {canSubmit && (
              <Button variant="contained" color="primary" startIcon={<SendIcon />} onClick={handleSubmit}>
                提交复核
              </Button>
            )}
            {canApproveOrReturn && (
              <>
                <Button variant="contained" color="success" startIcon={<CheckCircleIcon />} onClick={handleApprove}>
                  审核通过
                </Button>
                <Button variant="outlined" color="error" startIcon={<UndoIcon />} onClick={() => setReturnDialogOpen(true)}>
                  退回修改
                </Button>
              </>
            )}
          </Box>
        </Box>
      </Paper>

      {/* 左右分栏 */}
      <Grid container spacing={2}>
        {/* 左栏：表单 */}
        <Grid item xs={12} md={8}>
          <Paper sx={{ p: 2, bgcolor: '#FFFFFF' }}>
            <DailyLogForm data={data} onChange={handleChange} readOnly={!canEdit} />
          </Paper>
        </Grid>
        {/* 右栏：绑定影像 */}
        <Grid item xs={12} md={4}>
          <Paper sx={{ p: 2, bgcolor: '#FFFFFF' }}>
            <Typography variant="subtitle2" sx={{ color: '#5A6675', mb: 1.5 }}>
              绑定影像 ({log.images?.length || 0})
            </Typography>
            <BoundImages
              images={log.images || []}
              onRemove={canEdit ? handleRemoveImage : undefined}
              readOnly={!canEdit}
            />
          </Paper>
        </Grid>
      </Grid>

      {/* 退回原因对话框（替代原生 prompt，UX 更一致） */}
      <Dialog open={returnDialogOpen} onClose={() => setReturnDialogOpen(false)} maxWidth="sm" fullWidth>
        <DialogTitle>退回日报修改</DialogTitle>
        <DialogContent>
          <TextField
            autoFocus
            margin="dense"
            label="退回原因"
            fullWidth
            multiline
            rows={3}
            value={returnReason}
            onChange={(e) => setReturnReason(e.target.value)}
            placeholder="请填写需要修改的具体内容，技术员将看到此说明"
          />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setReturnDialogOpen(false)}>取消</Button>
          <Button
            color="error"
            variant="contained"
            disabled={!returnReason.trim()}
            onClick={() => handleReturn(returnReason.trim())}
          >
            确认退回
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  )
}

export default DailyLogEditor
