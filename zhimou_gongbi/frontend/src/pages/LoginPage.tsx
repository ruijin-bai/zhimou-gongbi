/** LoginPage — 岗位工作台入口。 */
import React, { useState } from 'react'
import { Box, TextField, Button, Typography, Alert, InputAdornment, IconButton, Paper } from '@mui/material'
import VisibilityIcon from '@mui/icons-material/Visibility'
import VisibilityOffIcon from '@mui/icons-material/VisibilityOff'
import LoginIcon from '@mui/icons-material/Login'
import { useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth'

// 仅开发态（vite dev）的一键登录：账号取自 backend/seed.py 的演示种子用户。
// import.meta.env.DEV 在生产构建中恒为 false，整块会被剔除，正式部署无需手工取消。
const DEV_QUICK_LOGINS: Array<[string, string, string]> = import.meta.env.DEV ? [
  ['系统管理员', 'admin', 'admin123'],
  ['技术员', 'technician', 'tech123'],
  ['项目经理', 'manager', 'mgr123'],
  ['管理层', 'leader', 'leader123'],
  ['资料员', 'docs', 'docs123'],
] : []

const LoginPage: React.FC = () => {
  const navigate = useNavigate()
  const location = useLocation()
  const { login } = useAuth()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const doLogin = async (uname: string, pw: string) => {
    if (!uname || !pw) {
      setError('请输入用户名和密码')
      return
    }
    setLoading(true)
    setError('')
    try {
      await login(uname, pw)
      const from = location.state?.from
      const next = typeof from?.pathname === 'string' && from.pathname.startsWith('/') && !from.pathname.startsWith('//') && from.pathname !== '/login' ? `${from.pathname}${from.search || ''}` : '/dashboard'
      navigate(next, { replace: true })
    } catch (err: any) {
      setError(err.message || '登录失败，请检查用户名或密码')
    } finally {
      setLoading(false)
    }
  }

  const handleLogin = () => doLogin(username, password)

  return <Box sx={{ minHeight: '100vh', bgcolor: 'background.default', display: 'flex', alignItems: 'center', justifyContent: 'center', p: { xs: 2, md: 4 } }}>
    <Paper variant="outlined" sx={{ width: 900, maxWidth: '100%', display: 'grid', gridTemplateColumns: { xs: '1fr', md: '0.9fr 1.1fr' }, overflow: 'hidden' }}>
      <Box sx={{ bgcolor: 'primary.dark', color: 'primary.contrastText', p: { xs: 3, md: 4 } }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: { xs: 1, md: 5 } }}><Box component="img" src="/logo.svg" alt="智眸·工笔" sx={{ width: 40, height: 40 }} /><Box><Typography variant="h3" fontWeight={700}>智眸·工笔</Typography><Typography variant="body2" sx={{ opacity: 0.8 }}>施工证据与项目管理</Typography></Box></Box>
        <Typography variant="h4" sx={{ mb: 3, display: { xs: 'none', md: 'block' } }}>让现场记录走到项目交付</Typography>
        <Box sx={{ display: { xs: 'none', md: 'block' } }}>
          {[
            ['01', '记录现场', '归集施工影像，整理当日施工事实。'],
            ['02', '人工复核', '核对数量、证据与问题，明确每次审核。'],
            ['03', '跟进与交付', '跟进计划偏差，核对报告及其数据来源。'],
          ].map(([number, title, detail]) => <Box key={number} sx={{ display: 'flex', gap: 1.5, mb: 3 }}><Typography variant="caption" sx={{ opacity: 0.65, pt: 0.25 }}>{number}</Typography><Box><Typography variant="subtitle2" fontWeight={700}>{title}</Typography><Typography variant="body2" sx={{ opacity: 0.75, mt: 0.5 }}>{detail}</Typography></Box></Box>)}
        </Box>
      </Box>
      <Box component="form" onSubmit={e => { e.preventDefault(); if (!loading) handleLogin() }} sx={{ p: { xs: 3, md: 5 }, display: 'flex', flexDirection: 'column', justifyContent: 'center' }}>
        <Typography variant="h3" fontWeight={700} sx={{ mb: 0.75 }}>登录工作台</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 3 }}>使用分配给你的账号，进入所属项目与岗位工作台。</Typography>
        {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
        <TextField fullWidth label="用户名" value={username} onChange={e => setUsername(e.target.value)} autoComplete="username" disabled={loading} sx={{ mb: 2 }} />
        <TextField fullWidth label="密码" type={showPassword ? 'text' : 'password'} value={password} onChange={e => setPassword(e.target.value)} autoComplete="current-password" disabled={loading}
          InputProps={{ endAdornment: <InputAdornment position="end"><IconButton aria-label={showPassword ? '隐藏密码' : '显示密码'} onClick={() => setShowPassword(v => !v)} edge="end">{showPassword ? <VisibilityOffIcon /> : <VisibilityIcon />}</IconButton></InputAdornment> }} sx={{ mb: 3 }} />
        <Button fullWidth type="submit" variant="contained" size="large" disabled={loading} startIcon={<LoginIcon />}>{loading ? '登录中...' : '登录'}</Button>
        {DEV_QUICK_LOGINS.length > 0 && <Box sx={{ mt: 3, pt: 2, borderTop: 1, borderColor: 'divider' }}>
          <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 1 }}>开发态一键登录（仅 dev 模式显示）</Typography>
          <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1 }}>
            {DEV_QUICK_LOGINS.map(([label, uname, pw]) => <Button key={uname} size="small" variant="outlined" disabled={loading} onClick={() => doLogin(uname, pw)}>{label}</Button>)}
          </Box>
        </Box>}
        <Typography variant="caption" color="text.secondary" sx={{ mt: 2.5 }}>账号或项目权限有问题，请联系系统管理员。</Typography>
      </Box>
    </Paper>
  </Box>
}
export default LoginPage
