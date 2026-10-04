/**
 * TopBar — 顶栏（Logo + 项目选择 + 搜索 + 用户 + 退出）
 */
import React from 'react'
import { AppBar, Toolbar, IconButton, Typography, Box, Avatar, Menu, MenuItem, Button, Chip, Select, FormControl, SelectChangeEvent } from '@mui/material'
import MenuIcon from '@mui/icons-material/Menu'
import LogoutIcon from '@mui/icons-material/Logout'
import BusinessIcon from '@mui/icons-material/Business'
import { useNavigate, useLocation } from 'react-router-dom'
import { useAuth } from '../../hooks/useAuth'
import { useProject } from '../../store/ProjectContext'
import { ROLE_LABELS } from '../../utils/constants'
import { useUIContext } from '../../store/UIContext'
import NotificationInbox from '../issue-warning/NotificationInbox'

interface TopBarProps {
  onMenuClick: () => void
  sidebarWidth: number
}

const TopBar: React.FC<TopBarProps> = ({ onMenuClick, sidebarWidth }) => {
  const navigate = useNavigate()
  const location = useLocation()
  const { user, logout } = useAuth()
  const { requestNavigation } = useUIContext()
  const { projects, currentProject, setCurrentProject, canSwitchProject, noProjectAssigned, loading, error } = useProject()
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
            disabled={!canSwitchProject || loading || !!error}
            displayEmpty
            renderValue={(value) => {
              if (!value) return <span style={{ color: '#5A6675' }}>{loading ? '项目加载中...' : error ? '项目读取失败' : noProjectAssigned ? '未分配项目，请联系管理员' : '选择项目...'}</span>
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

        <Box sx={{ flexGrow: 1, display: { xs: 'block', sm: 'block' } }} />
        {user && (
          <>
            <NotificationInbox />
            <Chip
              label={ROLE_LABELS[user.role]}
              size="small"
              sx={{ mr: 1, bgcolor: '#EEF2F6', color: '#1565A0', display: { xs: 'none', sm: 'flex' } }}
            />
            <Button onClick={(e) => setAnchorEl(e.currentTarget)} aria-label="打开用户菜单" sx={{ minWidth: { xs: 40, sm: 64 }, px: { xs: 0.5, sm: 1 } }}>
              <Avatar sx={{ width: 32, height: 32, bgcolor: '#1565A0', fontSize: 14, mr: 1 }}>
                {user.full_name?.charAt(0) || 'U'}
              </Avatar>
              <Typography variant="body2" sx={{ color: '#1F2933', display: { xs: 'none', sm: 'block' } }}>{user.full_name}</Typography>
            </Button>
            <Menu anchorEl={anchorEl} open={!!anchorEl} onClose={() => setAnchorEl(null)}>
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
