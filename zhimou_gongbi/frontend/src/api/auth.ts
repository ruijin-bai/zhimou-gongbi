/** 认证 API — login/refresh/me */
import client from './client'
import type { LoginRequest, TokenResponse, UserBrief } from '../types'

export const authApi = {
  login: (data: LoginRequest) =>
    client.post('/auth/login', data) as Promise<{ code: number; message: string; data: TokenResponse }>,

  refresh: () =>
    client.post('/auth/refresh') as Promise<{ code: number; message: string; data: any }>,

  getMe: () =>
    client.get('/auth/me') as Promise<{ code: number; message: string; data: UserBrief }>,
}
