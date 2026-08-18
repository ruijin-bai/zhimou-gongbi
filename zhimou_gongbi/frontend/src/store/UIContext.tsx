/**
 * UIContext — UI 状态管理（sidebar + 全局 Snackbar）
 * 注：页面交互状态仅在此处集中管理；产品不保留独立演示引导。
 */
import React, { createContext, useCallback, useContext, useRef, useState } from 'react'
import { Button, Dialog, DialogActions, DialogContent, DialogContentText, DialogTitle } from '@mui/material'

interface UIContextValue {
  sidebarOpen: boolean
  toggleSidebar: () => void
  setSidebarOpen: (open: boolean) => void
  snackbar: { open: boolean; message: string; severity: 'success' | 'error' | 'info' | 'warning' }
  showSnackbar: (message: string, severity?: 'success' | 'error' | 'info' | 'warning') => void
  hideSnackbar: () => void
  /** 在存在未保存表单时，由应用壳统一拦截侧栏、退出等导航。 */
  setUnsavedChanges: (dirty: boolean, save?: () => Promise<boolean>) => void
  requestNavigation: (action: () => void) => void
}

const UIContext = createContext<UIContextValue | undefined>(undefined)

export const UIProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [sidebarOpen, setSidebarOpen] = useState(true)
  const [snackbar, setSnackbar] = useState({
    open: false,
    message: '',
    severity: 'info' as 'success' | 'error' | 'info' | 'warning',
  })
  const [unsavedChanges, setUnsavedChangesState] = useState(false)
  const [leaveDialogOpen, setLeaveDialogOpen] = useState(false)
  const pendingNavigationRef = useRef<(() => void) | null>(null)
  const saveRef = useRef<(() => Promise<boolean>) | undefined>(undefined)

  const toggleSidebar = () => setSidebarOpen((v) => !v)

  const showSnackbar = (message: string, severity: 'success' | 'error' | 'info' | 'warning' = 'success') => {
    setSnackbar({ open: true, message, severity })
  }

  const hideSnackbar = () => setSnackbar((s) => ({ ...s, open: false }))

  const setUnsavedChanges = useCallback((dirty: boolean, save?: () => Promise<boolean>) => {
    setUnsavedChangesState(dirty)
    saveRef.current = dirty ? save : undefined
  }, [])

  const requestNavigation = useCallback((action: () => void) => {
    if (!unsavedChanges) {
      action()
      return
    }
    pendingNavigationRef.current = action
    setLeaveDialogOpen(true)
  }, [unsavedChanges])

  const discardAndLeave = () => {
    setUnsavedChanges(false)
    setLeaveDialogOpen(false)
    const action = pendingNavigationRef.current
    pendingNavigationRef.current = null
    action?.()
  }

  const saveAndLeave = async () => {
    const saved = saveRef.current ? await saveRef.current() : true
    if (!saved) return
    setUnsavedChanges(false)
    setLeaveDialogOpen(false)
    const action = pendingNavigationRef.current
    pendingNavigationRef.current = null
    action?.()
  }

  return (
    <UIContext.Provider
      value={{
        sidebarOpen,
        toggleSidebar,
        setSidebarOpen,
        snackbar,
        showSnackbar,
        hideSnackbar,
        setUnsavedChanges,
        requestNavigation,
      }}
    >
      {children}
      <Dialog open={leaveDialogOpen} onClose={() => setLeaveDialogOpen(false)} maxWidth="xs" fullWidth>
        <DialogTitle>日报尚未保存</DialogTitle>
        <DialogContent>
          <DialogContentText>离开后未保存的修改将丢失。你可以先保存草稿再离开。</DialogContentText>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setLeaveDialogOpen(false)}>继续编辑</Button>
          <Button color="error" onClick={discardAndLeave}>不保存离开</Button>
          <Button variant="contained" onClick={saveAndLeave}>保存并离开</Button>
        </DialogActions>
      </Dialog>
    </UIContext.Provider>
  )
}

export const useUIContext = (): UIContextValue => {
  const ctx = useContext(UIContext)
  if (!ctx) throw new Error('useUIContext must be used within UIProvider')
  return ctx
}
