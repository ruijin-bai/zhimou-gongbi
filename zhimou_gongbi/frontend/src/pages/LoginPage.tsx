/** LoginPage — 品牌双栏登录页（左：品牌 Hero；右：登录表单 + 演示快捷入口） */
import React, { useState } from 'react'
import { Box, TextField, Button, Typography, Alert, InputAdornment, IconButton, Divider, Chip, Paper } from '@mui/material'
import VisibilityIcon from '@mui/icons-material/Visibility'
import VisibilityOffIcon from '@mui/icons-material/VisibilityOff'
import AutoAwesomeIcon from '@mui/icons-material/AutoAwesome'
import LoginIcon from '@mui/icons-material/Login'
import CameraAltIcon from '@mui/icons-material/CameraAlt'
import ArticleIcon from '@mui/icons-material/Article'
import AssessmentIcon from '@mui/icons-material/Assessment'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth'
import { useDemo } from '../components/demo/DemoProvider'

const DEMO_ACCOUNTS = [
  { label: '系统管理员', username: 'admin', password: 'admin123', color: '#1565A0' },
  { label: '技术员', username: 'technician', password: 'tech123', color: '#E07B39' },
  { label: '项目经理', username: 'manager', password: 'mgr123', color: '#2E7D5B' },
]

const FEATURES = [
  { icon: <CameraAltIcon fontSize="small" />, title: '影像归档', desc: '现场照片/视频自动按项目·工点·日期归档' },
  { icon: <AutoAwesomeIcon fontSize="small" />, title: 'AI 识别', desc: '多模态大模型抽取施工要素，一键生成日报草稿' },
  { icon: <ArticleIcon fontSize="small" />, title: '报表汇总', desc: '日报入库后自动汇总周报月报，结构化统计产值' },
  { icon: <AssessmentIcon fontSize="small" />, title: '管理看板', desc: '提交率·进度·投入·问题实时聚合可视化' },
]

