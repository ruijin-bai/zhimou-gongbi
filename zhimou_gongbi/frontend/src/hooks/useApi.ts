/**
 * 通用 API Hook — loading/error/data 状态管理
 */
import { useState, useCallback, useRef } from 'react'

interface UseApiState<T> {
  data: T | null
  loading: boolean
  error: string | null
  execute: (...args: any[]) => Promise<T | null>
  reset: () => void
}

export function useApi<T>(apiFn: (...args: any[]) => Promise<any>): UseApiState<T> {
  const [data, setData] = useState<T | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const mountedRef = useRef(true)

  const execute = useCallback(async (...args: any[]): Promise<T | null> => {
    setLoading(true)
    setError(null)
    try {
      const res = await apiFn(...args)
      const result = res?.data ?? res
      if (mountedRef.current) {
        setData(result)
      }
      return result
    } catch (err: any) {
      const msg = err?.message || '请求失败'
      if (mountedRef.current) {
        setError(msg)
      }
      return null
    } finally {
      if (mountedRef.current) {
        setLoading(false)
      }
    }
  }, [apiFn])

  const reset = useCallback(() => {
    setData(null)
    setError(null)
    setLoading(false)
  }, [])

  return { data, loading, error, execute, reset }
}
