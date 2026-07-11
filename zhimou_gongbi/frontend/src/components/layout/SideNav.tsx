/**
 * SideNav — 左侧导航（按角色显示）
 */
import React from 'react'
import { Drawer, List, ListItemButton, ListItemIcon, ListItemText, Toolbar, Box } from '@mui/material'
import DashboardIcon from '@mui/icons-material/Dashboard'
import ImageIcon from '@mui/icons-material/Image'
import ImageSearchIcon from '@mui/icons-material/ImageSearch'
import DescriptionIcon from '@mui/icons-material/Description'
import AssessmentIcon from '@mui/icons-material/Assessment'
import BusinessIcon from '@mui/icons-material/Business'
import SettingsIcon from '@mui/icons-material/Settings'
import FolderIcon from '@mui/icons-material/Folder'
import { useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../../hooks/useAuth'
import { NAV_ITEMS } from '../../utils/constants'

const iconMap: Record<string, React.ReactNode> = {
  dashboard: <DashboardIcon />,
  image: <ImageIcon />,
  ai: <ImageSearchIcon />,
  dailyLog: <DescriptionIcon />,
  report: <AssessmentIcon />,
  workpoint: <BusinessIcon />,
  project: <FolderIcon />,
  settings: <SettingsIcon />,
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

  const visibleItems = NAV_ITEMS.filter((item) => user && item.roles.includes(user.role))

  const drawerContent = (
    <Box sx={{ bgcolor: '#FFFFFF', height: '100%' }}>
      <Toolbar />
      <List sx={{ pt: 2 }}>
        {visibleItems.map((item) => (
          <ListItemButton
            key={item.path}
            selected={location.pathname.startsWith(item.path)}
            onClick={() => {
              navigate(item.path)
              onClose()
            }}
            sx={{
              mx: 1,
              mb: 0.5,
              borderRadius: 1,
              '&.Mui-selected': {
                bgcolor: 'rgba(21,101,160,0.12)',
                borderLeft: '3px solid #1565A0',
                '& .MuiListItemIcon-root': { color: '#1565A0' },
                '& .MuiListItemText-primary': { color: '#1565A0', fontWeight: 600 },
              },
              '&:hover': { bgcolor: 'rgba(21,101,160,0.08)' },
            }}
          >
            <ListItemIcon sx={{ color: '#5A6675', minWidth: 40 }}>{iconMap[item.icon]}</ListItemIcon>
            <ListItemText primary={item.label} sx={{ color: '#1F2933' }} />
          </ListItemButton>
        ))}
      </List>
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
          '& .MuiDrawer-paper': { width, boxSizing: 'border-box', bgcolor: '#FFFFFF' },
        }}
        open
      >
        {drawerContent}
      </Drawer>
    </>
  )
}

export default SideNav
