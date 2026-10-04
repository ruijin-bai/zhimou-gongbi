/** 用户 API — CRUD/resetPassword */
import client from './client'
import { loadAllUsers } from '../utils/usersPagination'
import type { User, PaginatedResponse, UserRole } from '../types'

export const usersApi = {
  list: (page = 1, pageSize = 20, role?: UserRole, projectId?: string | null) =>
    client.get('/users', {
      params: { page, page_size: pageSize, role, project_id: projectId ?? undefined },
    }) as Promise<{ code: number; data: PaginatedResponse<User> }>,

  /** 配置界面使用完整用户范围；分页异常不得当成完整授权快照。 */
  listAll: (): Promise<User[]> => loadAllUsers((page, pageSize) => usersApi.list(page, pageSize)),

  create: (data: { username: string; password: string; full_name: string; role: UserRole }) =>
    client.post('/users', data) as Promise<{ code: number; data: User }>,

  /** 更新用户（支持 project_ids 多项目分配，全量替换） */
  update: (id: string, data: Partial<User> & { project_ids?: string[] }) =>
    client.patch(`/users/${id}`, data) as Promise<{ code: number; data: User }>,

  resetPassword: (id: string, newPassword: string) =>
    client.post(`/users/${id}/reset-password`, { new_password: newPassword }) as Promise<{ code: number }>,

  delete: (id: string) =>
    client.delete(`/users/${id}`) as Promise<{ code: number; message: string }>,
}
