/**
 * App.tsx — 路由定义 + Provider 嵌套 + 认证守卫 + 错误边界 + 路由级分包
 *
 * 分包说明：此前所有页面与 echarts/MUI 全打进单个 1.85MB 的 main chunk，
 * 弱网首屏极慢。现按路由 React.lazy 拆分，配合 vite manualChunks 将
 * 第三方大库独立成长期缓存 chunk。
 */
import React, { lazy, Suspense } from 'react'
import { Routes, Route, Navigate, useLocation } from 'react-router-dom'
import { AuthProvider, useAuthContext } from './store/AuthContext'
import { UIProvider } from './store/UIContext'
import { ProjectProvider, useProject } from './store/ProjectContext'
import { hasRegisteredRoute } from './utils/projectRoutes'
import GlobalSnackbar from './components/common/GlobalSnackbar'
import ErrorBoundary from './components/common/ErrorBoundary'
import MainLayout from './components/layout/MainLayout'
import { Box, CircularProgress } from '@mui/material'

// ===== 路由级懒加载 =====
const LoginPage = lazy(() => import('./pages/LoginPage'))
const DashboardPage = lazy(() => import('./pages/DashboardPage'))
const ImageCenterPage = lazy(() => import('./pages/ImageCenterPage'))
const DailyLogEditPage = lazy(() => import('./pages/DailyLogEditPage'))
const DailyLogCreatePage = lazy(() => import('./pages/DailyLogCreatePage'))
const UserManagePage = lazy(() => import('./pages/UserManagePage'))
const AiModelConfigPage = lazy(() => import('./pages/AiModelConfigPage'))
const IssueManagePage = lazy(() => import('./pages/IssueManagePage'))
const ProjectConfigPage = lazy(() => import('./pages/ProjectConfigPage'))
const ReviewDeskPage = lazy(() => import('./pages/ReviewDeskPage'))
const WarningDeskPage = lazy(() => import('./pages/WarningDeskPage'))
const ExceptionBoardPage = lazy(() => import('./pages/ExceptionBoardPage'))
const RouteOverviewPage = lazy(() => import('./pages/RouteOverviewPage'))
const DailyLogListPage = lazy(() => import('./pages/DailyLogListPage'))
const WorkbenchPage = lazy(() => import('./pages/WorkbenchPage'))
const ProgressPage = lazy(() => import('./pages/ProgressPage'))
const SafetyPage = lazy(() => import('./pages/SafetyPage'))
const ReportsCenterPage = lazy(() => import('./pages/ReportsCenterPage'))
const AgentsPage = lazy(() => import('./pages/AgentsPage'))
const PC = () => import('./pages/project-control/ProjectControlPages')
const ProjectControlProgressValue = lazy(() => PC().then((m) => ({ default: m.ProjectControlProgressValue })))
const ProjectControlPlan = lazy(() => PC().then((m) => ({ default: m.ProjectControlPlan })))
const ProjectControlPlanP6 = lazy(() => PC().then((m) => ({ default: m.ProjectControlPlanP6 })))
const ProjectControlLedger = lazy(() => PC().then((m) => ({ default: m.ProjectControlLedger })))
const ProjectControlWarnings = lazy(() => PC().then((m) => ({ default: m.ProjectControlWarnings })))
const ProjectControlReports = lazy(() => PC().then((m) => ({ default: m.ProjectControlReports })))

/** 页面加载中占位 */
const PageLoading: React.FC = () => (
  <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', minHeight: '60vh' }}>
    <CircularProgress />
  </Box>
)

/** 页面级加载中占位（AuthContext 初始化等全屏等待） */
const FullPageLoading: React.FC = () => (
  <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '100vh' }}>
    <CircularProgress />
  </Box>
)

/**
 * 页面包装：错误边界 + Suspense。
 * 错误边界放在 MainLayout 内部，单页崩溃时侧边栏与其他页面仍可切换。
 */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const page = (Comp: React.LazyExoticComponent<React.ComponentType<any>>, scope: string) => (
  <ErrorBoundary scope={scope}>
    <Suspense fallback={<PageLoading />}>
      <Comp />
    </Suspense>
  </ErrorBoundary>
)

/** ProtectedRoute — 认证守卫 */
const ProtectedRoute: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { isAuthenticated, loading } = useAuthContext()
  const location = useLocation()

  if (loading) return <FullPageLoading />
  if (!isAuthenticated) return <Navigate to="/login" state={{ from: location }} replace />
  return <>{children}</>
}

/** AdminRoute — 管理类路由守卫：登录且角色为 admin（前端纵深防御，不替代后端 403 兜底） */
const AdminRoute: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { isAuthenticated, loading, user } = useAuthContext()
  const location = useLocation()

  if (loading) return <FullPageLoading />
  if (!isAuthenticated) return <Navigate to="/login" state={{ from: location }} replace />
  if (user?.role !== 'admin') {
    // 无权限访问管理页：前端拦截重定向至首页，避免技术员等角色直访 /settings/*
    return <Navigate to="/workbench" replace />
  }
  return <>{children}</>
}

