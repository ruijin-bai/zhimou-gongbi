/** KpiCard — KPI 卡片 */
import React from 'react'
import { Card, CardContent, Typography, Box } from '@mui/material'
import TrendingUpIcon from '@mui/icons-material/TrendingUp'
import TrendingDownIcon from '@mui/icons-material/TrendingDown'

interface KpiCardProps {
  title: string
  value: string | number
  unit?: string
  icon?: React.ReactNode
  color?: string
  trend?: number
  subtitle?: string
}

const KpiCard: React.FC<KpiCardProps> = ({
  title,
  value,
  unit = '',
  icon,
  color = '#1565A0',
  trend,
  subtitle,
}) => {
  return (
    <Card sx={{ height: '100%', position: 'relative', overflow: 'visible' }}>
      <CardContent>
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', mb: 2 }}>
          <Typography variant="body2" sx={{ color: '#5A6675' }}>{title}</Typography>
          {icon && (
            <Box sx={{ color, opacity: 0.8 }}>
              {icon}
            </Box>
          )}
        </Box>
        <Typography variant="h3" sx={{ color, fontWeight: 700, mb: 0.5 }}>
          {value}
          <Typography component="span" variant="body2" sx={{ ml: 0.5, color: '#5A6675' }}>{unit}</Typography>
        </Typography>
        {subtitle && (
          <Typography variant="body2" sx={{ color: '#5A6675' }}>{subtitle}</Typography>
        )}
        {trend !== undefined && (
          <Box sx={{ display: 'flex', alignItems: 'center', mt: 1 }}>
            {trend >= 0 ? (
              <TrendingUpIcon sx={{ color: '#2E7D5B', fontSize: 16, mr: 0.5 }} />
            ) : (
              <TrendingDownIcon sx={{ color: '#C0392B', fontSize: 16, mr: 0.5 }} />
            )}
            <Typography variant="body2" sx={{ color: trend >= 0 ? '#2E7D5B' : '#C0392B' }}>
              {Math.abs(trend)}%
            </Typography>
          </Box>
        )}
      </CardContent>
      <Box sx={{ position: 'absolute', top: 0, left: 0, width: 4, height: '100%', bgcolor: color, borderRadius: '4px 0 0 4px' }} />
    </Card>
  )
}

export default KpiCard
