/** SettingsPage — 系统设置（用户管理 + 模型配置，按角色分组展示） */
import React, { useState, useEffect, useCallback } from 'react'
import {
  Box, Card, CardContent, Typography, Table, TableBody, TableCell, TableContainer,
  TableHead, TableRow, Paper, Button, Chip, Dialog, DialogTitle, DialogContent,
  DialogActions, TextField, MenuItem, FormControl, InputLabel, Select, Alert, Stack, Divider,
} from '@mui/material'
import PersonAddIcon from '@mui/icons-material/PersonAdd'
import PageHeader from '../components/common/PageHeader'
import { usersApi } from '../api/users'
import { projectsApi } from '../api/projects'
import { aiConfigApi } from '../api/aiConfig'
import type { User, UserRole, Project } from '../types'
import { ROLE_LABELS } from '../utils/constants'
import { formatDate } from '../utils/dateUtils'
import { useAuth } from '../hooks/useAuth'

const PROVIDER_OPTIONS = [
  { value: 'jiaorong', label: '交融 MaaS（jiaorong-qwen3-vl 多模态）' },
  { value: 'glm-4v', label: '智谱 GLM-4V' },
  { value: 'qwen-vl', label: '通义千问 VL' },
  { value: 'gpt-4o', label: 'GPT-4o (OpenAI)' },
]