/** RoleRoute — 角色守卫：登录且角色在白名单（前端纵深防御，不替代后端 403 兜底） */
const RoleRoute: React.FC<{ children: React.ReactNode; roles: string[] }> = ({ children, roles }) => {
  const { isAuthenticated, loading, user } = useAuthContext()
  const location = useLocation()

  if (loading) return <FullPageLoading />
  if (!isAuthenticated) return <Navigate to="/login" state={{ from: location }} replace />
  if (!user?.role || !roles.includes(user.role)) {
    return <Navigate to="/workbench" replace />
  }
  return <>{children}</>
}

/** 兼容旧数据资产入口：按旧 ?tab= 映射到项目管控新 canonical route。 */
const LegacyDataAssetsRedirect: React.FC = () => {
  const tab = new URLSearchParams(useLocation().search).get('tab')
  const map: Record<string, string> = {
    'plan-fulfillment': '/project-control/plan',
    ledger: '/project-control/ledger',
    exceptions: '/project-control/plan',
  }
  return <Navigate to={`${map[tab || ''] || '/project-control/progress-value'}${useLocation().search}`} replace />
}

/** 兼容旧项目配置入口。 */
const LegacyProjectConfigRedirect: React.FC = () => {
  const tab = new URLSearchParams(useLocation().search).get('tab')
  const map: Record<string, string> = {
    projects: '/settings/project?tab=projects',
    templates: '/settings/project?tab=templates',
    workpoints: '/settings/project?tab=workpoints',
  }
  return <Navigate to={map[tab || ''] || '/settings/project'} replace />
}

const LegacyRecordsRedirect: React.FC = () => <Navigate to={`/daily-logs${useLocation().search}`} replace />

/** 技术员可进入计时与只读方法对照；施工台账其他页沿用原管理岗位入口。 */
const LedgerRoleRoute: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const location = useLocation()
  const effects = ['effects', 'methods'].includes(new URLSearchParams(location.search).get('view') || '')
  const roles = effects ? ['technician', 'project_manager', 'manager', 'documenter', 'admin']
    : ['project_manager', 'manager', 'documenter', 'admin']
  return <RoleRoute roles={roles}>{children}</RoleRoute>
}

/** Project assets remain inside their registered project, including direct URLs. */
const RegisteredRouteGuard: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { currentProject, loading } = useProject()
  if (loading) return <PageLoading />
  if (!hasRegisteredRoute(currentProject)) return <Navigate to="/project-control/plan" replace />
  return <>{children}</>
}

