/** 认证 API — login */
import client from './client'
import type { LoginRequest, TokenResponse } from '../types'

export const authApi = {
  login: (data: LoginRequest) =>
    client.post('/auth/login', data) as Promise<{ code: number; message: string; data: TokenResponse }>,
  /** 开发期角色快捷登录（后端 DEV_QUICK_LOGIN 关闭时 404，页面不显示入口） */
  devAccounts: () =>
    client.get('/auth/dev-accounts') as Promise<{ code: number; message: string; data: DevAccount[] }>,
  devLogin: (username: string) =>
    client.post('/auth/dev-login', { username }) as Promise<{ code: number; message: string; data: TokenResponse }>,
}

export interface DevAccount {
  username: string
  full_name: string
  role: string
  workbench_role: string | null
  workbench_label: string
  projects: string[]
}
