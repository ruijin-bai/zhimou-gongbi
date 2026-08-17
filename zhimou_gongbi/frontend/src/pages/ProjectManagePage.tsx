/**
 * ProjectManagePage — 项目管理（仅 admin 可见）
 * 项目表格 + 新建/编辑 + 删除（含 409 下挂计数拦截与 force 二次确认）+ 停用/恢复 + 成员分配
 */
import React, { useState, useEffect, useCallback } from 'react'
import {
  Box, Card, CardContent, Typography, Table, TableBody, TableCell, TableContainer,
  TableHead, TableRow, Paper, Button, Chip, Dialog, DialogTitle, DialogContent,
  DialogActions, IconButton, Tooltip, CircularProgress,
} from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import EditIcon from '@mui/icons-material/Edit'
import DeleteIcon from '@mui/icons-material/Delete'
import PeopleIcon from '@mui/icons-material/People'
import BlockIcon from '@mui/icons-material/Block'
import CheckCircleIcon from '@mui/icons-material/CheckCircle'
import PageHeader from '../components/common/PageHeader'
import { useAuth } from '../hooks/useAuth'
import { projectsApi } from '../api/projects'
import type { Project } from '../types'
import ProjectFormDialog from '../components/project/ProjectFormDialog'
import ProjectMembersDialog from '../components/project/ProjectMembersDialog'

const STATUS_LABELS: Record<string, string> = {
  active: '在建',
  completed: '完工',
  paused: '暂停',
}

const COUNT_LABELS: Record<string, string> = {
  workpoints: '分部分项',
  images: '影像',
  daily_logs: '日报',
  weekly_reports: '周报',
  monthly_reports: '月报',
}

