import { useSearchParams } from 'react-router-dom'
import SystemWorkbench from '../components/home/SystemWorkbench'
import React, { useEffect, useState } from 'react'
import { Alert, Box, CircularProgress, Stack, Typography } from '@mui/material'
import { useAuth } from '../hooks/useAuth'
import { useProject } from '../store/ProjectContext'
import GreetingBar from '../components/home/GreetingBar'
import type { HomeView } from '../components/home/GreetingBar'
import TechnicianHome from '../components/home/TechnicianHome'
import ManagerHome from '../components/home/ManagerHome'
import ExecutiveHome from '../components/home/ExecutiveHome'
import DocumenterHome from '../components/home/DocumenterHome'
import ReportWorkbench from '../components/home/ReportWorkbench'

/** 角色 → 默认视角。各岗位按实际权限进入工作视角。 */
const defaultViewFor = (role: string | undefined): HomeView => {
  if (role === 'technician') return 'field'
  if (role === 'documenter') return 'delivery'
  if (role === 'project_manager') return 'review'
  return 'exec'
}

const STORAGE_KEY = 'zhimou.homeView'

const DashboardPage: React.FC = () => {
  const [params] = useSearchParams()
  const { user, isAdmin } = useAuth()
  const { currentProject, projects, loading: projectLoading } = useProject()
  const role = user?.role
  const switchable = !!isAdmin

  const [view, setView] = useState<HomeView>(() => {
    if (isAdmin) {
      const saved = localStorage.getItem(STORAGE_KEY)
      if (saved === 'field' || saved === 'review' || saved === 'exec' || saved === 'delivery') return saved
    }
    return defaultViewFor(role)
  })

  // 用户信息异步到位后，按真实角色纠正一次（管理员保留自己选过的视角）
  useEffect(() => {
    if (!role) return
    if (!isAdmin) setView(defaultViewFor(role))
  }, [role, isAdmin])

  const handleViewChange = (next: HomeView) => {
    setView(next)
    if (isAdmin) localStorage.setItem(STORAGE_KEY, next)
  }

  const noProject = !projectLoading && !currentProject

  if (params.get('mode') !== 'real') return <SystemWorkbench />

  return (
    <Box>
      <ReportWorkbench />
      <Box component="details" sx={{ mt: 3 }}>
      <Typography component="summary" sx={{ cursor: 'pointer', color: '#536b84', fontSize: 13 }}>岗位工作视角与原有快捷操作</Typography>
      <GreetingBar
        view={view}
        onViewChange={handleViewChange}
        switchable={switchable}
      />

      {projectLoading && <Stack direction="row" gap={1} alignItems="center" sx={{ py: 4 }}><CircularProgress size={20} />正在加载所属项目…</Stack>}
      {noProject && (
        <Alert severity={projects.length === 0 ? 'warning' : 'info'} sx={{ mb: 2 }}>
          {projects.length === 0
            ? '当前账号还没有绑定任何项目。请联系管理员在「系统管理 → 用户管理」中为你分配项目，之后首页才会显示待办与数据。'
            : '还没有选择项目。请在右上角切换到要查看的项目。'}
        </Alert>
      )}

      {!projectLoading && !noProject && view === 'field' && <TechnicianHome />}
      {!projectLoading && !noProject && view === 'review' && <ManagerHome />}
      {!projectLoading && !noProject && view === 'exec' && <ExecutiveHome />}
      {!projectLoading && !noProject && view === 'delivery' && <DocumenterHome />}
      </Box>
    </Box>
  )
}

export default DashboardPage
