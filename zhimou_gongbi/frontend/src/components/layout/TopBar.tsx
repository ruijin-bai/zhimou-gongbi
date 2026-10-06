/**
 * TopBar — 顶栏（Logo + 项目选择 + 搜索 + 用户 + 退出）
 */
import React from 'react'
import { AppBar, Toolbar, IconButton, Typography, Box, Avatar, Menu, MenuItem, Button, Chip, Select, FormControl, SelectChangeEvent } from '@mui/material'
import MenuIcon from '@mui/icons-material/Menu'
import LogoutIcon from '@mui/icons-material/Logout'
import KeyboardArrowDownRounded from '@mui/icons-material/KeyboardArrowDownRounded'
import CalendarTodayOutlined from '@mui/icons-material/CalendarTodayOutlined'
import BusinessIcon from '@mui/icons-material/Business'
import { useNavigate, useLocation } from 'react-router-dom'
import { useAuth } from '../../hooks/useAuth'
import { useProject } from '../../store/ProjectContext'
import { ROLE_LABELS } from '../../utils/constants'
import { useUIContext } from '../../store/UIContext'
import { useCurrentDate } from '../../hooks/useCurrentDate'
import NotificationInbox from '../issue-warning/NotificationInbox'

interface TopBarProps {
  onMenuClick: () => void
  sidebarWidth: number
}

