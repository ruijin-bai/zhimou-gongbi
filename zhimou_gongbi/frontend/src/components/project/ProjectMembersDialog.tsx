/**
 * ProjectMembersDialog — 成员分配弹窗
 * 通过 GET/PATCH /users 的 project_id 实现：加入 = 设 project_id；移除 = 置 NULL。
 * 仅 admin 可用（页面入口已限制）。admin 自身不参与归属。
 */
import React, { useState, useEffect, useCallback } from 'react'
import {
  Dialog, DialogTitle, DialogContent, DialogActions, Button, Box, Typography,
  List, ListItem, ListItemText, IconButton, Chip, CircularProgress, MenuItem, Select, FormControl, InputLabel,
} from '@mui/material'
import PersonAddIcon from '@mui/icons-material/PersonAdd'
import PersonRemoveIcon from '@mui/icons-material/PersonRemove'
import { usersApi } from '../../api/users'
import { ROLE_LABELS } from '../../utils/constants'
import type { Project, User, UserRole } from '../../types'

interface Props {
  open: boolean
  project: Project | null
  onClose: () => void
  onSaved: () => void
}

const ProjectMembersDialog: React.FC<Props> = ({ open, project, onClose, onSaved }) => {
  const [assigned, setAssigned] = useState<User[]>([])
  const [candidates, setCandidates] = useState<User[]>([])
  const [selected, setSelected] = useState<string>('')
  const [loading, setLoading] = useState(false)
  const [busyId, setBusyId] = useState<string | null>(null)

  const load = useCallback(async () => {
    if (!project) return
    setLoading(true)
    try {
      const assignedRes = await usersApi.list(1, 200, undefined, project.id)
      const allRes = await usersApi.list(1, 200)
      const assignedList: User[] = assignedRes.data?.items || []
      const allList: User[] = allRes.data?.items || []
      const assignedIds = new Set(assignedList.map((u) => u.id))
      // 候选：非 admin 且未分配到本项目
      const candidateList = allList.filter(
        (u) => u.role !== ('admin' as UserRole) && !assignedIds.has(u.id),
      )
      setAssigned(assignedList)
      setCandidates(candidateList)
      setSelected(candidateList[0]?.id || '')
    } finally {
      setLoading(false)
    }
  }, [project])

  useEffect(() => {
    if (open && project) {
      load()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, project])

  const addMember = async (userId: string) => {
    if (!project) return
    setBusyId(userId)
    try {
      await usersApi.update(userId, { project_id: project.id })
      await load()
      onSaved()
    } finally {
      setBusyId(null)
    }
  }

  const removeMember = async (userId: string) => {
    setBusyId(userId)
    try {
      await usersApi.update(userId, { project_id: null })
      await load()
      onSaved()
    } finally {
      setBusyId(null)
    }
  }

  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle sx={{ color: '#1F2933' }}>
        成员管理 · {project?.name}
      </DialogTitle>
      <DialogContent>
        {loading ? (
          <Box sx={{ display: 'flex', justifyContent: 'center', py: 4 }}>
            <CircularProgress size={28} />
          </Box>
        ) : (
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, mt: 1 }}>
            {/* 已分配成员 */}
            <Typography variant="subtitle2" sx={{ color: '#1F2933' }}>
              已分配成员（{assigned.length}）
            </Typography>
            {assigned.length === 0 && (
              <Typography sx={{ color: '#5A6675', fontSize: 14 }}>暂无成员</Typography>
            )}
            <List dense sx={{ bgcolor: '#F4F6F9', borderRadius: 1 }}>
              {assigned.map((u) => (
                <ListItem
                  key={u.id}
                  secondaryAction={
                    <IconButton
                      edge="end"
                      onClick={() => removeMember(u.id)}
                      disabled={busyId === u.id}
                      title="移除（该用户将看不到任何项目）"
                    >
                      <PersonRemoveIcon fontSize="small" />
                    </IconButton>
                  }
                >
                  <ListItemText
                    primary={u.full_name}
                    secondary={`${u.username} · ${ROLE_LABELS[u.role]}`}
                  />
                </ListItem>
              ))}
            </List>

            {/* 添加成员 */}
            <Typography variant="subtitle2" sx={{ color: '#1F2933' }}>添加成员</Typography>
            {candidates.length === 0 ? (
              <Typography sx={{ color: '#5A6675', fontSize: 14 }}>无可添加的用户</Typography>
            ) : (
              <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
                <FormControl sx={{ flex: 1 }} size="small">
                  <InputLabel>选择用户</InputLabel>
                  <Select
                    label="选择用户"
                    value={selected}
                    onChange={(e) => setSelected(e.target.value)}
                  >
                    {candidates.map((u) => (
                      <MenuItem key={u.id} value={u.id}>
                        {u.full_name}（{u.username} · {ROLE_LABELS[u.role]}）
                      </MenuItem>
                    ))}
                  </Select>
                </FormControl>
                <Button
                  variant="contained"
                  startIcon={<PersonAddIcon />}
                  disabled={!selected || busyId !== null}
                  onClick={() => addMember(selected)}
                >
                  加入
                </Button>
              </Box>
            )}
            <Chip
              label="提示：移除后该用户 project_id 置空，将看不到任何项目，需重新分配"
              size="small"
              sx={{ alignSelf: 'flex-start', bgcolor: '#EEF2F6', color: '#5A6675' }}
            />
          </Box>
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>关闭</Button>
      </DialogActions>
    </Dialog>
  )
}

export default ProjectMembersDialog
