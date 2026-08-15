/**
 * TopBar — 顶栏（Logo + 项目选择 + 搜索 + 用户 + 退出）
 */
import React from 'react'
import { AppBar, Toolbar, IconButton, Typography, Box, Avatar, Menu, MenuItem, Button, Chip, Select, FormControl, SelectChangeEvent } from '@mui/material'
import MenuIcon from '@mui/icons-material/Menu'
import LogoutIcon from '@mui/icons-material/Logout'
import BusinessIcon from '@mui/icons-material/Business'
import AutoAwesomeIcon from '@mui/icons-material/AutoAwesome'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../../hooks/useAuth'
import { useProject } from '../../store/ProjectContext'
import { useDemo } from '../demo/DemoProvider'
import { ROLE_LABELS } from '../../utils/constants'

interface TopBarProps {
  onMenuClick: () => void
  sidebarWidth: number
}

const TopBar: React.FC<TopBarProps> = ({ onMenuClick, sidebarWidth }) => {
  const navigate = useNavigate()
  const { user, logout } = useAuth()
  const { projects, currentProject, setCurrentProject, canSwitchProject, noProjectAssigned } = useProject()
  const { start: startDemo } = useDemo()
  const [anchorEl, setAnchorEl] = React.useState<HTMLElement | null>(null)

  const handleLogout = () => {
    logout()
    navigate('/login')
  }

  const handleProjectChange = (event: SelectChangeEvent<string>) => {
    const selected = projects.find((p) => p.id === event.target.value)
    if (selected) {
      setCurrentProject(selected)
    }
  }

  return (
    <AppBar
      position="fixed"
      sx={{
        width: { md: `calc(100% - ${sidebarWidth}px)` },
        ml: { md: `${sidebarWidth}px` },
        bgcolor: '#FFFFFF',
        borderBottom: '1px solid #E2E8F0',
      }}
    >
      <Toolbar>
        <IconButton color="inherit" edge="start" onClick={onMenuClick} sx={{ mr: 2, display: { md: 'none' } }}>
          <MenuIcon />
        </IconButton>
        <Typography variant="h6" sx={{ flexGrow: 0, fontWeight: 700, color: '#1565A0', whiteSpace: 'nowrap' }}>
          智眸·工笔
        </Typography>
        <Typography variant="body2" sx={{ ml: 1, color: '#5A6675', display: { xs: 'none', sm: 'block' }, whiteSpace: 'nowrap' }}>
          施工日志及报表自动生成平台
        </Typography>

        {/* 未分配项目提示（非 admin 且未绑定项目） */}
        {noProjectAssigned && (
          <Chip
            label="未分配项目，请联系管理员"
            size="small"
            sx={{ ml: 3, bgcolor: 'rgba(224,161,0,0.12)', color: '#E0A100' }}
          />
        )}

        {/* 项目选择下拉框（非 admin 锁定，仅展示归属项目） */}
        <FormControl
          size="small"
          sx={{
            ml: 3,
            minWidth: 220,
            maxWidth: 360,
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
              if (!value) return <span style={{ color: '#5A6675' }}>选择项目...</span>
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

        <Box sx={{ flexGrow: 1 }} />
        <Button
          size="small"
          variant="outlined"
          startIcon={<AutoAwesomeIcon sx={{ fontSize: 18, color: '#E07B39' }} />}
          onClick={startDemo}
          sx={{ mr: 1.5, color: '#1565A0', borderColor: '#D0D9E4', textTransform: 'none', fontWeight: 600 }}
        >
          产品演示
        </Button>
        {user && (
          <>
            <Chip
              label={ROLE_LABELS[user.role]}
              size="small"
              sx={{ mr: 1, bgcolor: '#EEF2F6', color: '#3D83BD' }}
            />
            <Button onClick={(e) => setAnchorEl(e.currentTarget)}>
              <Avatar sx={{ width: 32, height: 32, bgcolor: '#1565A0', fontSize: 14, mr: 1 }}>
                {user.full_name?.charAt(0) || 'U'}
              </Avatar>
              <Typography variant="body2" sx={{ color: '#1F2933' }}>{user.full_name}</Typography>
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