const TopBar: React.FC<TopBarProps> = ({ onMenuClick, sidebarWidth }) => {
  const calendarDate = useCurrentDate()
  const navigate = useNavigate()
  const location = useLocation()
  const { user, logout } = useAuth()
  const { requestNavigation } = useUIContext()
  const { projects, currentProject, setCurrentProject, canSwitchProject, noProjectAssigned, loading } = useProject()
  const [anchorEl, setAnchorEl] = React.useState<HTMLElement | null>(null)

  const handleLogout = () => {
    requestNavigation(() => {
      logout()
      navigate('/login')
    })
  }

  const handleProjectChange = (event: SelectChangeEvent<string>) => {
    const selected = projects.find((p) => p.id === event.target.value)
    if (selected) {
      requestNavigation(() => {
        setCurrentProject(selected)
        const neutralPath = /^\/daily-logs\/[^/]+/.test(location.pathname) ? '/daily-logs' : location.pathname
        const kept = new URLSearchParams()
        const old = new URLSearchParams(location.search)
        for (const key of ['period', 'date', 'status']) { const value = old.get(key); if (value) kept.set(key, value) }
        // 保留工作区页签，不携带旧项目的研究、任务或返回链接。
        if (neutralPath === '/project-control/ledger' && old.get('view') === 'effects') kept.set('view', 'effects')
        navigate(`${neutralPath}${kept.size ? '?' + kept.toString() : ''}`, { replace: true })
      })
    }
  }

  return (
    <AppBar
      className="workbench-topbar"
      position="fixed"
      sx={{
        width: { md: `calc(100% - ${sidebarWidth}px)` },
        ml: { md: `${sidebarWidth}px` },
        bgcolor: '#FFFFFF',
        boxShadow: 'none',
        borderBottom: '1px solid #E2E8F0',
      }}
    >
      <Toolbar sx={{ minHeight: { xs: 112, sm: 64 }, py: { xs: 1, sm: 0 }, flexWrap: 'wrap', alignContent: 'center', rowGap: 0.75 }}>
        <IconButton color="inherit" edge="start" onClick={onMenuClick} aria-label="打开导航菜单" sx={{ mr: 1, display: { md: 'none' } }}>
          <MenuIcon />
        </IconButton>
        <Typography variant="h6" sx={{ flexGrow: 0, fontWeight: 700, color: '#1565A0', whiteSpace: 'nowrap', display: { md: 'none' } }}>

          智眸·工笔
        </Typography>
        <Typography variant="body2" sx={{ ml: 1, color: '#5A6675', display: { xs: 'none', md: 'block' }, whiteSpace: 'nowrap' }}>
          当前项目
        </Typography>

        {/* 未分配项目提示（非 admin 且未绑定项目） */}
        {!loading && noProjectAssigned && (
          <Chip
            label="未分配项目，请联系管理员"
            size="small"
            sx={{ ml: { xs: 1, sm: 3 }, bgcolor: 'rgba(224,161,0,0.12)', color: '#8A6500', display: { xs: 'none', sm: 'flex' } }}
          />
        )}

        {/* 项目选择下拉框（非 admin 锁定，仅展示归属项目） */}
        <FormControl
          size="small"
          sx={{
            order: { xs: 3, sm: 0 },
            flexBasis: { xs: '100%', sm: 'auto' },
            ml: { xs: 0, sm: 3 },
            minWidth: 220,
            maxWidth: { xs: '100%', sm: 360 },
            '& .MuiOutlinedInput-root': {
              color: '#1F2933',
              bgcolor: '#EEF2F6',
              '& fieldset': { borderColor: '#E2E8F0' },
              '&:hover fieldset': { borderColor: '#1565A0' },
              '&.Mui-focused fieldset': { borderColor: '#1565A0' },
            },
            '& .MuiSelect-icon': { color: '#5A6675' },
          }}
        >
          <Select
            value={currentProject?.id || ''}
            onChange={handleProjectChange}
            disabled={!canSwitchProject}
            displayEmpty
            renderValue={(value) => {
              if (!value) return <span style={{ color: '#5A6675' }}>{loading ? '项目加载中...' : noProjectAssigned ? '未分配项目，请联系管理员' : '选择项目...'}</span>
              const p = projects.find((p) => p.id === value)
              return (
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, overflow: 'hidden' }}>
                  <BusinessIcon sx={{ fontSize: 16, color: '#E07B39', flexShrink: 0 }} />
                  <Typography variant="body2" sx={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {p?.name || ''}
                  </Typography>
                </Box>
              )
            }}
          >
            {projects.length === 0 && (
              <MenuItem value="" disabled>暂无项目</MenuItem>
            )}
            {projects.map((p) => (
              <MenuItem key={p.id} value={p.id}>
                <Typography variant="body2" sx={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {p.name}
                </Typography>
              </MenuItem>
            ))}
          </Select>
        </FormControl>

        <Box component="time" dateTime={calendarDate} aria-label="当前系统日期" title="随本机系统日期更新" sx={{ ml: 2, display: { xs: 'none', lg: 'inline-flex' }, alignItems: 'center', gap: 0.8, flexShrink: 0, px: 1.2, py: 0.7, border: '1px solid #dce9f4', borderRadius: '6px', bgcolor: '#f5faff', color: '#315e8b', fontSize: 13, fontVariantNumeric: 'tabular-nums' }}><CalendarTodayOutlined sx={{ fontSize: 17, color: '#29769e' }}/><span>{calendarDate.replace(/-/g, '.')}</span><Box component="span" sx={{ color: '#7792ab', fontSize: 12 }}>{['周日','周一','周二','周三','周四','周五','周六'][new Date(calendarDate + 'T12:00:00').getDay()]}</Box></Box>
        <Box sx={{ flexGrow: 1, display: { xs: 'block', sm: 'block' } }} />
        {user && (
          <>
            <NotificationInbox />
            <Button className="wb-account-button" onClick={(e) => setAnchorEl(e.currentTarget)} aria-label="打开用户菜单" aria-haspopup="menu" aria-expanded={!!anchorEl} sx={{ ml: 1, gap: 1, minWidth: 44, px: 1, py: 0.6, border: '1px solid #dfebf5', borderRadius: '7px', color: '#153d61', bgcolor: '#f8fbfe', textTransform: 'none', '&:hover': { bgcolor: '#edf6fc', borderColor: '#b9d6ea' } }}>
              <Avatar sx={{ width: 30, height: 30, bgcolor: '#126394', fontSize: 13 }}>
                {user.full_name?.charAt(0) || 'U'}
              </Avatar>
              <Box sx={{ display: { xs: 'none', sm: 'flex' }, flexDirection: 'column', alignItems: 'flex-start', minWidth: 0, maxWidth: 120 }}>
                <Typography sx={{ color: '#173f60', fontSize: 13, fontWeight: 600, lineHeight: 1.35, maxWidth: '100%', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{user.full_name || '当前用户'}</Typography>
                <Typography sx={{ color: '#7a91a5', fontSize: 10, lineHeight: 1.4 }}>{ROLE_LABELS[user.role]}</Typography>
              </Box>
              <KeyboardArrowDownRounded sx={{ fontSize: 18, color: '#6887a2', display: { xs: 'none', sm: 'block' } }}/>
            </Button>
            <Menu anchorEl={anchorEl} open={!!anchorEl} onClose={() => setAnchorEl(null)} anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }} transformOrigin={{ vertical: 'top', horizontal: 'right' }}>
              <Box sx={{ px: 2, py: 1, minWidth: 180, borderBottom: '1px solid #e6eef5' }}><Typography sx={{ fontWeight: 600, fontSize: 14 }}>{user.full_name || '当前用户'}</Typography><Typography sx={{ color: '#7890a5', fontSize: 12 }}>{ROLE_LABELS[user.role]}</Typography></Box>
              <MenuItem onClick={handleLogout}>
                <LogoutIcon sx={{ mr: 1, fontSize: 20 }} /> 退出登录
              </MenuItem>
            </Menu>
          </>
        )}
      </Toolbar>
    </AppBar>
  )
}

export default TopBar
