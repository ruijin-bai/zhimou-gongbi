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
      sx={{ bottom: { xs: 96, sm: 96 }, pointerEvents: 'none' }}
    >
      <Alert severity={snackbar.severity} variant="outlined" onClose={hideSnackbar} sx={{ width: '100%', pointerEvents: 'none', '& .MuiAlert-action': { pointerEvents: 'auto' } }}>
        {snackbar.message}
      </Alert>
    </Snackbar>
  )
}

export default GlobalSnackbar
