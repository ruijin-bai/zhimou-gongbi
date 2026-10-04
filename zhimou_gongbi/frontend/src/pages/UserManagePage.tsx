/** UserManagePage — 系统管理 · 用户管理（统一列表展示；创建用户 / 归属项目 / 重置密码） */
import React, { useState, useEffect, useCallback, useRef } from 'react'
import {
  Box, Typography, Table, TableBody, TableCell, TableContainer,
  TableHead, TableRow, Paper, Button, Chip, Dialog, DialogTitle, DialogContent,
  DialogActions, TextField, MenuItem, FormControl, InputLabel, Select, Switch, FormControlLabel,
  Autocomplete, Stack, Alert, Menu, CircularProgress,
} from '@mui/material'
import { useUIContext } from '../store/UIContext'
import PersonAddIcon from '@mui/icons-material/PersonAdd'
import EditIcon from '@mui/icons-material/Edit'
import PageHeader from '../components/common/PageHeader'
import ConfirmDialog from '../components/common/ConfirmDialog'
import { usersApi } from '../api/users'
import { projectsApi } from '../api/projects'
import type { User, UserRole, Project } from '../types'
import { ROLE_LABELS } from '../utils/constants'
import { formatDate } from '../utils/dateUtils'
import { useAuth } from '../hooks/useAuth'

