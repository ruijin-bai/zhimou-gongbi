import React from 'react'
import { Box, Drawer, ListItemButton, ListItemIcon, ListItemText, Toolbar, Typography } from '@mui/material'
import DashboardIcon from '@mui/icons-material/Dashboard'
import ImageIcon from '@mui/icons-material/Image'
import ImageSearchIcon from '@mui/icons-material/ImageSearch'
import DescriptionIcon from '@mui/icons-material/Description'
import AssessmentIcon from '@mui/icons-material/Assessment'
import TimelineIcon from '@mui/icons-material/Timeline'
import BusinessIcon from '@mui/icons-material/Business'
import SettingsIcon from '@mui/icons-material/Settings'
import FolderIcon from '@mui/icons-material/Folder'
import PaidIcon from '@mui/icons-material/Paid'
import WarningAmberOutlinedIcon from '@mui/icons-material/WarningAmberOutlined'
import FactCheckOutlinedIcon from '@mui/icons-material/FactCheckOutlined'
import { useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../../hooks/useAuth'
import { useUIContext } from '../../store/UIContext'
import { useProject } from '../../store/ProjectContext'
import { hasRegisteredRoute } from '../../utils/projectRoutes'
import { NAV_ITEMS, NAV_GROUP_LABELS } from '../../utils/constants'
import type { NavGroupKey, NavItem } from '../../utils/constants'

const iconMap: Record<string, React.ReactNode> = {
  dashboard: <DashboardIcon sx={{ fontSize: 19 }} />,
  image: <ImageIcon sx={{ fontSize: 19 }} />,
  ai: <ImageSearchIcon sx={{ fontSize: 19 }} />,
  dailyLog: <DescriptionIcon sx={{ fontSize: 19 }} />,
  report: <AssessmentIcon sx={{ fontSize: 19 }} />,
  workpoint: <BusinessIcon sx={{ fontSize: 19 }} />,
  outputValue: <PaidIcon sx={{ fontSize: 19 }} />,
  warning: <WarningAmberOutlinedIcon sx={{ fontSize: 19 }} />,
  project: <FolderIcon sx={{ fontSize: 19 }} />,
  settings: <SettingsIcon sx={{ fontSize: 19 }} />,
  analytics: <AssessmentIcon sx={{ fontSize: 19 }} />,
  p6: <TimelineIcon sx={{ fontSize: 19 }} />,
  review: <FactCheckOutlinedIcon sx={{ fontSize: 19 }} />,
}

/** 分组显示顺序 */
const GROUP_ORDER: NavGroupKey[] = ['home', 'daily', 'analysis', 'admin', 'legacy']

/** 选中样式：左侧指示条 + 浅蓝底。不引入渐变/发光等与工程台账气质不符的效果 */
const itemSx = {
  mx: 1.5, mb: 0.25, borderRadius: 1.25, minHeight: 38, py: 0.5,
  borderLeft: '3px solid transparent',
  transition: 'background-color .12s, border-color .12s',
  '&.Mui-selected': {
    bgcolor: 'rgba(21,101,160,0.08)',
    borderLeftColor: '#1565A0',
    '& .MuiListItemIcon-root': { color: '#1565A0' },
    '& .MuiListItemText-primary': { color: '#1565A0', fontWeight: 700 },
  },
  '&:hover': { bgcolor: 'rgba(21,101,160,0.05)' },
}

interface SideNavProps {
  mobileOpen: boolean
  onClose: () => void
  width: number
}

const SideNav: React.FC<SideNavProps> = ({ mobileOpen, onClose, width }) => {
  const location = useLocation()
  const navigate = useNavigate()
  const { user } = useAuth()
  const { currentProject } = useProject()
  const { requestNavigation } = useUIContext()
  const [legacyOpen, setLegacyOpen] = React.useState(() => NAV_ITEMS.some((i) => i.group === 'legacy' && location.pathname.startsWith(i.path)))

  const isVisible = (item: NavItem): boolean => !!user && item.roles.includes(user.role) &&
    (item.path !== '/project-control/route' || hasRegisteredRoute(currentProject))

  /** 分组下直接展示可用入口，保持角色过滤与离开保护。 */
  const renderItems = (items: NavItem[], depth: number): React.ReactNode =>
    items.filter(isVisible).map((item) => {
      if (item.children?.length) return <React.Fragment key={item.path}>{renderItems(item.children, depth)}</React.Fragment>

      return (
        <ListItemButton
          key={item.path}
          selected={location.pathname === item.path || location.pathname.startsWith(`${item.path}/`)}
          onClick={() => {
            requestNavigation(() => {
              navigate(item.path)
              onClose()
            })
          }}
          sx={{ ...itemSx, pl: depth > 0 ? 4.5 : undefined }}
        >
          <ListItemIcon sx={{ color: '#5A6675', minWidth: 32 }}>{iconMap[item.icon]}</ListItemIcon>
          <ListItemText
            primary={item.label}
            primaryTypographyProps={{ fontSize: 13.5, color: '#1F2933', fontWeight: 500 }}
          />
        </ListItemButton>
      )
    })

  const drawerContent = (
    <Box sx={{ bgcolor: '#FFFFFF', height: '100%', overflowY: 'auto', overflowX: 'hidden' }}>
      <Toolbar sx={{ minHeight: '64px !important', display: 'flex', alignItems: 'center', borderBottom: '1px solid #E2E8F0' }}><Box><Typography sx={{ fontWeight: 700, color: '#1565A0', fontSize: 18 }}>智眸·工笔</Typography><Typography variant="caption" color="text.secondary">现场闭环：采集·判断·处置·反馈</Typography></Box></Toolbar>
      {GROUP_ORDER.map((groupKey) => {
        const items = NAV_ITEMS.filter((item) => item.group === groupKey && isVisible(item))
        if (items.length === 0) return null
        return (
          <Box key={groupKey} sx={{ mt: 1.5 }}>
            <Typography
              onClick={groupKey === 'legacy' ? () => setLegacyOpen(!legacyOpen) : undefined}
              data-testid={groupKey === 'legacy' ? 'nav-legacy-toggle' : undefined}
              sx={{
                px: 2.5, mb: 0.5, fontSize: 10.5, fontWeight: 700,
                color: '#9AA5B1', letterSpacing: 0.6, cursor: groupKey === 'legacy' ? 'pointer' : 'default',
              }}>
              {NAV_GROUP_LABELS[groupKey]}{groupKey === 'legacy' ? (legacyOpen ? ' ▾' : ' ▸') : ''}
            </Typography>
            {(groupKey !== 'legacy' || legacyOpen) && renderItems(items, 0)}
          </Box>
        )
      })}
    </Box>
  )

  return (
    <>
      {/* 移动端 */}
      <Drawer
        variant="temporary"
        open={mobileOpen}
        onClose={onClose}
        ModalProps={{ keepMounted: true }}
        sx={{ display: { xs: 'block', md: 'none' }, '& .MuiDrawer-paper': { width, boxSizing: 'border-box' } }}
      >
        {drawerContent}
      </Drawer>
      {/* 桌面端 */}
      <Drawer
        variant="permanent"
        sx={{
          display: { xs: 'none', md: 'block' },
          '& .MuiDrawer-paper': { width, boxSizing: 'border-box', bgcolor: '#FFFFFF', borderRight: '1px solid #EDF1F5' },
        }}
        open
      >
        {drawerContent}
      </Drawer>
    </>
  )
}

export default SideNav
