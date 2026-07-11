/** ReportPreview — 报表预览 */
import React from 'react'
import { Paper, Typography, Box, Divider, Chip } from '@mui/material'
import type { WeeklyReport, MonthlyReport } from '../../types'

interface Props {
  report: WeeklyReport | MonthlyReport | null
  type: 'weekly' | 'monthly'
}

const ReportPreview: React.FC<Props> = ({ report, type }) => {
  if (!report) {
    return (
      <Paper sx={{ p: 4, textAlign: 'center', bgcolor: '#FFFFFF' }}>
        <Typography variant="body2" sx={{ color: '#5A6675' }}>请选择或生成报表</Typography>
      </Paper>
    )
  }

  const isWeekly = type === 'weekly'
  const title = isWeekly
    ? `施工周报 ${(report as WeeklyReport).week_start} ~ ${(report as WeeklyReport).week_end}`
    : `施工月报 ${(report as MonthlyReport).month}`

  const sections = [
    { label: '进度汇总', value: report.progress },
    { label: '人员投入', value: report.personnel_summary },
    { label: '机械投入', value: report.machinery_summary },
    { label: '材料使用', value: report.materials_summary },
    { label: '问题汇总', value: report.issues_summary },
    { label: isWeekly ? '下周计划' : '下月计划', value: isWeekly ? (report as WeeklyReport).next_week_plan : (report as MonthlyReport).next_month_plan },
  ]

  return (
    <Paper sx={{ p: 3, bgcolor: '#FFFFFF' }}>
      <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
        <Typography variant="h6" sx={{ color: '#1565A0' }}>{title}</Typography>
        <Chip label={report.status === 'submitted' ? '已提交' : '草稿'} size="small"
          sx={{ bgcolor: report.status === 'submitted' ? 'rgba(46,125,91,0.12)' : 'rgba(90,102,117,0.12)', color: report.status === 'submitted' ? '#2E7D5B' : '#5A6675' }} />
      </Box>
      <Divider sx={{ mb: 2, borderColor: '#E2E8F0' }} />
      {sections.map((section, idx) => (
        <Box key={idx} sx={{ mb: 2 }}>
          <Typography variant="subtitle2" sx={{ color: '#5A6675', mb: 0.5 }}>{section.label}</Typography>
          <Typography variant="body2" sx={{ color: '#1F2933', whiteSpace: 'pre-wrap', pl: 1 }}>
            {section.value || '-'}
          </Typography>
        </Box>
      ))}
    </Paper>
  )
}

export default ReportPreview
