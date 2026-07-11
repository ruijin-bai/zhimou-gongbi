/** SettingsPage — 系统设置 */
import React, { useState, useEffect, useCallback } from 'react'
import { Box, Card, CardContent, Typography, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Paper, Button, Chip, Dialog, DialogTitle, DialogContent, DialogActions, TextField, MenuItem, FormControl, InputLabel, Select } from '@mui/material'
import PersonAddIcon from '@mui/icons-material/PersonAdd'
import PageHeader from '../components/common/PageHeader'
import { usersApi } from '../api/users'
import type { User, UserRole } from '../types'
import { ROLE_LABELS } from '../utils/constants'
import { formatDate } from '../utils/dateUtils'
import { useAuth } from '../hooks/useAuth'

const SettingsPage: React.FC = () => {
  const { isAdmin } = useAuth()
  const [users, setUsers] = useState<User[]>([])
  const [dialogOpen, setDialogOpen] = useState(false)
  const [newUser, setNewUser] = useState({ username: '', password: '', full_name: '', role: 'technician' as UserRole })

  const loadUsers = useCallback(async () => {
    const res = await usersApi.list(1, 100)
    setUsers(res.data?.items || [])
  }, [])

  useEffect(() => { loadUsers() }, [loadUsers])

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

  if (!isAdmin) {
    return <Box><Typography sx={{ color: '#5A6675' }}>仅管理员可访问系统设置</Typography></Box>
  }

  return (
    <Box>
      <PageHeader title="系统设置" subtitle="用户管理与系统配置"
        action={<Button variant="contained" startIcon={<PersonAddIcon />} onClick={() => setDialogOpen(true)}>创建用户</Button>}
      />
      <Card>
        <CardContent>
          <Typography variant="h6" sx={{ mb: 2, color: '#1F2933' }}>用户管理</Typography>
          <TableContainer component={Paper} sx={{ bgcolor: '#FFFFFF' }}>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>用户名</TableCell>
                  <TableCell>姓名</TableCell>
                  <TableCell>角色</TableCell>
                  <TableCell>状态</TableCell>
                  <TableCell>创建时间</TableCell>
                  <TableCell>操作</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {users.map((u) => (
                  <TableRow key={u.id} hover>
                    <TableCell sx={{ color: '#1F2933' }}>{u.username}</TableCell>
                    <TableCell sx={{ color: '#5A6675' }}>{u.full_name}</TableCell>
                    <TableCell><Chip label={ROLE_LABELS[u.role]} size="small" sx={{ bgcolor: '#EEF2F6', color: '#3D83BD' }} /></TableCell>
                    <TableCell><Chip label={u.is_active ? '启用' : '禁用'} size="small" sx={{ bgcolor: u.is_active ? 'rgba(46,125,91,0.12)' : 'rgba(192,57,43,0.12)', color: u.is_active ? '#2E7D5B' : '#C0392B' }} /></TableCell>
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
