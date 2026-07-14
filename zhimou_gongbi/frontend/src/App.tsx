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
import MainLayout from './components/layout/MainLayout'
import LoginPage from './pages/LoginPage'
import DashboardPage from './pages/DashboardPage'
import ImageCenterPage from './pages/ImageCenterPage'
import RecognitionPage from './pages/RecognitionPage'
import DailyLogListPage from './pages/DailyLogListPage'
import DailyLogEditPage from './pages/DailyLogEditPage'
import ReportPage from './pages/ReportPage'
import WorkpointPage from './pages/WorkpointPage'
import UserManagePage from './pages/UserManagePage'
import ProjectManagePage from './pages/ProjectManagePage'
import AiModelConfigPage from './pages/AiModelConfigPage'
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

/** AppRoutes — 路由表 */
const AppRoutes: React.FC = () => {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/dashboard" element={<ProtectedRoute><MainLayout><DashboardPage /></MainLayout></ProtectedRoute>} />
      <Route path="/images" element={<ProtectedRoute><MainLayout><ImageCenterPage /></MainLayout></ProtectedRoute>} />
      <Route path="/recognition" element={<ProtectedRoute><MainLayout><RecognitionPage /></MainLayout></ProtectedRoute>} />
      <Route path="/daily-logs" element={<ProtectedRoute><MainLayout><DailyLogListPage /></MainLayout></ProtectedRoute>} />
      <Route path="/daily-logs/:id" element={<ProtectedRoute><MainLayout><DailyLogEditPage /></MainLayout></ProtectedRoute>} />
      <Route path="/daily-logs/new" element={<ProtectedRoute><MainLayout><DailyLogEditPage /></MainLayout></ProtectedRoute>} />
      <Route path="/reports" element={<ProtectedRoute><MainLayout><ReportPage /></MainLayout></ProtectedRoute>} />
      <Route path="/workpoints" element={<ProtectedRoute><MainLayout><WorkpointPage /></MainLayout></ProtectedRoute>} />
      <Route path="/settings" element={<Navigate to="/settings/users" replace />} />
      <Route path="/settings/users" element={<ProtectedRoute><MainLayout><UserManagePage /></MainLayout></ProtectedRoute>} />
      <Route path="/settings/projects" element={<ProtectedRoute><MainLayout><ProjectManagePage /></MainLayout></ProtectedRoute>} />
      <Route path="/settings/ai-model" element={<ProtectedRoute><MainLayout><AiModelConfigPage /></MainLayout></ProtectedRoute>} />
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
          </DemoProvider>
        </UIProvider>
      </ProjectProvider>
    </AuthProvider>
  )
}

export default App
