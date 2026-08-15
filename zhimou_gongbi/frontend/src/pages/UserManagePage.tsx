/** UserManagePage — 系统管理 · 用户管理（统一列表展示；创建用户 / 归属项目 / 重置密码） */
import React, { useState, useEffect, useCallback } from 'react'
import {
  Box, Typography, Table, TableBody, TableCell, TableContainer,
  TableHead, TableRow, Paper, Button, Chip, Dialog, DialogTitle, DialogContent,
  DialogActions, TextField, MenuItem, FormControl, InputLabel, Select, Switch, FormControlLabel,
  Autocomplete, Snackbar, Alert,
} from '@mui/material'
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
  const [users, setUsers] = useState<User[]>([])
  const [projects, setProjects] = useState<Project[]>([])
  const [dialogOpen, setDialogOpen] = useState(false)
  const [newUser, setNewUser] = useState({ username: '', password: '', full_name: '', role: 'technician' as UserRole })
  const [savingProjectId, setSavingProjectId] = useState<string | null>(null)
  const [editOpen, setEditOpen] = useState(false)
  const [editTarget, setEditTarget] = useState<User | null>(null)
  const [editForm, setEditForm] = useState<{ full_name: string; role: UserRole; is_active: boolean }>({ full_name: '', role: 'technician', is_active: true })
  const [editProjectIds, setEditProjectIds] = useState<string[]>([])
  const [savingEdit, setSavingEdit] = useState(false)
  const [snackbar, setSnackbar] = useState<{ open: boolean; msg: string; severity: 'success' | 'error' | 'warning' | 'info' }>({
    open: false,
    msg: '',
    severity: 'success',
  })
  const [search, setSearch] = useState('')
  const [pwdTarget, setPwdTarget] = useState<User | null>(null)
  const [pwdValue, setPwdValue] = useState('')
  const [savingPwd, setSavingPwd] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState<User | null>(null)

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

  const handleProjectChange = async (u: User, projectIds: string[]) => {
    setSavingProjectId(u.id)
    try {
      await usersApi.update(u.id, { project_ids: projectIds })
      setUsers((prev) => prev.map((x) => (x.id === u.id ? { ...x, project_ids: projectIds, project_id: projectIds[0] || null } : x)))
    } catch (err: any) {
      alert(err?.message || '更新归属项目失败')
    } finally {
      setSavingProjectId(null)
    }
  }

  useEffect(() => { loadUsers(); loadProjects() }, [loadUsers, loadProjects])

  const handleCreate = async () => {
    if (!newUser.username.trim() || !newUser.password.trim() || !newUser.full_name.trim()) {
      setSnackbar({ open: true, msg: '用户名、密码、姓名均为必填', severity: 'warning' })
      return
    }
    if (newUser.password.length < 6) {
      setSnackbar({ open: true, msg: '密码至少 6 个字符', severity: 'warning' })
      return
    }
    try {
      await usersApi.create(newUser)
      setDialogOpen(false)
      setNewUser({ username: '', password: '', full_name: '', role: 'technician' })
      setSnackbar({ open: true, msg: `用户「${newUser.username}」创建成功`, severity: 'success' })
      loadUsers()
    } catch (err: any) {
      const msg = err?.response?.data?.message || err?.message || '创建失败'
      setSnackbar({ open: true, msg, severity: 'error' })
    }
  }

  const openEdit = (u: User) => {
    setEditTarget(u)
    setEditForm({ full_name: u.full_name, role: u.role, is_active: u.is_active })
    setEditProjectIds(u.project_ids || [])
    setEditOpen(true)
  }

  const handleEditSave = async () => {
    if (!editTarget) return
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
      <PageHeader title="用户管理" subtitle="账号 / 角色 / 归属项目 / 密码"
        action={<Button variant="contained" startIcon={<PersonAddIcon />} onClick={() => setDialogOpen(true)}>创建用户</Button>}
      />

      <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1.5, gap: 2 }}>
        <Typography variant="body2" sx={{ color: '#5A6675' }}>
          共 {users.length} 名用户{search.trim() ? `（匹配 ${filteredUsers.length} 名）` : ''}
        </Typography>
        <TextField
          size="small"
          placeholder="搜索用户名或姓名"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          sx={{ width: 240, bgcolor: '#FFFFFF', '& .MuiOutlinedInput-root': { borderRadius: 1 } }}
        />
      </Box>

      <TableContainer
        component={Paper}
        sx={{ border: '1px solid #E3E8EF', borderRadius: 1, boxShadow: 'none', bgcolor: '#FFFFFF' }}
      >
        <Table size="small">
          <TableHead>
            <TableRow sx={{ '& .MuiTableCell-head': { bgcolor: '#F5F7FA', color: '#5A6675', fontWeight: 600, borderBottom: '1px solid #E3E8EF' } }}>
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
            {filteredUsers.map((u) => (
              <TableRow key={u.id} hover>
                <TableCell sx={{ color: '#1F2933' }}>{u.username}</TableCell>
                <TableCell sx={{ color: '#5A6675' }}>{u.full_name}</TableCell>
                <TableCell><Chip label={ROLE_LABELS[u.role]} size="small" sx={{ bgcolor: '#EEF2F6', color: '#3D83BD' }} /></TableCell>
                <TableCell><Chip label={u.is_active ? '启用' : '禁用'} size="small" sx={{ bgcolor: u.is_active ? 'rgba(46,125,91,0.12)' : 'rgba(192,57,43,0.12)', color: u.is_active ? '#2E7D5B' : '#C0392B' }} /></TableCell>
                <TableCell sx={{ minWidth: 240 }}>
                  <Autocomplete
                    multiple
                    size="small"
                    options={projects}
                    value={projects.filter((p) => (u.project_ids || []).includes(p.id))}
                    getOptionLabel={(p) => `${p.name}（${p.code}）`}
                    isOptionEqualToValue={(opt, val) => opt.id === val.id}
                    onChange={(_e, newVal) => handleProjectChange(u, newVal.map((p) => p.id))}
                    disabled={savingProjectId === u.id}
                    renderTags={(value, getTagProps) =>
                      value.map((p, idx) => (
                        <Chip
                          {...getTagProps({ index: idx })}
                          key={p.id}
                          label={p.name}
                          size="small"
                          sx={{ maxWidth: 120, '& .MuiChip-label': { overflow: 'hidden', textOverflow: 'ellipsis' } }}
                        />
                      ))
                    }
                    renderInput={(params) => <TextField {...params} placeholder="选择项目…" />}
                    noOptionsText="无可用项目"
                  />
                </TableCell>
                <TableCell sx={{ color: '#5A6675' }}>{formatDate(u.created_at)}</TableCell>
                <TableCell>
                  <Button size="small" startIcon={<EditIcon />} onClick={() => openEdit(u)}>编辑</Button>
                  <Button size="small" onClick={() => { setPwdTarget(u); setPwdValue('') }}>重置密码</Button>
                  <Button
                    size="small"
                    color="error"
                    disabled={u.id === currentUser?.id}
                    onClick={() => setDeleteTarget(u)}
                  >
                    删除
                  </Button>
                </TableCell>
              </TableRow>
            ))}
            {filteredUsers.length === 0 && (
              <TableRow>
                <TableCell colSpan={7} align="center" sx={{ color: '#5A6675', py: 4 }}>
                  {search.trim() ? '无匹配的用户' : '暂无用户'}
                </TableCell>
              </TableRow>
            )}
          </TableBody>
        </Table>
      </TableContainer>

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

      <Dialog open={editOpen} onClose={() => setEditOpen(false)} maxWidth="md" fullWidth>
        <DialogTitle sx={{ color: '#1F2933' }}>编辑用户{editTarget ? ` · ${editTarget.username}` : ''}</DialogTitle>
        <DialogContent>
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, mt: 1 }}>
            <TextField label="姓名" value={editForm.full_name} onChange={(e) => setEditForm({ ...editForm, full_name: e.target.value })} />
            <FormControl>
              <InputLabel>角色</InputLabel>
              <Select value={editForm.role} onChange={(e) => setEditForm({ ...editForm, role: e.target.value as UserRole })} label="角色">
                {Object.entries(ROLE_LABELS).map(([k, v]) => <MenuItem key={k} value={k}>{v}</MenuItem>)}
              </Select>
            </FormControl>
            <FormControlLabel
              control={<Switch checked={editForm.is_active} onChange={(e) => setEditForm({ ...editForm, is_active: e.target.checked })} />}
              label={editForm.is_active ? '已启用' : '已禁用'}
            />
            <Autocomplete
              multiple
              size="small"
              options={projects}
              value={projects.filter((p) => editProjectIds.includes(p.id))}
              getOptionLabel={(p) => `${p.name}（${p.code}）`}
              isOptionEqualToValue={(opt, val) => opt.id === val.id}
              onChange={(_e, newVal) => setEditProjectIds(newVal.map((p) => p.id))}
              renderTags={(value, getTagProps) =>
                value.map((p, idx) => (
                  <Chip {...getTagProps({ index: idx })} key={p.id} label={p.name} size="small" />
                ))
              }
              renderInput={(params) => <TextField {...params} label="归属项目" placeholder="选择项目…" />}
              noOptionsText="无可用项目"
            />
          </Box>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setEditOpen(false)}>取消</Button>
          <Button variant="contained" onClick={handleEditSave} disabled={savingEdit}>{savingEdit ? '保存中…' : '保存'}</Button>
        </DialogActions>
      </Dialog>

      {/* 重置密码（替换原生 prompt） */}
      <Dialog open={!!pwdTarget} onClose={() => setPwdTarget(null)} maxWidth="xs" fullWidth>
        <DialogTitle sx={{ color: '#1F2933' }}>
          重置密码{ pwdTarget ? ` · ${pwdTarget.username}` : ''}
        </DialogTitle>
        <DialogContent>
          <TextField
            fullWidth
            label="新密码"
            type="password"
            value={pwdValue}
            onChange={(e) => setPwdValue(e.target.value)}
            placeholder="输入新密码"
            sx={{ mt: 1 }}
          />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setPwdTarget(null)}>取消</Button>
          <Button
            variant="contained"
            disabled={!pwdValue || savingPwd}
            onClick={async () => {
              if (!pwdTarget || !pwdValue) return
              setSavingPwd(true)
              try {
                await usersApi.resetPassword(pwdTarget.id, pwdValue)
                setSnackbar({ open: true, msg: `已重置「${pwdTarget.username}」的密码`, severity: 'success' })
                setPwdTarget(null)
              } catch (err: any) {
                setSnackbar({ open: true, msg: err?.response?.data?.message || err?.message || '重置密码失败', severity: 'error' })
              } finally {
                setSavingPwd(false)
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
            setSnackbar({ open: true, msg: `已删除用户「${deleteTarget.username}」`, severity: 'success' })
            setDeleteTarget(null)
            loadUsers()
          } catch (err: any) {
            setSnackbar({ open: true, msg: err?.response?.data?.message || err?.message || '删除失败', severity: 'error' })
            setDeleteTarget(null)
          }
        }}
        onCancel={() => setDeleteTarget(null)}
      />

      <Snackbar
        open={snackbar.open}
        autoHideDuration={4000}
        onClose={() => setSnackbar((s) => ({ ...s, open: false }))}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}
      >
        <Alert
          severity={snackbar.severity}
          onClose={() => setSnackbar((s) => ({ ...s, open: false }))}
          sx={{ width: '100%' }}
        >
          {snackbar.msg}
        </Alert>
      </Snackbar>
    </Box>
  )
}

export default UserManagePage
