import React, { useEffect, useState } from 'react'
import { Alert, Box, Button, CircularProgress, Stack } from '@mui/material'
import { useSearchParams } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth'
import { useProject } from '../store/ProjectContext'
import GreetingBar from '../components/home/GreetingBar'
import type { HomeView } from '../components/home/GreetingBar'
import TechnicianHome from '../components/home/TechnicianHome'
import ManagerHome from '../components/home/ManagerHome'
import ExecutiveHome from '../components/home/ExecutiveHome'
import DocumenterHome from '../components/home/DocumenterHome'
import WorkbenchPanel from '../components/home/WorkbenchPanel'

/** 角色 → 默认视角。各岗位按实际权限进入工作视角。 */
const defaultViewFor = (role: string | undefined): HomeView => {
  if (role === 'technician') return 'field'
  if (role === 'documenter') return 'delivery'
  if (role === 'project_manager') return 'review'
  return 'exec'
}

const STORAGE_KEY = 'zhimou.homeView'

const DashboardPage: React.FC = () => {
  const { user, isAdmin } = useAuth()
  const { currentProject, projects, loading: projectLoading, error: projectError, refreshProjects } = useProject()
  const [params, setParams] = useSearchParams()
  const legacy = params.get('legacy') === '1' && user?.role !== 'viewer'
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

  const noProject = !projectLoading && !projectError && !currentProject

  return (
    <Box>
      <GreetingBar
        view={view}
        onViewChange={handleViewChange}
        switchable={switchable}
      />

      {projectLoading && <Stack direction="row" gap={1} alignItems="center" sx={{ py: 4 }}><CircularProgress size={20} />正在加载所属项目…</Stack>}
      {projectError && <Alert severity="error" action={<Button onClick={refreshProjects}>重试项目列表</Button>}>{projectError}</Alert>}
      {noProject && (
        <Alert severity={projects.length === 0 ? 'warning' : 'info'} sx={{ mb: 2 }}>
          {projects.length === 0
            ? '当前账号还没有绑定任何项目。请联系管理员在「系统管理 → 用户管理」中为你分配项目，之后首页才会显示待办与数据。'
            : '还没有选择项目。请在右上角切换到要查看的项目。'}
        </Alert>
      )}

      {!projectLoading && currentProject && <Box>{user?.role !== 'viewer' && <Button size="small" sx={{ mb: 1 }} onClick={() => { const next = new URLSearchParams(params); if (legacy) next.delete('legacy'); else next.set('legacy', '1'); setParams(next) }}>{legacy ? '返回岗位工作台' : '查看原岗位工作页'}</Button>}
        {!legacy && <WorkbenchPanel key={`${user?.id}:${currentProject.id}`} view={view} />}
        {legacy && view === 'field' && <TechnicianHome />}
        {legacy && view === 'review' && <ManagerHome />}
        {legacy && view === 'exec' && <ExecutiveHome />}
        {legacy && view === 'delivery' && <DocumenterHome />}
      </Box>}
    </Box>
  )
}

export default DashboardPage
