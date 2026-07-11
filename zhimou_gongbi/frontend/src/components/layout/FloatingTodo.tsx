/**
 * FloatingTodo — 悬浮待办面板
 */
import React from 'react'
import { Fab, Badge, Popover, Card, CardContent, Typography, List, ListItem, ListItemText, Box } from '@mui/material'
import AssignmentIcon from '@mui/icons-material/Assignment'
import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { dashboardApi } from '../../api/dashboard'
import type { KpiData } from '../../types'

const FloatingTodo: React.FC = () => {
  const [anchorEl, setAnchorEl] = useState<HTMLButtonElement | null>(null)
  const [kpi, setKpi] = useState<KpiData | null>(null)
  const navigate = useNavigate()

  useEffect(() => {
    dashboardApi.getKpi().then((res) => setKpi(res.data)).catch(() => {})
  }, [])

  const pendingCount = (kpi?.pending_review_count || 0) + (kpi?.pending_issues || 0)

  return (
    <>
      <Fab
        color="primary"
        sx={{ position: 'fixed', bottom: 24, right: 24, bgcolor: '#1565A0' }}
        onClick={(e) => setAnchorEl(e.currentTarget)}
      >
        <Badge badgeContent={pendingCount} color="error">
          <AssignmentIcon />
        </Badge>
      </Fab>
      <Popover
        open={!!anchorEl}
        anchorEl={anchorEl}
        onClose={() => setAnchorEl(null)}
        anchorOrigin={{ vertical: 'top', horizontal: 'right' }}
        transformOrigin={{ vertical: 'bottom', horizontal: 'right' }}
      >
        <Card sx={{ width: 300, bgcolor: '#FFFFFF' }}>
          <CardContent>
            <Typography variant="h6" sx={{ mb: 2, color: '#1F2933' }}>今日待办</Typography>
            <List>
              <ListItem button onClick={() => { navigate('/daily-logs?status=pending_review'); setAnchorEl(null) }}>
                <ListItemText
                  primary={`待复核日报：${kpi?.pending_review_count || 0} 条`}
                  primaryTypographyProps={{ color: '#1F2933', fontSize: 14 }}
                />
              </ListItem>
              <ListItem button onClick={() => { navigate('/dashboard'); setAnchorEl(null) }}>
                <ListItemText
                  primary={`待处理问题：${kpi?.pending_issues || 0} 个`}
                  primaryTypographyProps={{ color: '#1F2933', fontSize: 14 }}
                />
              </ListItem>
              <ListItem>
                <ListItemText
                  primary={`今日提交率：${kpi?.today_submission_rate || 0}%`}
                  primaryTypographyProps={{ color: '#5A6675', fontSize: 14 }}
                />
              </ListItem>
            </List>
          </CardContent>
        </Card>
      </Popover>
    </>
  )
}

export default FloatingTodo
