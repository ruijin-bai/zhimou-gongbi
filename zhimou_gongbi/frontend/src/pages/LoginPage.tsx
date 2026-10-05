/** LoginPage — 岗位工作台入口。 */
import React, { useEffect, useRef, useState } from 'react'
import { Box, TextField, Button, Typography, Alert, InputAdornment, IconButton, Paper } from '@mui/material'
import VisibilityIcon from '@mui/icons-material/Visibility'
import VisibilityOffIcon from '@mui/icons-material/VisibilityOff'
import LoginIcon from '@mui/icons-material/Login'
import { useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth'
import { authApi, type DevAccount } from '../api/auth'
import { DEV_LAST_KEY, DEV_NO_AUTO_KEY } from '../store/AuthContext'

const ROLE_ORDER = ['leader', 'engineering', 'commercial', 'safety', 'field']
const roleRank = (a: DevAccount) => { const i = ROLE_ORDER.indexOf(a.workbench_role || ''); return i < 0 ? ROLE_ORDER.length : i }

const LoginPage: React.FC = () => {
  const navigate = useNavigate()
  const location = useLocation()
  const { login, devLogin } = useAuth()
  const [devAccounts, setDevAccounts] = useState<DevAccount[]>([])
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
      goNext()
    } catch (err: any) {
      setError(err.message || '登录失败，请检查用户名或密码')
    } finally {
      setLoading(false)
    }
  }

  const handleLogin = () => doLogin(username, password)

  // 开发期角色快捷登录：后端未开启时接口 404，这里静默不显示
  const autoTried = useRef(false)
  useEffect(() => {
    authApi.devAccounts().then((r) => {
      const rows = [...r.data].sort((a, b) => roleRank(a) - roleRank(b) || a.username.localeCompare(b.username))
      setDevAccounts(rows)
      // 开发期自动登录：接口开启且有仿真账号时，直接以上次所选角色（默认排第一的角色）进入；手动退出后暂停
      let skip = false
      try { skip = sessionStorage.getItem(DEV_NO_AUTO_KEY) === '1' } catch { /* ignore */ }
      if (rows.length && !skip && !autoTried.current) {
        autoTried.current = true
        let last = ''
        try { last = localStorage.getItem(DEV_LAST_KEY) || '' } catch { /* ignore */ }
        doDevLogin((rows.find((a) => a.username === last) || rows[0]).username)
      }
    }).catch(() => setDevAccounts([]))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const goNext = () => {
    const from = location.state?.from
    const next = typeof from?.pathname === 'string' && from.pathname.startsWith('/') && !from.pathname.startsWith('//') && from.pathname !== '/login' ? `${from.pathname}${from.search || ''}` : '/workbench'
    navigate(next, { replace: true })
  }

  const doDevLogin = async (uname: string) => {
    setLoading(true)
    setError('')
    try {
      await devLogin(uname)
      goNext()
    } catch (err: any) {
      setError(err.message || '快捷登录失败')
    } finally {
      setLoading(false)
    }
  }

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
        <Typography variant="caption" color="text.secondary" sx={{ mt: 2.5 }}>账号或项目权限有问题，请联系系统管理员。</Typography>
        {devAccounts.length > 0 && <Box data-testid="dev-quick-login" sx={{ mt: 3, pt: 2, borderTop: '1px dashed', borderColor: 'warning.main' }}>
          <Typography variant="subtitle2" sx={{ color: 'warning.dark', fontWeight: 700 }}>开发环境 · 点角色直接进入</Typography>
          <Typography variant="caption" color="text.secondary">仅仿真演示账号；正式部署关闭 DEV_QUICK_LOGIN 后此区域不出现。</Typography>
          <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr 1fr', sm: 'repeat(3, 1fr)' }, gap: 1, mt: 1.25 }}>
            {devAccounts.map((a) => <Button key={a.username} variant="outlined" color="warning" disabled={loading} onClick={() => doDevLogin(a.username)} data-testid={`dev-login-${a.username}`}
              sx={{ flexDirection: 'column', alignItems: 'flex-start', textAlign: 'left', py: 0.75, px: 1.25, lineHeight: 1.35, minWidth: 0, '& > span': { maxWidth: '100%', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' } }}>
              <Typography component="span" sx={{ fontSize: 13, fontWeight: 700, color: 'text.primary' }}>{a.full_name.replace(/^仿真·/, '')}</Typography>
              <Typography component="span" sx={{ fontSize: 11.5, color: 'text.secondary' }}>{a.workbench_label || '—'} · {a.projects.length ? a.projects.map((c) => c.split('-').pop()).join('/') : '无项目'}</Typography>
            </Button>)}
          </Box>
        </Box>}
      </Box>
    </Paper>
  </Box>
}
export default LoginPage
