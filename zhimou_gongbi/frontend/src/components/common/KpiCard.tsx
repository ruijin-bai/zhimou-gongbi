/** KpiCard — KPI 卡片（数值滚动动画 + 色条 + 趋势） */
import React, { useEffect, useRef, useState } from 'react'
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

/** 数值滚动动画（easeOutCubic，800ms） */
function useCountUp(target: number, duration = 800): number {
  const [val, setVal] = useState(0)
  const rafRef = useRef(0)
  useEffect(() => {
    const start = performance.now()
    const from = 0
    const tick = (now: number) => {
      const t = Math.min((now - start) / duration, 1)
      const eased = 1 - Math.pow(1 - t, 3)
      setVal(from + (target - from) * eased)
      if (t < 1) rafRef.current = requestAnimationFrame(tick)
    }
    rafRef.current = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(rafRef.current)
  }, [target, duration])
  return val
}

function formatCountUp(v: number): string {
  if (Number.isInteger(v)) return String(Math.round(v))
  if (v >= 100) return String(Math.round(v))
  return v.toFixed(1)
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
  const numeric = typeof value === 'number' ? value : null
  const animated = useCountUp(numeric ?? 0)
  const display = numeric !== null ? formatCountUp(animated) : String(value)

  return (
    <Card sx={{ height: '100%', position: 'relative', overflow: 'visible', transition: 'transform 0.2s, box-shadow 0.2s', '&:hover': { transform: 'translateY(-2px)', boxShadow: '0 8px 24px rgba(31,41,51,0.1)' } }}>
      <CardContent>
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', mb: 2 }}>
          <Typography variant="body2" sx={{ color: '#5A6675', fontWeight: 600 }}>{title}</Typography>
          {icon && (
            <Box sx={{ color, opacity: 0.85, display: 'flex' }}>{icon}</Box>
          )}
        </Box>
        <Typography variant="h3" sx={{ color, fontWeight: 700, mb: 0.5 }}>
          {display}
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
