/** LoginPage — 品牌双栏登录页 */
import React, { useState } from 'react'
import { Box, TextField, Button, Typography, Alert, InputAdornment, IconButton, Paper } from '@mui/material'
import VisibilityIcon from '@mui/icons-material/Visibility'
import VisibilityOffIcon from '@mui/icons-material/VisibilityOff'
import AutoAwesomeIcon from '@mui/icons-material/AutoAwesome'
import LoginIcon from '@mui/icons-material/Login'
import CameraAltIcon from '@mui/icons-material/CameraAlt'
import ArticleIcon from '@mui/icons-material/Article'
import AssessmentIcon from '@mui/icons-material/Assessment'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth'

const FEATURES = [
  { icon: <CameraAltIcon fontSize="small" />, title: '影像归档', desc: '现场照片/视频自动按项目·分部分项·日期归档' },
  { icon: <AutoAwesomeIcon fontSize="small" />, title: 'AI 识别', desc: '多模态大模型抽取施工要素，一键生成日报草稿' },
  { icon: <ArticleIcon fontSize="small" />, title: '报表汇总', desc: '日报入库后自动汇总周报月报，结构化统计产值' },
  { icon: <AssessmentIcon fontSize="small" />, title: '管理看板', desc: '提交率·进度·投入·问题实时聚合可视化' },
]

const DEMO_ACCOUNTS = [
  { label: '系统管理员', username: 'admin', password: 'admin123' },
  { label: '项目经理', username: 'manager', password: 'mgr123' },
  { label: '技术员', username: 'technician', password: 'tech123' },
  { label: '领导', username: 'leader', password: 'leader123' },
  { label: '资料员', username: 'docs', password: 'docs123' },
]

// 开发服务器默认展示；生产环境只有显式配置 VITE_SHOW_DEMO_CREDENTIALS=true 才展示。
const SHOW_DEMO_CREDENTIALS = import.meta.env.DEV || import.meta.env.VITE_SHOW_DEMO_CREDENTIALS === 'true'

const LoginPage: React.FC = () => {
  const navigate = useNavigate()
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
      navigate('/dashboard')
    } catch (err: any) {
      setError(err.message || '登录失败，请检查用户名或密码')
    } finally {
      setLoading(false)
    }
  }

  const handleLogin = () => doLogin(username, password)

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

          {SHOW_DEMO_CREDENTIALS && <Box sx={{ mt: 2.5, pt: 2, borderTop: '1px solid #E2E8F0' }}>
            <Typography variant="subtitle2" sx={{ color: '#1F2933', mb: 0.25 }}>开发演示账号</Typography>
            <Typography variant="caption" sx={{ color: '#5A6675', display: 'block', mb: 0.75 }}>点击账号可自动填入；生产环境默认不展示。</Typography>
            <Box sx={{ display: 'grid', gap: 0.4 }}>
              {DEMO_ACCOUNTS.map((account) => <Button
                key={account.username}
                variant="text"
                size="small"
                onClick={() => { setUsername(account.username); setPassword(account.password); setError('') }}
                sx={{ justifyContent: 'space-between', px: 0.75, color: '#44515F', textTransform: 'none' }}
              >
                <Box component="span">{account.label}　<code>{account.username}</code></Box>
                <Box component="span"><code>{account.password}</code></Box>
              </Button>)}
            </Box>
          </Box>}

        </Paper>
      </Box>
    </Box>
  )
}

export default LoginPage
