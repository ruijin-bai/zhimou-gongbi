/** LoadingOverlay — 加载遮罩 */
import React from 'react'
import { Box, CircularProgress, Typography } from '@mui/material'

interface LoadingOverlayProps {
  open: boolean
  message?: string
  fullScreen?: boolean
}

const LoadingOverlay: React.FC<LoadingOverlayProps> = ({ open, message = '加载中...', fullScreen = false }) => {
  if (!open) return null

  return (
    <Box
      sx={{
        position: fullScreen ? 'fixed' : 'absolute',
        top: 0,
        left: 0,
        right: 0,
        bottom: 0,
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        bgcolor: 'rgba(244, 246, 249, 0.8)',
        zIndex: 9999,
      }}
    >
      <CircularProgress sx={{ color: '#1565A0', mb: 2 }} />
      <Typography variant="body2" sx={{ color: '#5A6675' }}>{message}</Typography>
    </Box>
  )
}

export default LoadingOverlay
