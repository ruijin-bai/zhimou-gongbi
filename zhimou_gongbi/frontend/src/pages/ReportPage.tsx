/** ReportPage — 周报月报 */
import React, { useState, useEffect, useCallback } from 'react'
import { Box, Button, Grid, Card, CardContent, Typography, List, ListItem, ListItemText, Chip, Snackbar, Alert } from '@mui/material'
import AutoGraphIcon from '@mui/icons-material/AutoGraph'
import PageHeader from '../components/common/PageHeader'
import PeriodSelector from '../components/report/PeriodSelector'
import ReportPreview from '../components/report/ReportPreview'
import ReportEditor from '../components/report/ReportEditor'
import { workpointsApi } from '../api/workpoints'
import { reportsApi } from '../api/reports'
import { useProject } from '../store/ProjectContext'
import type { Workpoint, WeeklyReport, MonthlyReport } from '../types'
import { formatDate, today } from '../utils/dateUtils'

const ReportPage: React.FC = () => {
  const { currentProject, projectKey } = useProject()
  const [periodType, setPeriodType] = useState<'weekly' | 'monthly'>('weekly')
  const [dateValue, setDateValue] = useState(today())
  const [workpointId, setWorkpointId] = useState('')
  const [workpoints, setWorkpoints] = useState<Workpoint[]>([])
  const [reportList, setReportList] = useState<any[]>([])
  const [selectedReport, setSelectedReport] = useState<any>(null)
  const [snackbar, setSnackbar] = useState<{ open: boolean; msg: string; severity: 'success' | 'error' }>({ open: false, msg: '', severity: 'success' })

  useEffect(() => {
    workpointsApi.list(undefined, currentProject?.id).then((res) => {
      const wps = res.data || []
      setWorkpoints(wps)
      if (wps.length > 0) setWorkpointId(wps[0].id)
      else setWorkpointId('')
    })
  }, [currentProject?.id, projectKey])

  const loadReports = useCallback(async () => {
    if (!workpointId) return
    const res = periodType === 'weekly'
      ? await reportsApi.listWeekly(workpointId, currentProject?.id)
      : await reportsApi.listMonthly(workpointId, currentProject?.id)
    setReportList(res.data || [])
  }, [workpointId, periodType, currentProject?.id])

  useEffect(() => { loadReports() }, [loadReports])

  const handleGenerate = async () => {
    if (!workpointId || !dateValue) return
    try {
      const res = periodType === 'weekly'
        ? await reportsApi.generateWeekly(dateValue, workpointId)
        : await reportsApi.generateMonthly(dateValue.slice(0, 7), workpointId)
      setSelectedReport(res.data)
      loadReports()
      setSnackbar({ open: true, msg: `${periodType === 'weekly' ? '周报' : '月报'}草稿已生成`, severity: 'success' })
    } catch (err: any) {
      console.error('生成失败:', err)
      const msg = err?.message || '生成失败，请稍后重试'
      setSnackbar({ open: true, msg, severity: 'error' })
    }
  }

  return (
    <Box>
      <PageHeader title="周报月报" subtitle={currentProject ? `${currentProject.name} — 自动汇总生成施工周报与月报` : '自动汇总生成施工周报与月报'} />
      <PeriodSelector
        periodType={periodType}
        onPeriodTypeChange={setPeriodType}
        dateValue={dateValue}
        onDateChange={setDateValue}
        workpointId={workpointId}
        onWorkpointChange={setWorkpointId}
        workpoints={workpoints}
      />
      <Box sx={{ mb: 2 }}>
        <Button variant="contained" color="primary" startIcon={<AutoGraphIcon />} onClick={handleGenerate}>
          生成{periodType === 'weekly' ? '周报' : '月报'}草稿
        </Button>
      </Box>
      <Grid container spacing={2}>
        <Grid item xs={12} md={4}>
          <Card sx={{ bgcolor: '#FFFFFF' }}>
            <CardContent>
              <Typography variant="subtitle2" sx={{ color: '#5A6675', mb: 1 }}>历史报表</Typography>
              <List dense>
                {reportList.map((r) => (
                  <ListItem key={r.id} button onClick={() => setSelectedReport(r)} selected={selectedReport?.id === r.id}>
                    <ListItemText
                      primary={periodType === 'weekly' ? `${r.week_start} ~ ${r.week_end}` : r.month}
                      secondary={r.status === 'submitted' ? '已提交' : '草稿'}
                      primaryTypographyProps={{ color: '#1F2933', fontSize: 13 }}
                      secondaryTypographyProps={{ color: '#5A6675', fontSize: 11 }}
                    />
                  </ListItem>
                ))}
                {reportList.length === 0 && <ListItem><ListItemText primary="暂无报表" primaryTypographyProps={{ color: '#5A6675', fontSize: 13 }} /></ListItem>}
              </List>
            </CardContent>
          </Card>
        </Grid>
        <Grid item xs={12} md={8}>
          {selectedReport ? (
            <ReportEditor report={selectedReport} type={periodType} onSaved={loadReports} />
          ) : (
            <ReportPreview report={null} type={periodType} />
          )}
        </Grid>
      </Grid>

      {/* 生成结果反馈 */}
      <Snackbar
        open={snackbar.open}
        autoHideDuration={3500}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}
        onClose={() => setSnackbar((s) => ({ ...s, open: false }))}
      >
        <Alert severity={snackbar.severity} variant="filled" sx={{ width: '100%' }} onClose={() => setSnackbar((s) => ({ ...s, open: false }))}>
          {snackbar.msg}
        </Alert>
      </Snackbar>
    </Box>
  )
}

export default ReportPage
