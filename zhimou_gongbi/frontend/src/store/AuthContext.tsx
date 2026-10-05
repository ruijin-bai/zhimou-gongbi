/**
 * AuthContext — 认证状态管理
 * token / user / role / login / logout
 *
 * 说明：token 当前存于 localStorage（已对 JSON.parse 做容错）。
 * localStorage + XSS 仍可能被窃取，后续建议迁移至 httpOnly Cookie（由后端 Set-Cookie、
 * 前端不再直接接触 token），可进一步降低 XSS 泄露风险；本次仅做最小改动，不调整整体架构。
 */
import React, { createContext, useContext, useState, useEffect, useCallback } from 'react'
import type { UserBrief } from '../types'
import { authApi } from '../api/auth'
import { setLiveToken } from '../api/client'

interface AuthContextValue {
  user: UserBrief | null
  token: string | null
  isAuthenticated: boolean
  login: (username: string, password: string) => Promise<void>
  devLogin: (username: string) => Promise<void>
  logout: () => void
  loading: boolean
}

/** 开发期快捷登录：记住上次所选角色；手动退出后本会话暂停自动登录。 */
export const DEV_LAST_KEY = 'zhimou:dev-last-user'
export const DEV_NO_AUTO_KEY = 'zhimou:dev-no-auto'

const AuthContext = createContext<AuthContextValue | undefined>(undefined)

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<UserBrief | null>(null)
  const [token, setToken] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)

  // 初始化：从 localStorage 恢复
  useEffect(() => {
    const storedToken = localStorage.getItem('token')
    const storedUser = localStorage.getItem('user')
    if (storedToken && storedUser) {
      try {
        const parsed = JSON.parse(storedUser) as UserBrief
        setToken(storedToken)
        setUser(parsed)
        setLiveToken(storedToken)
      } catch {
        // 解析失败：清除损坏的本地状态，回到未登录态
        localStorage.removeItem('token')
        localStorage.removeItem('user')
        setToken(null)
        setUser(null)
        setLiveToken(null)
      }
    }
    setLoading(false)
  }, [])

  const applySession = useCallback((access_token: string, userInfo: UserBrief) => {
    localStorage.setItem('token', access_token)
    localStorage.setItem('user', JSON.stringify(userInfo))
    setToken(access_token)
    setUser(userInfo)
    setLiveToken(access_token)
  }, [])

  const login = useCallback(async (username: string, password: string) => {
    const res = await authApi.login({ username, password })
    applySession(res.data.access_token, res.data.user)
  }, [applySession])

  const devLogin = useCallback(async (username: string) => {
    const res = await authApi.devLogin(username)
    try { localStorage.setItem(DEV_LAST_KEY, username); sessionStorage.removeItem(DEV_NO_AUTO_KEY) } catch { /* 无存储时忽略 */ }
    applySession(res.data.access_token, res.data.user)
  }, [applySession])

  const logout = useCallback(() => {
    // 手动退出后本次会话不再自动快捷登录，便于切换角色
    try { sessionStorage.setItem(DEV_NO_AUTO_KEY, '1') } catch { /* 无存储时忽略 */ }
    localStorage.removeItem('token')
    localStorage.removeItem('user')
    setToken(null)
    setUser(null)
    setLiveToken(null)
  }, [])

  return (
    <AuthContext.Provider
      value={{
        user,
        token,
        isAuthenticated: !!token,
        login,
        devLogin,
        logout,
        loading,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export const useAuthContext = (): AuthContextValue => {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuthContext must be used within AuthProvider')
  return ctx
}
