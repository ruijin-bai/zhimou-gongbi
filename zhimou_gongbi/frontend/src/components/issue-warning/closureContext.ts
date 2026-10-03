import { useCallback, useEffect, useRef } from 'react'
import { useAuth } from '../../hooks/useAuth'
import { useProject } from '../../store/ProjectContext'

/** 在渲染时更新身份作用域，阻止切换后的迟到读写结果进入新界面。 */
export function useClosureContext() {
  const { user, token } = useAuth()
  const { currentProject, projectKey } = useProject()
  const key = `${user?.id || ''}:${token || ''}:${currentProject?.id || ''}:${projectKey}`
  const live = useRef({ key, token, mounted: true })
  live.current.key = key
  live.current.token = token
  useEffect(() => { live.current.mounted = true; return () => { live.current.mounted = false } }, [])
  const isCurrent = useCallback((captured: string) => live.current.mounted && live.current.key === captured &&
    localStorage.getItem('token') === live.current.token, [])
  return { key, isCurrent, projectId: currentProject?.id, user }
}

export function closureError(error: unknown, fallback = '办理失败'): string {
  const err = error as { code?: number; message?: string; response?: { status?: number; data?: { message?: string } } }
  const code = err?.code || err?.response?.status
  const message = err?.response?.data?.message || err?.message || fallback
  if (code === 409) return `${message}。输入已保留，请刷新最新版本、核对后重新提交。`
  if (code === 403) return `${message}。当前操作未获授权，输入已保留。`
  return `${message}。输入已保留。`
}
