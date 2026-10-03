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
    <Box component="header" sx={{ mb: 2.5, pb: 2, borderBottom: '1px solid #DCE3EB' }}>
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
      <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 2, flexWrap: 'wrap' }}>
        <Box>
          <Typography component="h1" sx={{ fontSize: { xs: 21, md: 24 }, lineHeight: 1.35, letterSpacing: '-0.4px', fontWeight: 700, color: '#172B4D' }}>{title}</Typography>
          {subtitle && (
            <Typography variant="body2" sx={{ color: '#5A6675', mt: 0.75, lineHeight: 1.6, maxWidth: 760 }}>{subtitle}</Typography>
          )}
        </Box>
        {action && <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1 }}>{action}</Box>}
      </Box>
    </Box>
  )
}

export default PageHeader
