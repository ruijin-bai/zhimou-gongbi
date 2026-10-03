/** 认证 Hook — 封装 AuthContext */
import { useAuthContext } from '../store/AuthContext'

export const useAuth = () => {
  const auth = useAuthContext()
  return {
    ...auth,
    isAdmin: auth.user?.role === 'admin',
    isManager: auth.user?.role === 'project_manager' || auth.user?.role === 'manager',
    isTechnician: auth.user?.role === 'technician',
    canCreateRecords: ['technician', 'project_manager', 'manager', 'admin'].includes(auth.user?.role || ''),
    canEditReports: ['project_manager', 'manager', 'admin'].includes(auth.user?.role || ''),
    projectId: auth.user?.project_id ?? null,
    canReview: auth.user?.role === 'project_manager' || auth.user?.role === 'manager' || auth.user?.role === 'admin',
  }
}
