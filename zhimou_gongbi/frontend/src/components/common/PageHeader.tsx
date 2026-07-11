/** PageHeader — 页面标题栏 */
import React from 'react'
import { Box, Typography, Breadcrumbs, Link } from '@mui/material'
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
          {breadcrumbs.map((bc, i) => (
            <Link
              key={i}
              href={bc.href}
              sx={{
                color: i === breadcrumbs.length - 1 ? '#1F2933' : '#5A6675',
                textDecoration: 'none',
                fontSize: 13,
              }}
            >
              {bc.label}
            </Link>
          ))}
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
