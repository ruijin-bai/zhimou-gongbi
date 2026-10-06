import React from 'react'
import { WorkbenchIcon } from '../home/WorkbenchIcon'
import { Box, Drawer, ListItemButton, ListItemIcon, ListItemText, Toolbar, Typography } from '@mui/material'
import DashboardIcon from '@mui/icons-material/HomeRounded'
import ImageIcon from '@mui/icons-material/PhotoCameraOutlined'
import ImageSearchIcon from '@mui/icons-material/ImageSearch'
import DescriptionIcon from '@mui/icons-material/DescriptionOutlined'
import AssessmentIcon from '@mui/icons-material/Assessment'
import TimelineIcon from '@mui/icons-material/BarChartOutlined'
import BusinessIcon from '@mui/icons-material/Business'
import SettingsIcon from '@mui/icons-material/Settings'
import FolderIcon from '@mui/icons-material/FolderOutlined'
import PaidIcon from '@mui/icons-material/Paid'
import WarningAmberOutlinedIcon from '@mui/icons-material/WarningAmberOutlined'
import FactCheckOutlinedIcon from '@mui/icons-material/VerifiedUserOutlined'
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
const GROUP_ORDER: NavGroupKey[] = ['daily', 'analysis', 'admin']

/** 选中样式：左侧指示条 + 浅蓝底。不引入渐变/发光等与工程台账气质不符的效果 */
const itemSx = {
  mx: 1.5, mb: 0.25, borderRadius: 1.25, minHeight: 38, py: 0.5,
  borderLeft: '3px solid transparent',
  transition: 'background-color .12s, border-color .12s',
  '&.Mui-selected': {
    bgcolor: 'rgba(50,154,207,0.2)',
    borderLeftColor: '#38c1e4',
    '& .MuiListItemIcon-root': { color: '#e6f7ff' },
    '& .MuiListItemText-primary': { color: '#e6f7ff', fontWeight: 700 },
  },
  '&:hover': { bgcolor: 'rgba(87,162,197,0.14)' },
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

  const isVisible = (item: NavItem): boolean => !!user && item.roles.includes(user.role) &&
    (item.path !== '/project-control/route' || hasRegisteredRoute(currentProject))

  /** 分组下直接展示可用入口，保持角色过滤与离开保护。 */
  const renderItems = (items: NavItem[], depth: number): React.ReactNode =>
    items.filter(item => isVisible(item) && item.path !== '/settings/project').map((item) => {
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
          <ListItemIcon sx={{ color: '#d8eaf5', minWidth: 32 }}>{iconMap[item.icon]}</ListItemIcon>
          <ListItemText
            primary={item.label}
            primaryTypographyProps={{ fontSize: 13.5, color: '#e6f0f7', fontWeight: 500 }}
          />
        </ListItemButton>
      )
    })

  const drawerContent = (
    <Box sx={{ background: 'linear-gradient(105deg,#0b2d46,#103650)', height: '100%', overflowY: 'auto', overflowX: 'hidden' }}>
      <Toolbar sx={{ minHeight: '98px !important', display: 'flex', alignItems: 'center', borderBottom: '1px solid #28475d' }}><Box component="img" src="/assets/workbench-eye.png" alt="" sx={{ width: 46, height: 52, objectFit: 'contain', transform: 'scale(1.6)', mr: 1.5 }}/><Box><Typography sx={{ fontWeight: 700, color: '#e6f7ff', fontSize: 22 }}>智眸·工笔</Typography><Typography variant="caption" sx={{ color: '#a7c4d8' }}>施工智能协同平台</Typography></Box></Toolbar>
      <Box sx={{ py: 0 }}>
        {[
          { path: '/dashboard', label: '智能工作台', hint: '报告成果 · 自动任务 · 待办协同', icon: 'dashboard' },
          { path: '/images', label: '现场感知', hint: '移动采集 · 影像理解 · 现场记录', icon: 'image' },
          { path: '/daily-logs', label: '智能报告', hint: '日报记录 · 周报汇总与交付', icon: 'dailyLog' },
          { path: '/issues', label: '安质研判', hint: '现场问题 · 核查与处置', icon: 'review' },
          { path: '/project-control/plan', label: '进度洞察', hint: 'P6关联 · 实绩对照', icon: 'p6' },
          { path: '/project-control/ledger', label: '工程证据库', hint: '施工台账 · 来源溯查', icon: 'project' },
        ].filter(entry => NAV_ITEMS.some(item => item.path === entry.path && isVisible(item))).map(entry => (
          <ListItemButton key={entry.path} sx={{ ...itemSx, mx: 0, borderRadius: 0, py: 1.1, px: 3, mb: 0, minHeight: 86 }} selected={location.pathname === entry.path} onClick={() => requestNavigation(() => { navigate(entry.path); onClose() })}>
            <ListItemIcon sx={{ color: '#d8eaf5', minWidth: 46, '& svg': { width: 29, height: 29 } }}><WorkbenchIcon name={entry.icon === 'dashboard' ? 'home' : entry.icon === 'image' ? 'camera' : entry.icon === 'dailyLog' ? 'report' : entry.icon === 'review' ? 'shield' : entry.icon === 'p6' ? 'progress' : 'folder'}/></ListItemIcon>
            <ListItemText primary={entry.label} secondary={entry.hint} primaryTypographyProps={{ fontWeight: 650, fontSize: 18, color: '#eef7fc', fontFamily: 'Gongbi Sans, Microsoft YaHei, sans-serif' }} secondaryTypographyProps={{ fontSize: 12, whiteSpace: 'nowrap', letterSpacing: '-0.2px', color: '#b8cfe3', fontFamily: 'Gongbi Sans, Microsoft YaHei, sans-serif', mt: .6 }} />
          </ListItemButton>
        ))}
      </Box>
      <Box sx={{ borderTop: '1px solid #28475d', color: '#afc6d6', mx: 2.5, mt: 16, pt: 1.5 }}>
        {NAV_ITEMS.some(item => isVisible(item) && item.children?.some(child => child.path === '/settings/project' && isVisible(child))) && <ListItemButton
          selected={location.pathname.startsWith('/settings/')}
          aria-label="配置中心"
          aria-current={location.pathname.startsWith('/settings/') ? 'page' : undefined}
          onClick={() => requestNavigation(() => { navigate('/settings/project'); onClose() })}
          sx={{ ...itemSx, mx: 0, borderRadius: 1, px: .5, py: 1, minHeight: 48 }}
        >
          <ListItemIcon sx={{ color: '#e6f4ff', minWidth: 49 }}><WorkbenchIcon name="settings" style={{ width: 29, height: 29 }}/></ListItemIcon>
          <ListItemText primary="配置中心" primaryTypographyProps={{ fontSize: 18, color: '#e6f4ff', fontFamily: 'Gongbi Sans, Microsoft YaHei, sans-serif' }}/>
        </ListItemButton>}
      <Box component="details" sx={{ mt: 1 }}>
        <Typography component="summary" sx={{ cursor: 'pointer', px: 1, py: 1, fontSize: 12, color: '#afc6d6' }}>更多功能</Typography>
      {GROUP_ORDER.map((groupKey) => {
        const items = NAV_ITEMS.filter((item) => item.group === groupKey && isVisible(item) && !['/dashboard', '/images', '/daily-logs', '/issues', '/project-control/plan', '/project-control/ledger', '/settings/project'].includes(item.path))
        if (items.length === 0) return null
        return (
          <Box key={groupKey} sx={{ mt: 1.5 }}>
            <Typography sx={{
              px: 2.5, mb: 0.5, fontSize: 10.5, fontWeight: 700,
              color: '#9AA5B1', letterSpacing: 0.6,
            }}>
              {NAV_GROUP_LABELS[groupKey]}
            </Typography>
            {renderItems(items, 0)}
          </Box>
        )
      })}
      </Box>
      </Box>
      <Box sx={{ px: 3, py: 3, color: '#7fa2bb', fontSize: 11, lineHeight: 1.9 }}>让真实的现场，变成更好的工程</Box>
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
          '& .MuiDrawer-paper': { width, boxSizing: 'border-box', bgcolor: '#102f48', borderRight: '1px solid #28475d' },
        }}
        open
      >
        {drawerContent}
      </Drawer>
    </>
  )
}

export default SideNav
