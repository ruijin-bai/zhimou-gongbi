/** ConfirmDialog — 确认对话框 */
import React from 'react'
import { Dialog, DialogTitle, DialogContent, DialogContentText, DialogActions, Button } from '@mui/material'

interface ConfirmDialogProps {
  open: boolean
  title?: string
  content: string
  confirmText?: string
  cancelText?: string
  onConfirm: () => void
  onCancel: () => void
  confirmColor?: 'primary' | 'error' | 'secondary'
  requireInput?: boolean
  inputPlaceholder?: string
  inputValue?: string
  onInputChange?: (value: string) => void
}

const ConfirmDialog: React.FC<ConfirmDialogProps> = ({
  open,
  title = '确认操作',
  content,
  confirmText = '确认',
  cancelText = '取消',
  onConfirm,
  onCancel,
  confirmColor = 'primary',
  requireInput = false,
  inputPlaceholder = '',
  inputValue = '',
  onInputChange,
}) => {
  return (
    <Dialog open={open} onClose={onCancel} maxWidth="sm" fullWidth>
      <DialogTitle sx={{ color: '#1F2933' }}>{title}</DialogTitle>
      <DialogContent>
        <DialogContentText sx={{ color: '#5A6675', mb: requireInput ? 2 : 0 }}>
          {content}
        </DialogContentText>
        {requireInput && (
          <textarea
            value={inputValue}
            onChange={(e) => onInputChange?.(e.target.value)}
            placeholder={inputPlaceholder}
            style={{
              width: '100%',
              minHeight: 80,
              padding: '12px',
              background: '#FFFFFF',
              border: '1px solid #E2E8F0',
              borderRadius: '8px',
              color: '#1F2933',
              fontSize: 14,
              fontFamily: 'inherit',
              resize: 'vertical',
            }}
          />
        )}
      </DialogContent>
      <DialogActions sx={{ p: 2 }}>
        <Button onClick={onCancel} variant="outlined">{cancelText}</Button>
        <Button
          onClick={onConfirm}
          variant="contained"
          color={confirmColor}
          disabled={requireInput && !inputValue}
        >
          {confirmText}
        </Button>
      </DialogActions>
    </Dialog>
  )
}

export default ConfirmDialog
