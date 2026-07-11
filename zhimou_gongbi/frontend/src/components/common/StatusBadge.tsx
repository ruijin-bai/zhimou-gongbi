/** StatusBadge — 状态标签 */
import React from 'react'
import { Chip } from '@mui/material'

interface StatusBadgeProps {
  status: string
  labels: Record<string, string>
  colors: Record<string, string>
  size?: 'small' | 'medium'
}

const StatusBadge: React.FC<StatusBadgeProps> = ({ status, labels, colors, size = 'small' }) => {
  const label = labels[status] || status
  const color = colors[status] || '#5A6675'

  return (
    <Chip
      label={label}
      size={size}
      sx={{
        bgcolor: `${color}20`,
        color: color,
        fontWeight: 600,
        border: `1px solid ${color}40`,
      }}
    />
  )
}

export default StatusBadge
