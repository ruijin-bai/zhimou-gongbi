/**
 * MainLayout — 应用外壳（TopBar + SideNav + Content）
 */
import React from 'react'
import { Box, CssBaseline } from '@mui/material'
import TopBar from './TopBar'
import SideNav from './SideNav'
import FloatingTodo from './FloatingTodo'

const MainLayout: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [mobileOpen, setMobileOpen] = React.useState(false)
  const sidebarWidth = 240

  return (
    <Box sx={{ display: 'flex', minHeight: '100vh', bgcolor: '#F4F6F9' }}>
      <CssBaseline />
      <TopBar onMenuClick={() => setMobileOpen(!mobileOpen)} sidebarWidth={sidebarWidth} />
      <SideNav mobileOpen={mobileOpen} onClose={() => setMobileOpen(false)} width={sidebarWidth} />
      <Box
        component="main"
        sx={{
          flexGrow: 1,
          p: 3,
          width: { md: `calc(100% - ${sidebarWidth}px)` },
          ml: { md: `${sidebarWidth}px` },
          // 移动端顶栏将项目切换器置于第二行，预留空间避免内容被固定栏遮挡。
          mt: { xs: '128px', md: '64px' },
        }}
      >
        {children}
      </Box>
      <FloatingTodo />
    </Box>
  )
}

export default MainLayout
