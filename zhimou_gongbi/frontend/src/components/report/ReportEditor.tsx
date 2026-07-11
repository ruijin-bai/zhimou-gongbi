/** ReportEditor — 报表编辑器 */
import React, { useState, useEffect } from 'react'
import { Box, TextField, Button, Grid, Paper, Typography } from '@mui/material'
import SaveIcon from '@mui/icons-material/Save'
import SendIcon from '@mui/icons-material/Send'
import type { WeeklyReport, MonthlyReport } from '../../types'
import { reportsApi } from '../../api/reports'

interface Props {
  report: WeeklyReport | MonthlyReport | null
  type: 'weekly' | 'monthly'
  onSaved?: () => void
}

const ReportEditor: React.FC<Props> = ({ report, type, onSaved }) => {
  const [data, setData] = useState<Record<string, string>>({})
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    if (report) {
      setData({
        progress: report.progress || '',
        personnel_summary: report.personnel_summary || '',
        machinery_summary: report.machinery_summary || '',
        materials_summary: report.materials_summary || '',
        issues_summary: report.issues_summary || '',
        next_week_plan: type === 'weekly' ? (report as WeeklyReport).next_week_plan || '' : '',
        next_month_plan: type === 'monthly' ? (report as MonthlyReport).next_month_plan || '' : '',
      })
    }
  }, [report, type])

  const handleChange = (field: string, value: string) => {
    setData((prev) => ({ ...prev, [field]: value }))
  }

  const handleSave = async () => {
    if (!report) return
    setSaving(true)
    try {
      if (type === 'weekly') {
        await reportsApi.updateWeekly(report.id, data)
      } else {
        await reportsApi.updateMonthly(report.id, data)
      }
      onSaved?.()
    } catch (err: any) {
      console.error('保存失败:', err)
    } finally {
      setSaving(false)
    }
  }

  const handleSubmit = async () => {
    if (!report) return
    await handleSave()
    if (type === 'weekly') {
      await reportsApi.submitWeekly(report.id)
    } else {
      await reportsApi.submitMonthly(report.id)
    }
    onSaved?.()
  }

  const fields = [
    { key: 'progress', label: '进度汇总', rows: 4 },
    { key: 'personnel_summary', label: '人员投入', rows: 3 },
    { key: 'machinery_summary', label: '机械投入', rows: 3 },
    { key: 'materials_summary', label: '材料使用', rows: 3 },
    { key: 'issues_summary', label: '问题汇总', rows: 3 },
    { key: type === 'weekly' ? 'next_week_plan' : 'next_month_plan', label: type === 'weekly' ? '下周计划' : '下月计划', rows: 3 },
  ]

  if (!report) return null

  return (
    <Paper sx={{ p: 2, bgcolor: '#FFFFFF' }}>
      <Box sx={{ display: 'flex', justifyContent: 'flex-end', gap: 1, mb: 2 }}>
        <Button variant="outlined" startIcon={<SaveIcon />} onClick={handleSave} disabled={saving || report.status === 'submitted'}>
          {saving ? '保存中...' : '保存'}
        </Button>
        <Button variant="contained" color="primary" startIcon={<SendIcon />} onClick={handleSubmit} disabled={report.status === 'submitted'}>
          提交
        </Button>
      </Box>
      <Grid container spacing={2}>
        {fields.map((field) => (
          <Grid item xs={12} key={field.key}>
            <Typography variant="body2" sx={{ color: '#5A6675', mb: 0.5, fontWeight: 600 }}>{field.label}</Typography>
            <TextField
              fullWidth
              size="small"
              multiline
              rows={field.rows}
              value={data[field.key] || ''}
              onChange={(e) => handleChange(field.key, e.target.value)}
              disabled={report.status === 'submitted'}
              sx={{ '& .MuiOutlinedInput-root': { bgcolor: '#FFFFFF' } }}
            />
          </Grid>
        ))}
      </Grid>
    </Paper>
  )
}

export default ReportEditor
