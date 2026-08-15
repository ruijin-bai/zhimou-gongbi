/**
 * App.tsx — 路由定义 + Provider 嵌套 + ProtectedRoute 守卫
 */
import React from 'react'
import { Routes, Route, Navigate, useLocation } from 'react-router-dom'
import { AuthProvider, useAuthContext } from './store/AuthContext'
import { UIProvider } from './store/UIContext'
import { ProjectProvider } from './store/ProjectContext'
import { DemoProvider } from './components/demo/DemoProvider'
import DemoGuide from './components/demo/DemoGuide'
import GlobalSnackbar from './components/common/GlobalSnackbar'
import MainLayout from './components/layout/MainLayout'
import LoginPage from './pages/LoginPage'
import DashboardPage from './pages/DashboardPage'
import ImageCenterPage from './pages/ImageCenterPage'
import DailyLogListPage from './pages/DailyLogListPage'
import DailyLogEditPage from './pages/DailyLogEditPage'
import ReportPage from './pages/ReportPage'
import WorkpointPage from './pages/WorkpointPage'
import OutputValuePage from './pages/OutputValuePage'
import UserManagePage from './pages/UserManagePage'
import ProjectManagePage from './pages/ProjectManagePage'
import AiModelConfigPage from './pages/AiModelConfigPage'
import TemplateManagePage from './pages/TemplateManagePage'
import IssueManagePage from './pages/IssueManagePage'
import { Box, CircularProgress } from '@mui/material'

/** ProtectedRoute — 认证守卫 */
const ProtectedRoute: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { isAuthenticated, loading } = useAuthContext()
  const location = useLocation()

  if (loading) {
    return <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '100vh' }}><CircularProgress /></Box>
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />
  }

  return <>{children}</>
}

/** AdminRoute — 管理类路由守卫：登录且角色为 admin（前端纵深防御，不替代后端 403 兜底） */
const AdminRoute: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { isAuthenticated, loading, user } = useAuthContext()
  const location = useLocation()

  if (loading) {
    return <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '100vh' }}><CircularProgress /></Box>
  }
  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />
  }
  if (user?.role !== 'admin') {
    // 无权限访问管理页：前端拦截重定向至首页，避免技术员等角色直访 /settings/*
    return <Navigate to="/dashboard" replace />
  }

  return <>{children}</>
}

/** AppRoutes — 路由表 */
const AppRoutes: React.FC = () => {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/dashboard" element={<ProtectedRoute><MainLayout><DashboardPage /></MainLayout></ProtectedRoute>} />
      <Route path="/images" element={<ProtectedRoute><MainLayout><ImageCenterPage /></MainLayout></ProtectedRoute>} />
      <Route path="/daily-logs" element={<ProtectedRoute><MainLayout><DailyLogListPage /></MainLayout></ProtectedRoute>} />
      <Route path="/daily-logs/:id" element={<ProtectedRoute><MainLayout><DailyLogEditPage /></MainLayout></ProtectedRoute>} />
      <Route path="/daily-logs/new" element={<ProtectedRoute><MainLayout><DailyLogEditPage /></MainLayout></ProtectedRoute>} />
      <Route path="/reports" element={<ProtectedRoute><MainLayout><ReportPage /></MainLayout></ProtectedRoute>} />
      <Route path="/workpoints" element={<ProtectedRoute><MainLayout><WorkpointPage /></MainLayout></ProtectedRoute>} />
      <Route path="/output-value" element={<ProtectedRoute><MainLayout><OutputValuePage /></MainLayout></ProtectedRoute>} />
      <Route path="/issues" element={<ProtectedRoute><MainLayout><IssueManagePage /></MainLayout></ProtectedRoute>} />
      <Route path="/settings" element={<Navigate to="/settings/users" replace />} />
      <Route path="/settings/users" element={<AdminRoute><MainLayout><UserManagePage /></MainLayout></AdminRoute>} />
      <Route path="/settings/projects" element={<AdminRoute><MainLayout><ProjectManagePage /></MainLayout></AdminRoute>} />
      <Route path="/settings/ai-model" element={<AdminRoute><MainLayout><AiModelConfigPage /></MainLayout></AdminRoute>} />
      <Route path="/settings/templates" element={<AdminRoute><MainLayout><TemplateManagePage /></MainLayout></AdminRoute>} />
      <Route path="/" element={<Navigate to="/dashboard" replace />} />
      <Route path="*" element={<Navigate to="/dashboard" replace />} />
    </Routes>
  )
}

/** App — Provider 嵌套 */
const App: React.FC = () => {
  return (
    <AuthProvider>
      <ProjectProvider>
        <UIProvider>
          <DemoProvider>
            <AppRoutes />
            <DemoGuide />
            <GlobalSnackbar />
          </DemoProvider>
        </UIProvider>
      </ProjectProvider>
    </AuthProvider>
  )
}

export default App
