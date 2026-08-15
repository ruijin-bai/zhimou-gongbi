/** PageHeader — 页面标题栏 */
import React from 'react'
import { Box, Typography, Breadcrumbs, Link } from '@mui/material'
import { Link as RouterLink } from 'react-router-dom'
import NavigateNextIcon from '@mui/icons-material/NavigateNext'

interface PageHeaderProps {
  title: string
  subtitle?: string
  breadcrumbs?: { label: string; href?: string }[]
  action?: React.ReactNode
}

const PageHeader: React.FC<PageHeaderProps> = ({ title, subtitle, breadcrumbs, action }) => {
  return (
    <Box sx={{ mb: 3 }}>
      {breadcrumbs && breadcrumbs.length > 0 && (
        <Breadcrumbs
          separator={<NavigateNextIcon fontSize="small" />}
          sx={{ mb: 1 }}
        >
          {breadcrumbs.map((bc, i) => {
            const isLast = i === breadcrumbs.length - 1
            const color = isLast ? '#1F2933' : '#5A6675'
            if (!bc.href || isLast) {
              return (
                <Typography key={i} sx={{ color, fontSize: 13, fontWeight: isLast ? 600 : 400 }}>
                  {bc.label}
                </Typography>
              )
            }
            return (
              <Link key={i} component={RouterLink} to={bc.href} underline="none" sx={{ color, fontSize: 13, cursor: 'pointer' }}>
                {bc.label}
              </Link>
            )
          })}
        </Breadcrumbs>
      )}
      <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <Box>
          <Typography variant="h4" sx={{ fontWeight: 700, color: '#1F2933' }}>{title}</Typography>
          {subtitle && (
            <Typography variant="body2" sx={{ color: '#5A6675', mt: 0.5 }}>{subtitle}</Typography>
          )}
        </Box>
        {action && <Box>{action}</Box>}
      </Box>
    </Box>
  )
}

export default PageHeader
