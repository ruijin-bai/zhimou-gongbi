/** useToastError — 统一错误提示 helper：从 catch 的异常中提取友好 message 并弹出全局 toast */
import { useCallback } from 'react'
import { useUIContext } from '../store/UIContext'

interface ApiErrorLike {
  message?: string
  response?: { data?: { message?: string } }
}

export const useToastError = () => {
  const { showSnackbar } = useUIContext()

  return useCallback(
    (err: unknown, fallback = '操作失败') => {
      const e = err as ApiErrorLike
      const msg = e?.response?.data?.message || e?.message || fallback
      showSnackbar(msg, 'error')
    },
    [showSnackbar],
  )
}