const LoginPage: React.FC = () => {
  const navigate = useNavigate()
  const { login } = useAuth()
  const { start: startDemo } = useDemo()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const doLogin = async (uname: string, pw: string, thenDemo = false) => {
    if (!uname || !pw) {
      setError('请输入用户名和密码')
      return
    }
    setLoading(true)
    setError('')
    try {
      await login(uname, pw)
      navigate('/dashboard')
      if (thenDemo) setTimeout(() => startDemo(), 300)
    } catch (err: any) {
      setError(err.message || '登录失败，请检查用户名或密码')
    } finally {
      setLoading(false)
    }
  }

  const handleLogin = () => doLogin(username, password)
  const quickFill = (uname: string, pw: string) => {
    setUsername(uname)
    setPassword(pw)
    setError('')
  }
  const enterDemo = () => doLogin(DEMO_ACCOUNTS[0].username, DEMO_ACCOUNTS[0].password, true)

  return (
    <Box sx={{ minHeight: '100vh', display: 'flex', bgcolor: '#F4F6F9' }}>
      {/* ── 左栏：品牌 Hero（移动端隐藏） ── */}
      <Box
        sx={{
          flex: '1 1 55%',
          display: { xs: 'none', md: 'flex' },
          flexDirection: 'column',
          justifyContent: 'center',
          p: 8,
          color: '#FFFFFF',
          position: 'relative',
          overflow: 'hidden',
          background: 'linear-gradient(135deg, #0B3D60 0%, #1565A0 55%, #3D83BD 100%)',
        }}
      >
        {/* 装饰光斑 */}
        <Box sx={{ position: 'absolute', top: -80, right: -80, width: 320, height: 320, borderRadius: '50%', background: 'radial-gradient(circle, rgba(255,255,255,0.14) 0%, transparent 70%)' }} />
        <Box sx={{ position: 'absolute', bottom: -120, left: -60, width: 360, height: 360, borderRadius: '50%', background: 'radial-gradient(circle, rgba(224,123,57,0.18) 0%, transparent 70%)' }} />
        <Box
          sx={{
            position: 'absolute', inset: 0, opacity: 0.08,
            backgroundImage: 'linear-gradient(rgba(255,255,255,0.6) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.6) 1px, transparent 1px)',
            backgroundSize: '48px 48px',
          }}
        />

        <Box sx={{ position: 'relative', display: 'flex', alignItems: 'center', gap: 1.5, mb: 4 }}>
          <Box component="img" src="/logo.svg" alt="智眸·工笔" sx={{ width: 48, height: 48 }} />
          <Box>
            <Typography variant="h4" sx={{ fontWeight: 800, letterSpacing: 1 }}>智眸·工笔</Typography>
            <Typography variant="body2" sx={{ color: 'rgba(255,255,255,0.75)' }}>施工日志及报表自动生成平台</Typography>
          </Box>
        </Box>

        <Typography variant="h3" sx={{ fontWeight: 800, mb: 2, position: 'relative', lineHeight: 1.3 }}>
          用 AI 之眼
          <br />
          落工程之笔
        </Typography>
        <Typography variant="body1" sx={{ color: 'rgba(255,255,255,0.82)', maxWidth: 480, mb: 5, position: 'relative', lineHeight: 1.9 }}>
          影像识别 → 日报草稿 → 人工复核 → 周月报汇总 → 管理看板
          <br />
          将日报编制时间从 1 小时缩短到 5-15 分钟
        </Typography>

        <Box sx={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 2.5, position: 'relative', maxWidth: 520 }}>
          {FEATURES.map((f) => (
            <Box key={f.title} sx={{ display: 'flex', gap: 1.5, alignItems: 'flex-start' }}>
              <Box sx={{ mt: 0.4, color: '#FBE0CB' }}>{f.icon}</Box>
              <Box>
                <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 0.3 }}>{f.title}</Typography>
                <Typography variant="caption" sx={{ color: 'rgba(255,255,255,0.7)', lineHeight: 1.6 }}>{f.desc}</Typography>
              </Box>
            </Box>
          ))}
        </Box>

        <Typography variant="caption" sx={{ position: 'absolute', bottom: 24, left: 32, color: 'rgba(255,255,255,0.45)' }}>
          © 2026 智眸·工笔 · 人工智能+竞赛参赛作品
        </Typography>
      </Box>

      {/* ── 右栏：登录表单 ── */}
      <Box sx={{ flex: '1 1 45%', display: 'flex', alignItems: 'center', justifyContent: 'center', p: { xs: 3, md: 6 } }}>
        <Paper
          elevation={0}
          sx={{
            width: 400, maxWidth: '100%',
            p: { xs: 3, md: 4 },
            border: '1px solid #E2E8F0', borderRadius: 3,
            boxShadow: '0 8px 30px rgba(31,41,51,0.08)',
          }}
        >
          {/* 移动端品牌头 */}
          <Box sx={{ display: { xs: 'flex', md: 'none' }, alignItems: 'center', gap: 1, mb: 3 }}>
            <Box component="img" src="/logo.svg" alt="智眸·工笔" sx={{ width: 36, height: 36 }} />
            <Typography variant="h5" sx={{ fontWeight: 800, color: '#1565A0' }}>智眸·工笔</Typography>
          </Box>

          <Typography variant="h5" sx={{ fontWeight: 700, color: '#1F2933', mb: 0.5 }}>欢迎回来</Typography>
          <Typography variant="body2" sx={{ color: '#5A6675', mb: 3 }}>登录以开始你的施工日志编制</Typography>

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
            sx={{ mb: 2.5 }}
          />
          <Button fullWidth variant="contained" color="primary" size="large" onClick={handleLogin} disabled={loading} startIcon={<LoginIcon />}>
            {loading ? '登录中...' : '登录'}
          </Button>

          <Button
            fullWidth
            variant="outlined"
            size="large"
            onClick={enterDemo}
            disabled={loading}
            startIcon={<AutoAwesomeIcon sx={{ color: '#E07B39' }} />}
            sx={{ mt: 1.5, color: '#1565A0', borderColor: '#D0D9E4', fontWeight: 600 }}
          >
            一键进入产品演示
          </Button>

          <Divider sx={{ my: 2.5 }}>
            <Typography variant="caption" sx={{ color: '#5A6675' }}>演示账号（点击填入）</Typography>
          </Divider>

          <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1 }}>
            {DEMO_ACCOUNTS.map((acc) => (
              <Chip
                key={acc.username}
                label={`${acc.label} · ${acc.username}`}
                size="small"
                onClick={() => quickFill(acc.username, acc.password)}
                sx={{ bgcolor: `${acc.color}14`, color: acc.color, border: `1px solid ${acc.color}33`, fontWeight: 500, cursor: 'pointer' }}
              />
            ))}
          </Box>
        </Paper>
      </Box>
    </Box>
  )
}

export default LoginPage