const SettingsPage: React.FC = () => {
  const { isAdmin } = useAuth()
  const [users, setUsers] = useState<User[]>([])
  const [projects, setProjects] = useState<Project[]>([])
  const [dialogOpen, setDialogOpen] = useState(false)
  const [newUser, setNewUser] = useState({ username: '', password: '', full_name: '', role: 'technician' as UserRole })
  const [savingProjectId, setSavingProjectId] = useState<string | null>(null)

  // ===== 模型配置（AI 识别） =====
  const [aiCfg, setAiCfg] = useState<any>(null)
  const [aiForm, setAiForm] = useState({ provider: 'jiaorong', api_key: '', api_base_url: '', model: '' })
  const [aiSaving, setAiSaving] = useState(false)
  const [aiMsg, setAiMsg] = useState<{ type: 'ok' | 'err'; text: string } | null>(null)

  const loadUsers = useCallback(async () => {
    const res = await usersApi.list(1, 100)
    setUsers(res.data?.items || [])
  }, [])

  const loadProjects = useCallback(async () => {
    try {
      const res = await projectsApi.list(undefined, true)
      setProjects(res.data || [])
    } catch {
      setProjects([])
    }
  }, [])

  const loadAi = useCallback(async () => {
    try {
      const res = await aiConfigApi.get()
      const d = res.data
      setAiCfg(d)
      setAiForm({
        provider: d.provider || 'jiaorong',
        api_key: '', // 不回显明文
        api_base_url: d.api_base_url || '',
        model: d.model || '',
      })
    } catch {
      // 忽略：非管理员或无配置
    }
  }, [])

  const handleProjectChange = async (u: User, projectId: string | null) => {
    setSavingProjectId(u.id)
    try {
      await usersApi.update(u.id, { project_id: projectId })
      setUsers((prev) => prev.map((x) => (x.id === u.id ? { ...x, project_id: projectId } : x)))
    } catch (err: any) {
      alert(err?.message || '更新归属项目失败')
    } finally {
      setSavingProjectId(null)
    }
  }

  useEffect(() => { loadUsers(); loadProjects() }, [loadUsers, loadProjects])
  useEffect(() => { if (isAdmin) loadAi() }, [isAdmin, loadAi])

  const handleCreate = async () => {
    try {
      await usersApi.create(newUser)
      setDialogOpen(false)
      setNewUser({ username: '', password: '', full_name: '', role: 'technician' })
      loadUsers()
    } catch (err: any) {
      console.error('创建失败:', err)
    }
  }

  const handleSaveAi = async () => {
    setAiSaving(true)
    setAiMsg(null)
    try {
      const res = await aiConfigApi.update({
        provider: aiForm.provider,
        api_key: aiForm.api_key,
        api_base_url: aiForm.api_base_url,
        model: aiForm.model,
      })
      setAiCfg(res.data)
      setAiForm((f) => ({ ...f, api_key: '' }))
      setAiMsg({ type: 'ok', text: res.message || 'AI 配置已保存并热更新' })
    } catch (err: any) {
      setAiMsg({ type: 'err', text: err?.message || '保存失败' })
    } finally {
      setAiSaving(false)
    }
  }

  /** 渲染单角色分组的用户表格 */
  const renderUserGroup = (title: string, list: User[]) => (
    <Card sx={{ mb: 2 }}>
      <CardContent>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1.5 }}>
          <Typography variant="h6" sx={{ color: '#1F2933' }}>{title}</Typography>
          <Chip label={list.length} size="small" sx={{ bgcolor: '#EEF2F6', color: '#3D83BD' }} />
        </Box>
        <TableContainer component={Paper} sx={{ bgcolor: '#FFFFFF' }}>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>用户名</TableCell>
                <TableCell>姓名</TableCell>
                <TableCell>角色</TableCell>
                <TableCell>状态</TableCell>
                <TableCell>归属项目</TableCell>
                <TableCell>创建时间</TableCell>
                <TableCell>操作</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {list.map((u) => (
                <TableRow key={u.id} hover>
                  <TableCell sx={{ color: '#1F2933' }}>{u.username}</TableCell>
                  <TableCell sx={{ color: '#5A6675' }}>{u.full_name}</TableCell>
                  <TableCell><Chip label={ROLE_LABELS[u.role]} size="small" sx={{ bgcolor: '#EEF2F6', color: '#3D83BD' }} /></TableCell>
                  <TableCell><Chip label={u.is_active ? '启用' : '禁用'} size="small" sx={{ bgcolor: u.is_active ? 'rgba(46,125,91,0.12)' : 'rgba(192,57,43,0.12)', color: u.is_active ? '#2E7D5B' : '#C0392B' }} /></TableCell>
                  <TableCell sx={{ minWidth: 160 }}>
                    <FormControl size="small" fullWidth disabled={savingProjectId === u.id}>
                      <Select
                        value={u.project_id ?? ''}
                        onChange={(e) => handleProjectChange(u, e.target.value ? e.target.value : null)}
                        displayEmpty
                      >
                        <MenuItem value="">未分配</MenuItem>
                        {projects.map((p) => (
                          <MenuItem key={p.id} value={p.id}>{p.name}（{p.code}）</MenuItem>
                        ))}
                      </Select>
                    </FormControl>
                  </TableCell>
                  <TableCell sx={{ color: '#5A6675' }}>{formatDate(u.created_at)}</TableCell>
                  <TableCell>
                    <Button size="small" onClick={async () => {
                      const pwd = prompt('输入新密码:')
                      if (pwd) { await usersApi.resetPassword(u.id, pwd); alert('密码已重置') }
                    }}>重置密码</Button>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      </CardContent>
    </Card>
  )

  if (!isAdmin) {
    return <Box><Typography sx={{ color: '#5A6675' }}>仅管理员可访问系统设置</Typography></Box>
  }

  return (
    <Box>
      <PageHeader title="系统设置" subtitle="用户管理与系统配置"
        action={<Button variant="contained" startIcon={<PersonAddIcon />} onClick={() => setDialogOpen(true)}>创建用户</Button>}
      />
      <Typography variant="subtitle1" sx={{ mb: 1.5, color: '#5A6675', fontWeight: 600 }}>用户管理</Typography>
      {Object.entries(ROLE_LABELS).map(([role, label]) => {
        const list = users.filter((u) => u.role === role)
        if (list.length === 0) return null
        return <React.Fragment key={role}>{renderUserGroup(label, list)}</React.Fragment>
      })}

      {/* ===== 模型配置（AI 识别） ===== */}
      <Divider sx={{ my: 3 }} />
      <Card sx={{ mb: 2 }}>
        <CardContent>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1.5, flexWrap: 'wrap' }}>
            <Typography variant="h6" sx={{ color: '#1F2933' }}>模型配置（AI 识别）</Typography>
            {aiCfg?.status && (
              <Chip
                size="small"
                label={aiCfg.status.mode === 'real' ? '真实 AI 调用' : '规则引擎降级'}
                sx={{
                  bgcolor: aiCfg.status.mode === 'real' ? 'rgba(46,125,91,0.12)' : 'rgba(245,124,0,0.12)',
                  color: aiCfg.status.mode === 'real' ? '#2E7D5B' : '#E65100',
                }}
              />
            )}
          </Box>
          <Typography variant="body2" sx={{ color: '#5A6675', mb: 2 }}>
            在此配置多模态大模型。保存后立即生效，无需重启服务。API Key 仅存储于服务端数据库，本页不回显明文。
          </Typography>

          {aiMsg && (
            <Alert severity={aiMsg.type === 'ok' ? 'success' : 'error'} sx={{ mb: 2 }} onClose={() => setAiMsg(null)}>
              {aiMsg.text}
            </Alert>
          )}

          <Stack spacing={2} sx={{ maxWidth: 640 }}>
            <FormControl fullWidth>
              <InputLabel>AI 供应商</InputLabel>
              <Select
                label="AI 供应商"
                value={aiForm.provider}
                onChange={(e) => setAiForm({ ...aiForm, provider: e.target.value })}
              >
                {PROVIDER_OPTIONS.map((o) => (
                  <MenuItem key={o.value} value={o.value}>{o.label}</MenuItem>
                ))}
              </Select>
            </FormControl>

            <TextField
              label="API Key"
              type="password"
              autoComplete="off"
              value={aiForm.api_key}
              placeholder={aiCfg?.api_key_set ? `已配置（${aiCfg.api_key_masked}），留空表示不修改` : '请输入 API Key'}
              helperText="交融 MaaS 使用 ZHIMOU_AI_API_KEY；留空表示不修改现有 Key"
              onChange={(e) => setAiForm({ ...aiForm, api_key: e.target.value })}
            />

            <TextField
              label="API Base URL"
              value={aiForm.api_base_url}
              placeholder="如 https://c4ai.ccccltd.cn/api/compatible/v1"
              onChange={(e) => setAiForm({ ...aiForm, api_base_url: e.target.value })}
            />

            <TextField
              label="模型名（可选）"
              value={aiForm.model}
              placeholder="如 jiaorong-qwen3-vl-32b-instruct，留空用供应商默认"
              onChange={(e) => setAiForm({ ...aiForm, model: e.target.value })}
            />

            <Box>
              <Button variant="contained" onClick={handleSaveAi} disabled={aiSaving}>
                {aiSaving ? '保存中…' : '保存并热更新'}
              </Button>
            </Box>

            {aiCfg?.status && (
              <Typography variant="caption" sx={{ color: '#5A6675' }}>
                当前供应商：{aiCfg.status.provider} ｜ Key 已配置：{aiCfg.status.api_key_configured ? '是' : '否'} ｜ 可用：{aiCfg.status.available ? '是' : '否'}
              </Typography>
            )}
          </Stack>
        </CardContent>
      </Card>

      <Dialog open={dialogOpen} onClose={() => setDialogOpen(false)} maxWidth="sm" fullWidth>
        <DialogTitle sx={{ color: '#1F2933' }}>创建用户</DialogTitle>
        <DialogContent>
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, mt: 1 }}>
            <TextField label="用户名" value={newUser.username} onChange={(e) => setNewUser({ ...newUser, username: e.target.value })} />
            <TextField label="密码" type="password" value={newUser.password} onChange={(e) => setNewUser({ ...newUser, password: e.target.value })} />
            <TextField label="姓名" value={newUser.full_name} onChange={(e) => setNewUser({ ...newUser, full_name: e.target.value })} />
            <FormControl>
              <InputLabel>角色</InputLabel>
              <Select value={newUser.role} onChange={(e) => setNewUser({ ...newUser, role: e.target.value as UserRole })} label="角色">
                {Object.entries(ROLE_LABELS).map(([k, v]) => <MenuItem key={k} value={k}>{v}</MenuItem>)}
              </Select>
            </FormControl>
          </Box>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDialogOpen(false)}>取消</Button>
          <Button variant="contained" onClick={handleCreate}>创建</Button>
        </DialogActions>
      </Dialog>
    </Box>
  )
}

export default SettingsPage
