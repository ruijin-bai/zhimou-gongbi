/** GlobalSnackbar — 应用级全局操作反馈（挂在 App 根部，任何页面可经 UIContext.showSnackbar 触发） */
import React from 'react'
import { Snackbar, Alert } from '@mui/material'
import { useUIContext } from '../../store/UIContext'

const GlobalSnackbar: React.FC = () => {
  const { snackbar, hideSnackbar } = useUIContext()

  return (
    <Snackbar
      open={snackbar.open}
      autoHideDuration={4000}
      anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}
      onClose={hideSnackbar}
    >
      <Alert severity={snackbar.severity} variant="filled" onClose={hideSnackbar} sx={{ width: '100%' }}>
        {snackbar.message}
      </Alert>
    </Snackbar>
  )
}

export default GlobalSnackbar