const ProjectManagePage: React.FC<{ embedded?: boolean }> = ({ embedded = false }) => {
  const { isAdmin } = useAuth()
  const [projects, setProjects] = useState<Project[]>([])
  const [loading, setLoading] = useState(true)

  const [formOpen, setFormOpen] = useState(false)
  const [editing, setEditing] = useState<Project | null>(null)

  const [membersOpen, setMembersOpen] = useState(false)
  const [membersProject, setMembersProject] = useState<Project | null>(null)

  const [deleteTarget, setDeleteTarget] = useState<Project | null>(null)
  const [deleteCounts, setDeleteCounts] = useState<Record<string, number> | null>(null)
  const [deleteBusy, setDeleteBusy] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const res = await projectsApi.list(undefined, true)
      setProjects(res.data || [])
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { load() }, [load])

  const openCreate = () => { setEditing(null); setFormOpen(true) }
  const openEdit = (p: Project) => { setEditing(p); setFormOpen(true) }
  const openMembers = (p: Project) => { setMembersProject(p); setMembersOpen(true) }

  const toggleActive = async (p: Project) => {
    try {
      if (p.is_active) {
        await projectsApi.deactivate(p.id)
      } else {
        await projectsApi.reactivate(p.id)
      }
      load()
    } catch (e: any) {
      alert(e?.message || '操作失败')
    }
  }

  const handleDelete = async (p: Project) => {
    setDeleteTarget(p)
    setDeleteCounts(null)
    setDeleteBusy(true)
    try {
      await projectsApi.delete(p.id)
      setDeleteTarget(null)
      load()
    } catch (e: any) {
      if (e?.code === 409 && e?.data) {
        setDeleteCounts(e.data)
      } else {
        alert(e?.message || '删除失败')
        setDeleteTarget(null)
      }
    } finally {
      setDeleteBusy(false)
    }
  }

  const confirmForceDelete = async () => {
    if (!deleteTarget) return
    setDeleteBusy(true)
    try {
      await projectsApi.delete(deleteTarget.id, true)
      setDeleteTarget(null)
      setDeleteCounts(null)
      load()
    } catch (e: any) {
      alert(e?.message || '删除失败')
    } finally {
      setDeleteBusy(false)
    }
  }

  if (!isAdmin) {
    return (
      <Box>
        {!embedded && <PageHeader title="项目管理" subtitle="系统管理员项目增删与成员分配" />}
        <Card><CardContent><Typography sx={{ color: '#5A6675' }}>仅系统管理员可访问项目管理</Typography></CardContent></Card>
      </Box>
    )
  }

  return (
    <Box>
      {!embedded && <PageHeader
        title="项目管理"
        subtitle="系统管理员项目增删 / 停用 / 成员分配"
        action={<Button variant="contained" startIcon={<AddIcon />} onClick={openCreate}>新建项目</Button>}
      />}
      {embedded && <Box sx={{ display: 'flex', justifyContent: 'flex-end', mb: 2 }}>
        <Button variant="contained" startIcon={<AddIcon />} onClick={openCreate}>新建项目</Button>
      </Box>}

      <Card>
        <CardContent>
          {loading ? (
            <Box sx={{ display: 'flex', justifyContent: 'center', py: 4 }}><CircularProgress size={28} /></Box>
          ) : (
            <TableContainer component={Paper} sx={{ bgcolor: '#FFFFFF' }}>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>编号</TableCell>
                    <TableCell>名称</TableCell>
                    <TableCell>国家</TableCell>
                    <TableCell>项目经理</TableCell>
                    <TableCell>状态</TableCell>
                    <TableCell>启用</TableCell>
                    <TableCell>分部分项数</TableCell>
                    <TableCell>操作</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {projects.map((p) => (
                    <TableRow key={p.id} hover>
                      <TableCell sx={{ color: '#1F2933' }}>{p.code}</TableCell>
                      <TableCell sx={{ color: '#1F2933' }}>{p.name}</TableCell>
                      <TableCell sx={{ color: '#5A6675' }}>{p.country || '-'}</TableCell>
                      <TableCell sx={{ color: '#5A6675' }}>{p.manager || '-'}</TableCell>
                      <TableCell>
                        <Chip label={STATUS_LABELS[p.status] || p.status} size="small" sx={{ bgcolor: '#EEF2F6', color: '#3D83BD' }} />
                      </TableCell>
                      <TableCell>
                        {p.is_active ? (
                          <Chip label="启用" size="small" sx={{ bgcolor: 'rgba(46,125,91,0.12)', color: '#2E7D5B' }} />
                        ) : (
                          <Chip label="已停用" size="small" sx={{ bgcolor: 'rgba(192,57,43,0.12)', color: '#C0392B' }} />
                        )}
                      </TableCell>
                      <TableCell sx={{ color: '#5A6675' }}>{p.workpoint_count ?? 0}</TableCell>
                      <TableCell>
                        <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }}>
                          <Tooltip title="编辑"><IconButton size="small" onClick={() => openEdit(p)}><EditIcon fontSize="small" /></IconButton></Tooltip>
                          <Tooltip title={p.is_active ? '停用' : '恢复'}>
                            <IconButton size="small" onClick={() => toggleActive(p)}>
                              {p.is_active ? <BlockIcon fontSize="small" /> : <CheckCircleIcon fontSize="small" />}
                            </IconButton>
                          </Tooltip>
                          <Tooltip title="成员"><IconButton size="small" onClick={() => openMembers(p)}><PeopleIcon fontSize="small" /></IconButton></Tooltip>
                          <Tooltip title="删除"><IconButton size="small" onClick={() => handleDelete(p)}><DeleteIcon fontSize="small" /></IconButton></Tooltip>
                        </Box>
                      </TableCell>
                    </TableRow>
                  ))}
                  {projects.length === 0 && (
                    <TableRow><TableCell colSpan={8} sx={{ textAlign: 'center', color: '#5A6675' }}>暂无项目</TableCell></TableRow>
                  )}
                </TableBody>
              </Table>
            </TableContainer>
          )}
        </CardContent>
      </Card>

      {/* 新建/编辑弹窗 */}
      <ProjectFormDialog
        open={formOpen}
        initial={editing}
        onClose={() => setFormOpen(false)}
        onSaved={load}
      />

      {/* 成员分配弹窗 */}
      <ProjectMembersDialog
        open={membersOpen}
        project={membersProject}
        onClose={() => setMembersOpen(false)}
        onSaved={load}
      />

      {/* 删除确认（含 409 下挂计数） */}
      <Dialog open={!!deleteTarget} onClose={() => setDeleteTarget(null)} maxWidth="xs" fullWidth>
        <DialogTitle sx={{ color: '#1F2933' }}>删除项目</DialogTitle>
        <DialogContent>
          <Typography sx={{ color: '#1F2933' }}>
            确认删除项目「{deleteTarget?.name}」？此操作不可恢复。
          </Typography>
          {deleteCounts && (
            <Box sx={{ mt: 2, p: 1.5, bgcolor: '#FDECEA', borderRadius: 1 }}>
              <Typography sx={{ color: '#C0392B', fontSize: 14, mb: 0.5 }}>
                该项目下仍存在关联数据，无法直接删除：
              </Typography>
              {Object.entries(deleteCounts).map(([k, v]) => (
                <Typography key={k} sx={{ color: '#C0392B', fontSize: 14 }}>
                  · {COUNT_LABELS[k] || k}：{v}
                </Typography>
              ))}
            </Box>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDeleteTarget(null)}>取消</Button>
          {deleteCounts ? (
            <Button color="error" variant="contained" onClick={confirmForceDelete} disabled={deleteBusy}>
              {deleteBusy ? '删除中...' : '确认级联删除'}
            </Button>
          ) : (
            <Button color="error" variant="contained" onClick={() => deleteTarget && handleDelete(deleteTarget)} disabled={deleteBusy}>
              {deleteBusy ? '删除中...' : '确认删除'}
            </Button>
          )}
        </DialogActions>
      </Dialog>
    </Box>
  )
}

export default ProjectManagePage
