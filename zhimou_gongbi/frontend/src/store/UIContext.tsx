/**
 * UIContext — UI 状态管理（sidebar + 全局 Snackbar）
 * 注：演示引导由独立的 DemoProvider/DemoGuide 管理，不在此处重复实现。
 */
import React, { createContext, useContext, useState } from 'react'

interface UIContextValue {
  sidebarOpen: boolean
  toggleSidebar: () => void
  setSidebarOpen: (open: boolean) => void
  snackbar: { open: boolean; message: string; severity: 'success' | 'error' | 'info' | 'warning' }
  showSnackbar: (message: string, severity?: 'success' | 'error' | 'info' | 'warning') => void
  hideSnackbar: () => void
}

const UIContext = createContext<UIContextValue | undefined>(undefined)

export const UIProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [sidebarOpen, setSidebarOpen] = useState(true)
  const [snackbar, setSnackbar] = useState({
    open: false,
    message: '',
    severity: 'info' as 'success' | 'error' | 'info' | 'warning',
  })

  const toggleSidebar = () => setSidebarOpen((v) => !v)

  const showSnackbar = (message: string, severity: 'success' | 'error' | 'info' | 'warning' = 'success') => {
    setSnackbar({ open: true, message, severity })
  }

  const hideSnackbar = () => setSnackbar((s) => ({ ...s, open: false }))

  return (
    <UIContext.Provider
      value={{
        sidebarOpen,
        toggleSidebar,
        setSidebarOpen,
        snackbar,
        showSnackbar,
        hideSnackbar,
      }}
    >
      {children}
    </UIContext.Provider>
  )
}

export const useUIContext = (): UIContextValue => {
  const ctx = useContext(UIContext)
  if (!ctx) throw new Error('useUIContext must be used within UIProvider')
  return ctx
}
