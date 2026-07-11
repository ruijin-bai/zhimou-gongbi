/** LoginPage — 登录页 */
import React, { useState } from 'react'
import { Box, Card, CardContent, TextField, Button, Typography, Alert, InputAdornment, IconButton } from '@mui/material'
import VisibilityIcon from '@mui/icons-material/Visibility'
import VisibilityOffIcon from '@mui/icons-material/VisibilityOff'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth'

const LoginPage: React.FC = () => {
  const navigate = useNavigate()
  const { login } = useAuth()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const handleLogin = async () => {
    if (!username || !password) {
      setError('请输入用户名和密码')
      return
    }
    setLoading(true)
    setError('')
    try {
      await login(username, password)
      navigate('/dashboard')
    } catch (err: any) {
      setError(err.message || '登录失败')
    } finally {
      setLoading(false)
    }
  }

  return (
    <Box
      sx={{
        minHeight: '100vh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        background: '#F4F6F9',
        position: 'relative',
        overflow: 'hidden',
      }}
    >
      <Card sx={{ width: 420, maxWidth: '90vw', bgcolor: '#FFFFFF', border: '1px solid #E2E8F0', borderRadius: 3, boxShadow: '0 1px 3px rgba(31,41,51,0.08)' }}>
        <CardContent sx={{ p: 4 }}>
          <Box sx={{ textAlign: 'center', mb: 3 }}>
            <Typography variant="h4" sx={{ fontWeight: 700, color: '#1565A0' }}>
              智眸·工笔
            </Typography>
            <Typography variant="body2" sx={{ color: '#5A6675', mt: 1 }}>
              基于现场影像的施工日志及报表自动生成平台
            </Typography>
          </Box>

          {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}

          <TextField
            fullWidth
            label="用户名"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            sx={{ mb: 2 }}
            onKeyPress={(e) => e.key === 'Enter' && handleLogin()}
          />
          <TextField
            fullWidth
            label="密码"
            type={showPassword ? 'text' : 'password'}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            onKeyPress={(e) => e.key === 'Enter' && handleLogin()}
            InputProps={{
              endAdornment: (
                <InputAdornment position="end">
                  <IconButton onClick={() => setShowPassword(!showPassword)} edge="end" sx={{ color: '#5A6675' }}>
                    {showPassword ? <VisibilityOffIcon /> : <VisibilityIcon />}
                  </IconButton>
                </InputAdornment>
              ),
            }}
            sx={{ mb: 3 }}
          />
          <Button fullWidth variant="contained" color="primary" size="large" onClick={handleLogin} disabled={loading}>
            {loading ? '登录中...' : '登录'}
          </Button>

          <Box sx={{ mt: 3, p: 2, bgcolor: '#EEF2F6', borderRadius: 1, border: '1px solid #E2E8F0' }}>
            <Typography variant="caption" sx={{ color: '#5A6675', display: 'block', mb: 1 }}>演示账号：</Typography>
            <Typography variant="caption" sx={{ color: '#1565A0' }}>管理员: admin / admin123</Typography>
            <Typography variant="caption" sx={{ color: '#1565A0', display: 'block' }}>技术员: technician / tech123</Typography>
            <Typography variant="caption" sx={{ color: '#1565A0' }}>项目经理: manager / mgr123</Typography>
          </Box>
        </CardContent>
      </Card>
    </Box>
  )
}

export default LoginPage
