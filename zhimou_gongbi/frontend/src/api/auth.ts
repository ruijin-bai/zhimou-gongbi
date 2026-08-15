/** 认证 API — login */
import client from './client'
import type { LoginRequest, TokenResponse } from '../types'

export const authApi = {
  login: (data: LoginRequest) =>
    client.post('/auth/login', data) as Promise<{ code: number; message: string; data: TokenResponse }>,
}