const UserManagePage: React.FC = () => {
  const { isAdmin, user: currentUser } = useAuth()
  const { showSnackbar } = useUIContext()
  const [users, setUsers] = useState<User[]>([])
  const [projects, setProjects] = useState<Project[]>([])
  const [dialogOpen, setDialogOpen] = useState(false)
  const [newUser, setNewUser] = useState({ username: '', password: '', full_name: '', role: 'technician' as UserRole })
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [projectsError, setProjectsError] = useState('')
  const [projectsLoading, setProjectsLoading] = useState(true)
  const usersRequest = useRef(0), projectsRequest = useRef(0)
  const [creating, setCreating] = useState(false)
  const [roleFilter, setRoleFilter] = useState('all')
  const [more, setMore] = useState<{ anchor: HTMLElement; user: User } | null>(null)
  const [editOpen, setEditOpen] = useState(false)
  const [editTarget, setEditTarget] = useState<User | null>(null)
  const [editForm, setEditForm] = useState<{ full_name: string; role: UserRole; is_active: boolean }>({ full_name: '', role: 'technician', is_active: true })
  const [editProjectIds, setEditProjectIds] = useState<string[]>([])
  const [savingEdit, setSavingEdit] = useState(false)
  const [search, setSearch] = useState('')
  const [pwdTarget, setPwdTarget] = useState<User | null>(null)
  const [pwdValue, setPwdValue] = useState('')
  const [savingPwd, setSavingPwd] = useState(false)
  const pwdRequest = useRef(0)
  const activePasswordTarget = useRef('')
  activePasswordTarget.current = pwdTarget?.id || ''
  const activeEditTarget = useRef('')
  activeEditTarget.current = editTarget?.id || ''
  const [deleteTarget, setDeleteTarget] = useState<User | null>(null)

  const loadUsers = useCallback(async () => {
    const request = ++usersRequest.current
    setLoading(true); setError('')
    try { const rows = await usersApi.listAll(); if (request === usersRequest.current) setUsers(rows) }
    catch (e: any) { if (request === usersRequest.current) { setUsers([]); setError(e?.message || '账号列表加载失败，请重试。') } }
    finally { if (request === usersRequest.current) setLoading(false) }
  }, [])

  const loadProjects = useCallback(async () => {
    const request = ++projectsRequest.current
    setProjectsLoading(true); setProjectsError('')
    try {
      const res = await projectsApi.list(undefined, true)
      if (request === projectsRequest.current) setProjects(res.data || [])
    } catch {
      if (request === projectsRequest.current) { setProjects([]); setProjectsError('项目候选加载失败，权限修改暂不可保存。') }
    } finally { if (request === projectsRequest.current) setProjectsLoading(false) }
  }, [])

  useEffect(() => { void loadUsers(); void loadProjects(); return () => { ++usersRequest.current; ++projectsRequest.current } }, [loadUsers, loadProjects])

  const handleCreate = async () => {
    if (creating) return
    if (!newUser.username.trim() || !newUser.password.trim() || !newUser.full_name.trim()) {
      showSnackbar('用户名、密码、姓名均为必填', 'warning')
      return
    }
    if (newUser.password.length < 6) {
      showSnackbar('密码至少 6 个字符', 'warning')
      return
    }
    setCreating(true)
    try {
      await usersApi.create(newUser)
      setDialogOpen(false)
      setNewUser({ username: '', password: '', full_name: '', role: 'technician' })
      showSnackbar(`用户「${newUser.username}」创建成功，请在「权限与项目」中分配项目`, 'success')
      loadUsers()
    } catch (err: any) {
      const msg = err?.response?.data?.message || err?.message || '创建失败'
      showSnackbar(msg, 'error')
    } finally { setCreating(false) }
  }

  const openEdit = (u: User) => {
    if (savingEdit) return
    setEditTarget(u)
    setEditForm({ full_name: u.full_name, role: u.role, is_active: u.is_active })
    setEditProjectIds(u.project_ids ?? (u.project_id ? [u.project_id] : []))
    setEditOpen(true)
  }

  const handleEditSave = async () => {
    if (!editTarget || savingEdit || projectsLoading || projectsError) return
    const scope = activeEditTarget.current
    // 防护：不能禁用当前登录账号，避免锁死自己
    if (editTarget.id === currentUser?.id && !editForm.is_active) {
      alert('不能禁用当前登录的账号')
      return
    }
    setSavingEdit(true)
    try {
      await usersApi.update(editTarget.id, {
        full_name: editForm.full_name,
        role: editForm.role,
        is_active: editForm.is_active,
        project_ids: editProjectIds,
      })
      if (scope !== activeEditTarget.current) return
      setUsers((prev) => prev.map((x) => (x.id === editTarget.id ? { ...x, full_name: editForm.full_name, role: editForm.role, is_active: editForm.is_active, project_ids: editProjectIds, project_id: editProjectIds[0] || null } : x)))
      setEditOpen(false)
    } catch (err: any) {
      alert(err?.message || '更新失败')
    } finally {
      setSavingEdit(false)
    }
  }

  if (!isAdmin) {
    return <Box><Typography sx={{ color: '#5A6675' }}>仅管理员可访问用户管理</Typography></Box>
  }

  /** 按关键词过滤（用户名 / 姓名）并按角色分组排序，得到统一列表 */
  const roleOrder = Object.keys(ROLE_LABELS)
  const filteredUsers = users
    .filter((u) => {
      if (roleFilter !== 'all' && u.role !== roleFilter) return false
      const kw = search.trim().toLowerCase()
      if (!kw) return true
      return (
        u.username.toLowerCase().includes(kw) ||
        u.full_name.toLowerCase().includes(kw)
      )
    })
    .sort((a, b) => {
      const ia = roleOrder.indexOf(a.role)
      const ib = roleOrder.indexOf(b.role)
      if (ia !== ib) return ia - ib
      return a.username.localeCompare(b.username)
    })

  return (
    <Box>
      <PageHeader title="用户管理" subtitle="明确岗位权限与项目归属，统一维护账号"
        action={<Button variant="contained" startIcon={<PersonAddIcon />} onClick={() => setDialogOpen(true)}>创建用户</Button>}
      />

      <Paper variant="outlined" sx={{ p: 2, mb: 2 }}>
        <Stack direction="row" gap={1.5} alignItems="center" flexWrap="wrap">
          <Box sx={{ flex: 1, minWidth: 160 }}><Typography fontWeight={700}>项目成员账号</Typography><Typography variant="body2" color="text.secondary">{users.length} 名用户 · {users.filter(u => u.is_active).length} 名启用</Typography></Box>
          <TextField label="搜索账号" placeholder="用户名或姓名" value={search} onChange={e => setSearch(e.target.value)} sx={{ width: 220 }} />
          <TextField select label="岗位角色" value={roleFilter} onChange={e => setRoleFilter(e.target.value)} sx={{ width: 160 }}><MenuItem value="all">全部角色</MenuItem>{Object.entries(ROLE_LABELS).map(([key, label]) => <MenuItem key={key} value={key}>{label}</MenuItem>)}</TextField>
        </Stack>
      </Paper>
      {error && <Alert severity="error" action={<Button onClick={loadUsers}>重试</Button>} sx={{ mb: 2 }}>{error}</Alert>}
      {projectsError && <Alert severity="error" action={<Button disabled={projectsLoading} onClick={() => void loadProjects()}>重读项目候选</Button>} sx={{ mb: 2 }}>{projectsError}</Alert>}
      {loading ? <Box sx={{ p: 4, textAlign: 'center' }}><CircularProgress size={24} /></Box> : <TableContainer component={Paper} variant="outlined">
        <Table size="small"><TableHead><TableRow><TableCell>账号与姓名</TableCell><TableCell>岗位角色</TableCell><TableCell>账号状态</TableCell><TableCell>归属项目</TableCell><TableCell>创建时间</TableCell><TableCell align="right">操作</TableCell></TableRow></TableHead><TableBody>
          {filteredUsers.map(u => <TableRow key={u.id} hover>
            <TableCell><Typography variant="body2" fontWeight={700}>{u.full_name || u.username}</Typography><Typography variant="caption" color="text.secondary">{u.username}{u.id === currentUser?.id ? ' · 当前账号' : ''}</Typography></TableCell>
            <TableCell><Chip size="small" variant="outlined" label={ROLE_LABELS[u.role]} /></TableCell><TableCell><Chip size="small" color={u.is_active ? 'success' : 'default'} variant="outlined" label={u.is_active ? '启用' : '禁用'} /></TableCell>
            <TableCell sx={{ maxWidth: 300 }}><Stack direction="row" gap={0.5} flexWrap="wrap">{(u.project_ids || []).length ? (u.project_ids || []).map(id => <Chip key={id} size="small" variant="outlined" label={projects.find(p => p.id === id)?.name || '项目未加载'} />) : <Typography variant="body2" color={u.role === 'admin' ? 'text.secondary' : 'warning.main'}>{u.role === 'admin' ? '系统管理员按权限访问' : '未分配项目'}</Typography>}</Stack></TableCell>
            <TableCell>{formatDate(u.created_at)}</TableCell>
            <TableCell align="right"><Stack direction="row" gap={0.5} justifyContent="flex-end"><Button size="small" startIcon={<EditIcon />} onClick={() => openEdit(u)}>权限与项目</Button><Button size="small" aria-label={`更多操作 ${u.username}`} onClick={e => setMore({ anchor: e.currentTarget, user: u })}>更多</Button></Stack></TableCell>
          </TableRow>)}
          {filteredUsers.length === 0 && <TableRow><TableCell colSpan={6} align="center" sx={{ py: 4 }}>{search.trim() || roleFilter !== 'all' ? '没有匹配的账号' : '暂无账号'}</TableCell></TableRow>}
        </TableBody></Table>
      </TableContainer>}
      <Menu anchorEl={more?.anchor || null} open={!!more} onClose={() => setMore(null)}><MenuItem onClick={() => { if (more) { setPwdTarget(more.user); setPwdValue('') }; setMore(null) }}>重置密码</MenuItem><MenuItem disabled={more?.user.id === currentUser?.id} sx={{ color: 'error.main' }} onClick={() => { if (more) setDeleteTarget(more.user); setMore(null) }}>删除账号</MenuItem></Menu>

      <Dialog open={dialogOpen} onClose={() => !creating && setDialogOpen(false)} maxWidth="sm" fullWidth>
        <DialogTitle sx={{ color: '#1F2933' }}>创建用户</DialogTitle>
        <DialogContent>
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, mt: 1 }}>
            <TextField disabled={creating} label="用户名" value={newUser.username} onChange={(e) => setNewUser({ ...newUser, username: e.target.value })} />
            <TextField disabled={creating} label="密码" type="password" value={newUser.password} onChange={(e) => setNewUser({ ...newUser, password: e.target.value })} />
            <TextField disabled={creating} label="姓名" value={newUser.full_name} onChange={(e) => setNewUser({ ...newUser, full_name: e.target.value })} />
            <FormControl disabled={creating}>
              <InputLabel>角色</InputLabel>
              <Select value={newUser.role} onChange={(e) => setNewUser({ ...newUser, role: e.target.value as UserRole })} label="角色">
                {Object.entries(ROLE_LABELS).map(([k, v]) => <MenuItem key={k} value={k}>{v}</MenuItem>)}
              </Select>
            </FormControl>
          </Box>
        </DialogContent>
        <DialogActions>
          <Button disabled={creating} onClick={() => setDialogOpen(false)}>取消</Button>
          <Button variant="contained" disabled={creating} onClick={handleCreate}>{creating ? '创建中…' : '创建'}</Button>
        </DialogActions>
      </Dialog>

      <Dialog open={editOpen} onClose={() => !savingEdit && setEditOpen(false)} maxWidth="sm" fullWidth>
        <DialogTitle sx={{ color: '#1F2933' }}>权限与项目{editTarget ? ` · ${editTarget.username}` : ''}</DialogTitle>
        <DialogContent>
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, mt: 1 }}>
            <Typography variant="subtitle2" fontWeight={700}>岗位与账号状态</Typography>
            <TextField disabled={savingEdit} label="姓名" value={editForm.full_name} onChange={(e) => setEditForm({ ...editForm, full_name: e.target.value })} />
            <FormControl disabled={savingEdit}>
              <InputLabel>角色</InputLabel>
              <Select value={editForm.role} onChange={(e) => setEditForm({ ...editForm, role: e.target.value as UserRole })} label="角色">
                {Object.entries(ROLE_LABELS).map(([k, v]) => <MenuItem key={k} value={k}>{v}</MenuItem>)}
              </Select>
            </FormControl>
            <FormControlLabel
              control={<Switch disabled={savingEdit} checked={editForm.is_active} onChange={(e) => setEditForm({ ...editForm, is_active: e.target.checked })} />}
              label={editForm.is_active ? '已启用' : '已禁用'}
            />
            <Box sx={{ pt: 2, borderTop: '1px solid', borderColor: 'divider' }}><Typography variant="subtitle2" fontWeight={700}>项目访问范围</Typography><Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>岗位决定能办理什么，项目归属决定在哪些项目办理。修改后点击保存统一生效。</Typography></Box>
            <Autocomplete
              disabled={savingEdit || projectsLoading || !!projectsError}
              multiple
              size="small"
              options={projects}
              value={projects.filter((p) => editProjectIds.includes(p.id))}
              getOptionLabel={(p) => `${p.name}（${p.code}）`}
              isOptionEqualToValue={(opt, val) => opt.id === val.id}
              onChange={(_e, newVal) => setEditProjectIds([...editProjectIds.filter(id => !projects.some(p => p.id === id)), ...newVal.map(p => p.id)])}
              renderTags={(value, getTagProps) =>
                value.map((p, idx) => (
                  <Chip {...getTagProps({ index: idx })} key={p.id} label={p.name} size="small" />
                ))
              }
              renderInput={(params) => <TextField {...params} label="归属项目" placeholder="选择项目…" />}
              noOptionsText="无可用项目"
            />
            {projectsError && <Alert severity="error" action={<Button disabled={projectsLoading} onClick={() => void loadProjects()}>重读项目候选</Button>}>{projectsError}</Alert>}
            {editProjectIds.some(id => !projects.some(p => p.id === id)) && <Alert severity="warning">部分原项目未取得候选，保存时保留其归属：{editProjectIds.filter(id => !projects.some(p => p.id === id)).join('、')}</Alert>}
          </Box>
        </DialogContent>
        <DialogActions>
          <Button disabled={savingEdit} onClick={() => setEditOpen(false)}>取消</Button>
          <Button variant="contained" onClick={handleEditSave} disabled={savingEdit || projectsLoading || !!projectsError}>{savingEdit ? '保存中…' : '保存'}</Button>
        </DialogActions>
      </Dialog>

      {/* 重置密码（替换原生 prompt） */}
      <Dialog open={!!pwdTarget} onClose={() => !savingPwd && setPwdTarget(null)} maxWidth="xs" fullWidth>
        <DialogTitle sx={{ color: '#1F2933' }}>
          重置密码{ pwdTarget ? ` · ${pwdTarget.username}` : ''}
        </DialogTitle>
        <DialogContent>
          <TextField
            fullWidth
            disabled={savingPwd}
            label="新密码"
            type="password"
            value={pwdValue}
            onChange={(e) => setPwdValue(e.target.value)}
            placeholder="输入新密码"
            sx={{ mt: 1 }}
          />
        </DialogContent>
        <DialogActions>
          <Button disabled={savingPwd} onClick={() => setPwdTarget(null)}>取消</Button>
          <Button
            variant="contained"
            disabled={!pwdValue || savingPwd}
            onClick={async () => {
              if (!pwdTarget || !pwdValue || savingPwd) return
              const scope = activePasswordTarget.current
              const ticket = ++pwdRequest.current
              setSavingPwd(true)
              try {
                await usersApi.resetPassword(pwdTarget.id, pwdValue)
                if (ticket !== pwdRequest.current || scope !== activePasswordTarget.current) return
                showSnackbar(`已重置「${pwdTarget.username}」的密码`, 'success')
                setPwdTarget(null)
              } catch (err: any) {
                if (ticket !== pwdRequest.current || scope !== activePasswordTarget.current) return
                showSnackbar(err?.response?.data?.message || err?.message || '重置密码失败', 'error')
              } finally {
                if (ticket === pwdRequest.current) setSavingPwd(false)
              }
            }}
          >
            {savingPwd ? '重置中…' : '确认重置'}
          </Button>
        </DialogActions>
      </Dialog>

      {/* 删除用户确认（替换原生 confirm） */}
      <ConfirmDialog
        open={!!deleteTarget}
        title="删除用户"
        content={`确认删除用户「${deleteTarget?.username}」(${deleteTarget?.full_name})？此操作不可撤销。`}
        confirmText="删除"
        cancelText="取消"
        confirmColor="error"
        onConfirm={async () => {
          if (!deleteTarget) return
          try {
            await usersApi.delete(deleteTarget.id)
            showSnackbar(`已删除用户「${deleteTarget.username}」`, 'success')
            setDeleteTarget(null)
            loadUsers()
          } catch (err: any) {
            showSnackbar(err?.response?.data?.message || err?.message || '删除失败', 'error')
            setDeleteTarget(null)
          }
        }}
        onCancel={() => setDeleteTarget(null)}
      />

    </Box>
  )
}

export default UserManagePage