/** AppRoutes — 路由表 */
const AppRoutes: React.FC = () => {
  return (
    <ErrorBoundary scope="路由">
      <Suspense fallback={<FullPageLoading />}>
        <Routes>
          <Route path="/login" element={page(LoginPage, '登录')} />
          <Route path="/workbench" element={<ProtectedRoute><MainLayout>{page(WorkbenchPage, '工作台')}</MainLayout></ProtectedRoute>} />
          <Route path="/progress" element={<RoleRoute roles={['project_manager', 'manager', 'documenter', 'admin']}><MainLayout>{page(ProgressPage, '进度分析')}</MainLayout></RoleRoute>} />
          <Route path="/safety" element={<ProtectedRoute><MainLayout>{page(SafetyPage, '安全质量')}</MainLayout></ProtectedRoute>} />
          <Route path="/reports-center" element={<RoleRoute roles={['project_manager', 'manager', 'documenter', 'admin']}><MainLayout>{page(ReportsCenterPage, '周报月报')}</MainLayout></RoleRoute>} />
          <Route path="/agents" element={<ProtectedRoute><MainLayout>{page(AgentsPage, 'AI助手')}</MainLayout></ProtectedRoute>} />
          <Route path="/dashboard" element={<ProtectedRoute><MainLayout>{page(DashboardPage, '项目看板')}</MainLayout></ProtectedRoute>} />
          <Route path="/images" element={<ProtectedRoute><MainLayout>{page(ImageCenterPage, '影像与识别')}</MainLayout></ProtectedRoute>} />
          {/* ── 日常作业：日报（原 /records 的施工日报页签独立成 canonical route）── */}
          <Route path="/records" element={<LegacyRecordsRedirect />} />
          <Route path="/daily-logs" element={<ProtectedRoute><MainLayout>{page(DailyLogListPage, '日报')}</MainLayout></ProtectedRoute>} />
          <Route path="/daily-logs/new" element={<RoleRoute roles={['technician', 'project_manager', 'manager', 'admin']}><MainLayout>{page(DailyLogCreatePage, '新建日报')}</MainLayout></RoleRoute>} />
          <Route path="/daily-logs/:id" element={<ProtectedRoute><MainLayout>{page(DailyLogEditPage, '日报编辑')}</MainLayout></ProtectedRoute>} />
          {/* 审核台：复核是逐条判断的工作，用收件箱形态而不是列表+勾选 */}
          <Route path="/review" element={<RoleRoute roles={['project_manager', 'manager', 'admin']}><MainLayout>{page(ReviewDeskPage, '复核台')}</MainLayout></RoleRoute>} />
          <Route path="/issues" element={<ProtectedRoute><MainLayout>{page(IssueManagePage, '现场问题')}</MainLayout></ProtectedRoute>} />
          {/* ── 分析决策：项目管控（阶段 3 canonical routes，白总 2026-09-20 裁决）── */}
          <Route path="/project-control" element={<Navigate to="/project-control/progress-value" replace />} />
          <Route path="/project-control/progress-value" element={<RoleRoute roles={['project_manager', 'manager', 'documenter', 'admin']}><MainLayout>{page(ProjectControlProgressValue, '项目管控')}</MainLayout></RoleRoute>} />
          <Route path="/project-control/plan" element={<RoleRoute roles={['project_manager', 'manager', 'admin']}><MainLayout>{page(ProjectControlPlan, '项目管控')}</MainLayout></RoleRoute>} />
          <Route path="/project-control/plan/p6" element={<RoleRoute roles={['project_manager', 'manager', 'admin']}><MainLayout>{page(ProjectControlPlanP6, '项目管控')}</MainLayout></RoleRoute>} />
          <Route path="/project-control/route" element={<RoleRoute roles={['project_manager', 'manager', 'admin']}><MainLayout><RegisteredRouteGuard>{page(RouteOverviewPage, '线路空间总览')}</RegisteredRouteGuard></MainLayout></RoleRoute>} />
          <Route path="/project-control/ledger" element={<LedgerRoleRoute><MainLayout>{page(ProjectControlLedger, '项目管控')}</MainLayout></LedgerRoleRoute>} />
          <Route path="/project-control/reports" element={<RoleRoute roles={['project_manager', 'manager', 'documenter', 'admin']}><MainLayout>{page(ProjectControlReports, '项目管控')}</MainLayout></RoleRoute>} />
          {/* 预警处置台（T14）：从只读异常看板升级为可确认/处置/复查关闭的闭环入口 */}
          <Route path="/project-control/warnings" element={<RoleRoute roles={['project_manager', 'manager', 'admin']}><MainLayout>{page(ProjectControlWarnings, '项目管控')}</MainLayout></RoleRoute>} />
          <Route path="/warnings" element={<RoleRoute roles={['project_manager', 'manager', 'admin']}><MainLayout>{page(WarningDeskPage, '预警处置台')}</MainLayout></RoleRoute>} />
          {/* 异常处置清单：重大风险 / 逾期整改 / 待复查 / 低置信识别 / 无影像日报（后端 /exceptions/overview 早已就绪）
              只读看板按后端权限矩阵对全部角色开放（exceptions:view 在 _ALL_VIEW 中） */}
          <Route path="/exceptions" element={<ProtectedRoute><MainLayout>{page(ExceptionBoardPage, '异常处置')}</MainLayout></ProtectedRoute>} />
          {/* ── 旧路由 compatibility aliases（保留 2 个正式版本后移除）── */}
          <Route path="/production-cockpit" element={<Navigate to="/project-control/plan" replace />} />
          <Route path="/data-assets" element={<LegacyDataAssetsRedirect />} />
          <Route path="/p6" element={<Navigate to="/project-control/plan/p6" replace />} />
          <Route path="/reports" element={<Navigate to="/project-control/reports" replace />} />
          <Route path="/output-value" element={<Navigate to="/project-control/progress-value" replace />} />
          <Route path="/workpoints" element={<Navigate to="/settings/project?tab=workpoints" replace />} />
          {/* ── 系统管理（项目配置 PM/manager/admin 可用，父子级角色过滤见 RoleRoute）── */}
          <Route path="/project-config" element={<LegacyProjectConfigRedirect />} />
          <Route path="/settings" element={<Navigate to="/settings/project" replace />} />
          <Route path="/settings/project" element={<RoleRoute roles={['project_manager', 'manager', 'admin']}><MainLayout>{page(ProjectConfigPage, '项目配置')}</MainLayout></RoleRoute>} />
          <Route path="/settings/users" element={<AdminRoute><MainLayout>{page(UserManagePage, '用户管理')}</MainLayout></AdminRoute>} />
          <Route path="/settings/ai-model" element={<AdminRoute><MainLayout>{page(AiModelConfigPage, '模型配置')}</MainLayout></AdminRoute>} />
          <Route path="/settings/templates" element={<Navigate to="/settings/project?tab=templates" replace />} />
          <Route path="/" element={<Navigate to="/workbench" replace />} />
          <Route path="*" element={<Navigate to="/workbench" replace />} />
        </Routes>
      </Suspense>
    </ErrorBoundary>
  )
}

/** App — Provider 嵌套（最外层错误边界兜底整个应用） */
const App: React.FC = () => {
  return (
    <ErrorBoundary scope="应用">
      <AuthProvider>
        <ProjectProvider>
          <UIProvider>
            <AppRoutes />
            <GlobalSnackbar />
          </UIProvider>
        </ProjectProvider>
      </AuthProvider>
    </ErrorBoundary>
  )
}

export default App
