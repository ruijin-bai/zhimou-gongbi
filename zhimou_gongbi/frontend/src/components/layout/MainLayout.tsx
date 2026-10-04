/**
 * MainLayout — 应用外壳（TopBar + SideNav + Content）
 */
import React from 'react'
import { Alert, Box, Button, CssBaseline } from '@mui/material'
import TopBar from './TopBar'
import SideNav from './SideNav'
import { useProject } from '../../store/ProjectContext'

const MainLayout: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [mobileOpen, setMobileOpen] = React.useState(false)
  const sidebarWidth = 220
  const { currentProject, projectKey, error, loading, refreshProjects } = useProject()

  return (
    <Box sx={{ display: 'flex', minHeight: '100vh', bgcolor: '#F4F6F9' }}>
      <CssBaseline />
      <TopBar onMenuClick={() => setMobileOpen(!mobileOpen)} sidebarWidth={sidebarWidth} />
      <SideNav mobileOpen={mobileOpen} onClose={() => setMobileOpen(false)} width={sidebarWidth} />
      <Box
        component="main"
        sx={{
          flexGrow: 1,
          // 关键：flex 子项默认 min-width:auto，会被内部宽内容（表格/Tabs/下拉）顶开，
          // 导致手机上整页横向滚动。置 0 让内容区真正可以收缩到视口宽度。
          minWidth: 0,
          maxWidth: '100%',
          overflowX: 'hidden',
          p: { xs: 1.5, md: 2.5 },
          width: { md: `calc(100% - ${sidebarWidth}px)` },
          ml: { md: `${sidebarWidth}px` },
          // 移动端顶栏将项目切换器置于第二行，预留空间避免内容被固定栏遮挡。
          mt: { xs: '128px', md: '64px' },
          boxSizing: 'border-box',
        }}
      >
        {error && <Alert data-testid="project-load-error" severity="error" sx={{ mb: 2 }} action={<Button disabled={loading} onClick={() => void refreshProjects()}>重读项目</Button>}>{error}</Alert>}
        <React.Fragment key={`${currentProject?.id || 'none'}:${projectKey}`}>{children}</React.Fragment>
      </Box>
    </Box>
  )
}

export default MainLayout
