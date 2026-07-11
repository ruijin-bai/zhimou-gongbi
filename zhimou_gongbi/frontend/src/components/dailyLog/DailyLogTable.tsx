/** DailyLogTable — 日报列表表格 + 状态Tab + 行操作 */
import React from 'react'
import { Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Paper, Tabs, Tab, Box, IconButton, Tooltip } from '@mui/material'
import EditIcon from '@mui/icons-material/Edit'
import VisibilityIcon from '@mui/icons-material/Visibility'
import CheckCircleIcon from '@mui/icons-material/CheckCircle'
import { useNavigate } from 'react-router-dom'
import type { DailyLog } from '../../types'
import StatusBadge from '../common/StatusBadge'
import { DAILY_LOG_STATUS_LABELS, DAILY_LOG_STATUS_COLORS, ROLE_LABELS } from '../../utils/constants'
import { formatDate } from '../../utils/dateUtils'

interface Props {
  logs: DailyLog[]
  statusFilter: string
  onStatusChange: (status: string) => void
}

const STATUS_TABS = [
  { value: '', label: '全部' },
  { value: 'draft', label: '草稿' },
  { value: 'pending_review', label: '待复核' },
  { value: 'submitted', label: '已提交' },
  { value: 'returned', label: '已退回' },
]

const DailyLogTable: React.FC<Props> = ({ logs, statusFilter, onStatusChange }) => {
  const navigate = useNavigate()

  return (
    <Box>
      <Tabs value={statusFilter} onChange={(_, v) => onStatusChange(v)} sx={{ mb: 2, borderBottom: '1px solid #E2E8F0' }}>
        {STATUS_TABS.map((tab) => (
          <Tab key={tab.value} value={tab.value} label={tab.label} sx={{ color: '#5A6675', '&.Mui-selected': { color: '#1565A0' } }} />
        ))}
      </Tabs>

      <TableContainer component={Paper} sx={{ bgcolor: '#FFFFFF' }}>
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell>日期</TableCell>
              <TableCell>施工部位</TableCell>
              <TableCell>工序</TableCell>
              <TableCell>状态</TableCell>
              <TableCell align="center">影像数</TableCell>
              <TableCell>提交时间</TableCell>
              <TableCell align="center">操作</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {logs.map((log) => (
              <TableRow key={log.id} hover>
                <TableCell sx={{ color: '#1F2933' }}>{formatDate(log.date)}</TableCell>
                <TableCell sx={{ color: '#5A6675', maxWidth: 150, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {log.construction_part || '-'}
                </TableCell>
                <TableCell sx={{ color: '#5A6675', maxWidth: 150, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {log.process || '-'}
                </TableCell>
                <TableCell>
                  <StatusBadge status={log.status} labels={DAILY_LOG_STATUS_LABELS} colors={DAILY_LOG_STATUS_COLORS} />
                </TableCell>
                <TableCell align="center" sx={{ color: '#1F2933' }}>{log.image_count}</TableCell>
                <TableCell sx={{ color: '#5A6675' }}>{log.submitted_at ? formatDate(log.submitted_at, 'YYYY-MM-DD HH:mm') : '-'}</TableCell>
                <TableCell align="center">
                  <Tooltip title={log.status === 'draft' || log.status === 'returned' ? '编辑' : '查看'}>
                    <IconButton size="small" onClick={() => navigate(`/daily-logs/${log.id}`)}>
                      {log.status === 'draft' || log.status === 'returned' ? <EditIcon fontSize="small" /> : <VisibilityIcon fontSize="small" />}
                    </IconButton>
                  </Tooltip>
                </TableCell>
              </TableRow>
            ))}
            {logs.length === 0 && (
              <TableRow>
                <TableCell colSpan={7} align="center" sx={{ color: '#5A6675', py: 4 }}>暂无数据</TableCell>
              </TableRow>
            )}
          </TableBody>
        </Table>
      </TableContainer>
    </Box>
  )
}

export default DailyLogTable
