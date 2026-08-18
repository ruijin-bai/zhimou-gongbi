/**
 * SideNav — 左侧导航（按角色显示，支持可展开父级菜单）
 */
import React, { useState } from 'react'
import { Drawer, List, ListItemButton, ListItemIcon, ListItemText, Toolbar, Box, Collapse } from '@mui/material'
import DashboardIcon from '@mui/icons-material/Dashboard'
import ImageIcon from '@mui/icons-material/Image'
import ImageSearchIcon from '@mui/icons-material/ImageSearch'
import DescriptionIcon from '@mui/icons-material/Description'
import AssessmentIcon from '@mui/icons-material/Assessment'
import BusinessIcon from '@mui/icons-material/Business'
import SettingsIcon from '@mui/icons-material/Settings'
import FolderIcon from '@mui/icons-material/Folder'
import PaidIcon from '@mui/icons-material/Paid'
import WarningAmberOutlinedIcon from '@mui/icons-material/WarningAmberOutlined'
import ExpandLess from '@mui/icons-material/ExpandLess'
import ExpandMore from '@mui/icons-material/ExpandMore'
import { useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../../hooks/useAuth'
import { useUIContext } from '../../store/UIContext'
import { NAV_ITEMS } from '../../utils/constants'
import type { NavItem } from '../../utils/constants'

const iconMap: Record<string, React.ReactNode> = {
  dashboard: <DashboardIcon />,
  image: <ImageIcon />,
  ai: <ImageSearchIcon />,
  dailyLog: <DescriptionIcon />,
  report: <AssessmentIcon />,
  workpoint: <BusinessIcon />,
  outputValue: <PaidIcon />,
  warning: <WarningAmberOutlinedIcon />,
  project: <FolderIcon />,
  settings: <SettingsIcon />,
  analytics: <AssessmentIcon />,
}

/** 选中样式（保持现有明亮工程台账风格，不引入渐变/玻璃/发光等 AI 感元素） */
const selectedSx = {
  '&.Mui-selected': {
    bgcolor: 'rgba(21,101,160,0.12)',
    borderLeft: '3px solid #1565A0',
    '& .MuiListItemIcon-root': { color: '#1565A0' },
    '& .MuiListItemText-primary': { color: '#1565A0', fontWeight: 600 },
  },
  '&:hover': { bgcolor: 'rgba(21,101,160,0.08)' },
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
  const { requestNavigation } = useUIContext()

  // 初始展开：当前路径命中某父级或其子项时默认展开
  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>(() => {
    const init: Record<string, boolean> = {}
    NAV_ITEMS.forEach((item) => {
      if (item.children && item.children.length > 0) {
        init[item.path] =
          location.pathname.startsWith(item.path) ||
          item.children.some((c) => location.pathname.startsWith(c.path))
      }
    })
    return init
  })

  const isVisible = (item: NavItem): boolean => !!user && item.roles.includes(user.role)

  /** 递归渲染导航项；depth=0 为一级，>0 为子项（缩进显示） */
  const renderItems = (items: NavItem[], depth: number): React.ReactNode => {
    return items.filter(isVisible).map((item) => {
      // 父级（含子菜单）
      if (item.children && item.children.length > 0) {
        const visibleChildren = item.children.filter(isVisible)
        if (visibleChildren.length === 0) return null

        const expanded = openGroups[item.path] ?? false
        const parentSelected =
          location.pathname.startsWith(item.path) ||
          visibleChildren.some((c) => location.pathname.startsWith(c.path))

        return (
          <React.Fragment key={item.path}>
            <ListItemButton
              selected={parentSelected}
              onClick={() => {
                setOpenGroups((prev) => ({ ...prev, [item.path]: !prev[item.path] }))
              }}
              sx={{ mx: 1, mb: 0.5, borderRadius: 1, ...selectedSx }}
            >
              <ListItemIcon sx={{ color: '#5A6675', minWidth: 40 }}>{iconMap[item.icon]}</ListItemIcon>
              <ListItemText primary={item.label} sx={{ color: '#1F2933' }} />
              {expanded ? <ExpandLess sx={{ color: '#5A6675' }} /> : <ExpandMore sx={{ color: '#5A6675' }} />}
            </ListItemButton>
            <Collapse in={expanded} timeout="auto" unmountOnExit>
              <List component="div" disablePadding>
                {renderItems(visibleChildren, depth + 1)}
              </List>
            </Collapse>
          </React.Fragment>
        )
      }

      // 叶子项
      return (
        <ListItemButton
          key={item.path}
          selected={location.pathname.startsWith(item.path)}
          onClick={() => {
            requestNavigation(() => {
              navigate(item.path)
              onClose()
            })
          }}
          sx={{ mx: 1, mb: 0.5, borderRadius: 1, pl: depth > 0 ? 4 : 2, ...selectedSx }}
        >
          <ListItemIcon sx={{ color: '#5A6675', minWidth: 40 }}>{iconMap[item.icon]}</ListItemIcon>
          <ListItemText primary={item.label} sx={{ color: '#1F2933' }} />
        </ListItemButton>
      )
    })
  }

  const drawerContent = (
    <Box sx={{ bgcolor: '#FFFFFF', height: '100%' }}>
      <Toolbar />
      <List sx={{ pt: 2 }}>{renderItems(NAV_ITEMS, 0)}</List>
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
