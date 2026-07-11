/**
 * @deprecated WorkpointCard — 工点信息卡片（已废弃）
 * 方案 A 后工点管理由 WorkpointTree + WorkpointDetail 承载。
 * 本文件仅保留以避免误删，已无任何引用，请勿在新代码中使用。
 */
import React from 'react'
import { Card, CardContent, Typography, Box, Chip, Button } from '@mui/material'
import LocationOnIcon from '@mui/icons-material/LocationOn'
import PersonIcon from '@mui/icons-material/Person'
import type { Workpoint } from '../../types'

interface Props {
  workpoint: Workpoint
  onManage?: (wp: Workpoint) => void
}

const STATUS_LABELS: Record<string, string> = { active: '在建', completed: '完工', suspended: '暂停' }
const STATUS_COLORS: Record<string, string> = { active: '#2E7D5B', completed: '#5A6675', suspended: '#E0A100' }

const WorkpointCard: React.FC<Props> = ({ workpoint, onManage }) => {
  return (
    <Card sx={{ height: '100%' }}>
      <CardContent>
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', mb: 1 }}>
          <Typography variant="h6" sx={{ color: '#1F2933', fontWeight: 600, flex: 1 }}>{workpoint.name}</Typography>
          <Chip
            label={STATUS_LABELS[workpoint.status] || workpoint.status}
            size="small"
            sx={{ bgcolor: `${STATUS_COLORS[workpoint.status]}20`, color: STATUS_COLORS[workpoint.status] }}
          />
        </Box>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, mb: 0.5 }}>
          <LocationOnIcon sx={{ fontSize: 16, color: '#5A6675' }} />
          <Typography variant="body2" sx={{ color: '#5A6675' }}>{workpoint.location || '未设置'}</Typography>
        </Box>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, mb: 1 }}>
          <PersonIcon sx={{ fontSize: 16, color: '#5A6675' }} />
          <Typography variant="body2" sx={{ color: '#5A6675' }}>负责人: {workpoint.manager || '未指定'}</Typography>
        </Box>
        {workpoint.description && (
          <Typography variant="body2" sx={{ color: '#5A6675', mb: 1 }}>{workpoint.description}</Typography>
        )}
        {onManage && (
          <Button size="small" variant="outlined" onClick={() => onManage(workpoint)} sx={{ mt: 1 }}>
            管理部位
          </Button>
        )}
      </CardContent>
    </Card>
  )
}

export default WorkpointCard
