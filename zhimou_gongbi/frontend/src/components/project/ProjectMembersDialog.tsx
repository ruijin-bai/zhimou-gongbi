/** Multi-project membership; read complete authorized user pages before modifying. */
import React, { useState, useEffect, useCallback, useRef } from 'react'
import { Dialog, DialogTitle, DialogContent, DialogActions, Button, Box, Typography, List, ListItem, ListItemText, IconButton, Alert, CircularProgress, MenuItem, Select, FormControl, InputLabel } from '@mui/material'
import PersonAddIcon from '@mui/icons-material/PersonAdd'
import PersonRemoveIcon from '@mui/icons-material/PersonRemove'
import { usersApi } from '../../api/users'
import { ROLE_LABELS } from '../../utils/constants'
import type { Project, User } from '../../types'

interface Props { open: boolean; project: Project | null; onClose: () => void; onSaved: () => void }
const projectIds = (user: User) => user.project_ids ?? (user.project_id ? [user.project_id] : [])

const ProjectMembersDialog: React.FC<Props> = ({ open, project, onClose, onSaved }) => {
  const [assigned, setAssigned] = useState<User[]>([])
  const [candidates, setCandidates] = useState<User[]>([])
  const [selected, setSelected] = useState('')
  const [loading, setLoading] = useState(false)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [ready, setReady] = useState(false)
  const epoch = useRef(0), busy = useRef(false)

  const load = useCallback(async () => {
    if (!open || !project) return
    const request = ++epoch.current
    setReady(false); setError(''); setLoading(true)
    try {
      const all = await usersApi.listAll()
      if (request !== epoch.current) return
      const members = all.filter(user => user.role !== 'admin' && projectIds(user).includes(project.id))
      const available = all.filter(user => user.is_active && user.role !== 'admin' && !projectIds(user).includes(project.id))
      setAssigned(members); setCandidates(available); setSelected(available[0]?.id || ''); setReady(true)
    } catch (e: any) {
      if (request === epoch.current) { setAssigned([]); setCandidates([]); setSelected(''); setError(e?.message || '成员加载失败，请重试') }
    } finally { if (request === epoch.current) setLoading(false) }
  }, [open, project])

  useEffect(() => {
    setAssigned([]); setCandidates([]); setSelected(''); setReady(false); setError('')
    void load()
    return () => { ++epoch.current }
  }, [load])

  const changeMember = async (userId: string, add: boolean) => {
    if (!project || !ready || busy.current) return
    const user = (add ? candidates : assigned).find(item => item.id === userId)
    if (!user) return
    busy.current = true; setBusyId(userId); setError('')
    try {
      const existing = projectIds(user)
      await usersApi.update(userId, { project_ids: add ? [...new Set([...existing, project.id])] : existing.filter(id => id !== project.id) })
      await load()
      onSaved()
    } catch (e: any) { setError(e?.message || '成员修改失败，请重试') }
    finally { busy.current = false; setBusyId(null) }
  }

  return <Dialog open={open} onClose={() => { if (!busy.current) onClose() }} disableEscapeKeyDown={!!busyId} maxWidth="sm" fullWidth>
    <DialogTitle>成员管理 · {project?.name}</DialogTitle>
    <DialogContent>
      {error && <Alert severity="error" sx={{ mt: 1 }} action={!ready && <Button disabled={loading || !!busyId} onClick={() => void load()}>重读成员</Button>}>{error}</Alert>}
      {loading ? <Box sx={{ display: 'flex', justifyContent: 'center', py: 4 }}><CircularProgress size={28} /></Box> : ready && <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, mt: 1 }}>
        <Typography variant="subtitle2">已分配成员（{assigned.length}）</Typography>
        {!assigned.length && <Typography variant="body2" color="text.secondary">暂无成员</Typography>}
        <List dense sx={{ bgcolor: '#F4F6F9' }}>{assigned.map(user => <ListItem key={user.id} secondaryAction={<IconButton edge="end" onClick={() => void changeMember(user.id, false)} disabled={!!busyId} aria-label={`移出本项目 ${user.full_name}`} title="移出本项目，保留其他项目归属"><PersonRemoveIcon fontSize="small" /></IconButton>}><ListItemText primary={user.full_name} secondary={`${user.username} · ${ROLE_LABELS[user.role]}`} /></ListItem>)}</List>
        <Typography variant="subtitle2">添加成员</Typography>
        {!candidates.length ? <Typography variant="body2" color="text.secondary">无可添加的用户</Typography> : <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
          <FormControl sx={{ flex: 1, minWidth: 0 }} size="small"><InputLabel>选择用户</InputLabel><Select label="选择用户" value={selected} disabled={!!busyId} onChange={e => setSelected(e.target.value)}>{candidates.map(user => <MenuItem key={user.id} value={user.id}>{user.full_name}（{user.username} · {ROLE_LABELS[user.role]}）</MenuItem>)}</Select></FormControl>
          <Button variant="contained" startIcon={<PersonAddIcon />} disabled={!selected || !!busyId} onClick={() => void changeMember(selected, true)}>加入</Button>
        </Box>}
        <Typography variant="caption" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>加入或移出只修改本项目归属，保留其他项目权限；没有任何项目归属的用户需重新分配。</Typography>
      </Box>}
    </DialogContent>
    <DialogActions><Button disabled={!!busyId} onClick={onClose}>关闭</Button></DialogActions>
  </Dialog>
}
export default ProjectMembersDialog
