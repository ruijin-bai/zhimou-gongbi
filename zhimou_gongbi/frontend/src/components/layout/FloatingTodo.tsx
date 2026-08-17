/**
 * FloatingTodo — 悬浮待办面板（可拖动）
 */
import React, { useState, useEffect, useCallback, useRef } from 'react'
import { Fab, Badge, Popover, Card, CardContent, Typography, List, ListItem, ListItemText } from '@mui/material'
import AssignmentIcon from '@mui/icons-material/Assignment'
import { useNavigate } from 'react-router-dom'
import { dashboardApi } from '../../api/dashboard'
import { useProject } from '../../store/ProjectContext'
import type { KpiData } from '../../types'

const INITIAL_POS = { x: window.innerWidth - 80, y: window.innerHeight - 80 }

const FloatingTodo: React.FC = () => {
  const [anchorEl, setAnchorEl] = useState<HTMLButtonElement | null>(null)
  const [kpi, setKpi] = useState<KpiData | null>(null)
  const [pos, setPos] = useState(INITIAL_POS)
  const dragging = useRef(false)
  const offset = useRef({ x: 0, y: 0 })
  const moved = useRef(false)
  const navigate = useNavigate()
  const { currentProject } = useProject()

  useEffect(() => {
    dashboardApi.getKpi(currentProject?.id).then((res) => setKpi(res.data)).catch(() => {})
  }, [currentProject?.id])

  const pendingCount = (kpi?.pending_review_count || 0) + (kpi?.pending_issues || 0)

  /* ── 拖动 ── */
  const onPointerDown = useCallback((e: React.PointerEvent) => {
    dragging.current = true
    moved.current = false
    offset.current = { x: e.clientX - pos.x, y: e.clientY - pos.y }
    e.currentTarget.setPointerCapture(e.pointerId)
  }, [pos])

  const onPointerMove = useCallback((e: React.PointerEvent) => {
    if (!dragging.current) return
    const dx = Math.abs(e.clientX - pos.x - offset.current.x)
    const dy = Math.abs(e.clientY - pos.y - offset.current.y)
    if (dx > 3 || dy > 3) moved.current = true
    setPos({ x: e.clientX - offset.current.x, y: e.clientY - offset.current.y })
  }, [pos])

  const onPointerUp = useCallback(() => {
    dragging.current = false
  }, [])

  const handleClick = useCallback((e: React.MouseEvent) => {
    if (moved.current) return
    setAnchorEl(e.currentTarget as HTMLButtonElement)
  }, [])

  return (
    <>
      <Fab
        color="primary"
        sx={{
          position: 'fixed', left: pos.x, top: pos.y, bgcolor: '#1565A0',
          transition: 'box-shadow 0.2s', touchAction: 'none', cursor: 'grab',
          '&:active': { cursor: 'grabbing' },
        }}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onClick={handleClick}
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
              <ListItem button onClick={() => { navigate('/records?tab=daily&status=pending_review'); setAnchorEl(null) }}>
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
