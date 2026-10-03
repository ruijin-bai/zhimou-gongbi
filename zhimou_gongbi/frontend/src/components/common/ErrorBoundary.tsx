/**
 * ErrorBoundary — 组件级错误边界
 *
 * 为什么必须有：此前全仓 0 处错误边界，任一组件抛错（后端返回字段变更、
 * 图表拿到脏数据、空引用）都会导致整站白屏，用户只能手动刷新。
 * 生产级系统不可接受。
 *
 * 用法：
 *   1) 顶层一层兜底：整个应用崩溃时给出可操作 UI；
 *   2) 路由级一层隔离：单页崩溃不影响侧边栏与其他页面切换。
 */
import React from 'react'
import { Box, Button, Paper, Typography, Stack } from '@mui/material'

interface Props {
  children: React.ReactNode
  /** 出错区域名称，便于用户描述与日志定位 */
  scope?: string
  /** 自定义兜底 UI（不传则使用默认卡片） */
  fallback?: React.ReactNode
}

interface State {
  hasError: boolean
  error: Error | null
}

export class ErrorBoundary extends React.Component<Props, State> {
  state: State = { hasError: false, error: null }

  static getDerivedStateFromError(error: Error): Partial<State> {
    return { hasError: true, error }
  }

  componentDidCatch(error: Error, info: React.ErrorInfo) {
    // 生产环境应替换为 Sentry.captureException(error, { extra: info })
    console.error(`[ErrorBoundary${this.props.scope ? `:${this.props.scope}` : ''}]`, error, info.componentStack)
  }

  private handleRetry = () => {
    this.setState({ hasError: false, error: null })
  }

  private handleReload = () => {
    window.location.reload()
  }

  render() {
    if (!this.state.hasError) return this.props.children
    if (this.props.fallback) return this.props.fallback

    const scope = this.props.scope || '页面'
    return (
      <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', minHeight: '60vh', p: 3 }}>
        <Paper elevation={0} sx={{ p: 4, maxWidth: 560, border: '1px solid', borderColor: 'divider', borderRadius: 2 }}>
          <Typography variant="h6" gutterBottom sx={{ fontWeight: 600 }}>
            {scope}加载出错了
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            页面某个部分渲染失败，已被隔离，其余功能仍可正常使用。可以重试，或返回首页继续操作。
          </Typography>
          <Typography
            variant="caption"
            component="pre"
            sx={{
              display: 'block', p: 1.5, mb: 2, borderRadius: 1,
              bgcolor: 'grey.100', color: 'error.main',
              whiteSpace: 'pre-wrap', wordBreak: 'break-all', maxHeight: 120, overflow: 'auto',
            }}
          >
            {this.state.error?.message || '未知错误'}
          </Typography>
          <Stack direction="row" spacing={1.5}>
            <Button variant="contained" size="small" onClick={this.handleRetry}>
              重试
            </Button>
            <Button variant="outlined" size="small" onClick={() => { window.location.href = '/dashboard' }}>
              返回首页
            </Button>
            <Button variant="text" size="small" onClick={this.handleReload}>
              刷新页面
            </Button>
          </Stack>
        </Paper>
      </Box>
    )
  }
}

export default ErrorBoundary
