/**
 * UIContext — UI 状态管理
 * sidebar / demoMode / demoStep
 */
import React, { createContext, useContext, useState } from 'react'

interface UIContextValue {
  sidebarOpen: boolean
  toggleSidebar: () => void
  setSidebarOpen: (open: boolean) => void
  demoMode: boolean
  toggleDemoMode: () => void
  demoStep: number
  setDemoStep: (step: number) => void
  snackbar: { open: boolean; message: string; severity: 'success' | 'error' | 'info' | 'warning' }
  showSnackbar: (message: string, severity?: 'success' | 'error' | 'info' | 'warning') => void
  hideSnackbar: () => void
}

const UIContext = createContext<UIContextValue | undefined>(undefined)

export const UIProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [sidebarOpen, setSidebarOpen] = useState(true)
  const [demoMode, setDemoMode] = useState(false)
  const [demoStep, setDemoStep] = useState(0)
  const [snackbar, setSnackbar] = useState({
    open: false,
    message: '',
    severity: 'info' as 'success' | 'error' | 'info' | 'warning',
  })

  const toggleSidebar = () => setSidebarOpen((v) => !v)
  const toggleDemoMode = () => setDemoMode((v) => !v)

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
        demoMode,
        toggleDemoMode,
        demoStep,
        setDemoStep,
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
