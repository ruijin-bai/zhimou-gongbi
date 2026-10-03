import React from 'react'
import { Button } from '@mui/material'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { useUIContext } from '../../store/UIContext'
import { isContextReturnPath } from '../../utils/returnContext'
const ReturnToContext: React.FC<{ label?: string; disabled?: boolean }> = ({ label = '← 返回来源工作区', disabled = false }) => {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const { requestNavigation } = useUIContext()
  const from = params.get('from') || ''
  if (!isContextReturnPath(from)) return null
  return <Button size="small" disabled={disabled} onClick={() => requestNavigation(() => navigate(from))} sx={{ mb: 1 }}>{label}</Button>
}
export default ReturnToContext
