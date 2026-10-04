/**
 * ProjectManagePage — 项目管理（仅 admin 可见）
 * 项目表格 + 新建/编辑 + 删除（含 409 下挂计数拦截与 force 二次确认）+ 停用/恢复 + 成员分配
 */
import React, { useState, useEffect, useCallback } from 'react'
import {
  Box, Card, CardContent, Typography, Table, TableBody, TableCell, TableContainer,
  TableHead, TableRow, Paper, Button, Chip, Dialog, DialogTitle, DialogContent,
  DialogActions, TextField, Stack, Menu, MenuItem, CircularProgress, Alert,
} from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import EditIcon from '@mui/icons-material/Edit'
import PageHeader from '../components/common/PageHeader'
import { useAuth } from '../hooks/useAuth'
import { projectsApi } from '../api/projects'
import type { Project } from '../types'
import ProjectFormDialog from '../components/project/ProjectFormDialog'
import ProjectMembersDialog from '../components/project/ProjectMembersDialog'
import { useProject } from '../store/ProjectContext'

const STATUS_LABELS: Record<string, string> = {
  active: '在建',
  completed: '完工',
  paused: '暂停',
}

const COUNT_LABELS: Record<string, string> = {
  workpoints: '分项',
  images: '影像',
  daily_logs: '日报',
  weekly_reports: '周报',
  monthly_reports: '月报',
}

const ProjectManagePage: React.FC<{ embedded?: boolean }> = ({ embedded = false }) => {
  const { isAdmin } = useAuth()
  const { refreshProjects } = useProject()
  const [projects, setProjects] = useState<Project[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const [availability, setAvailability] = useState('all')
  const [more, setMore] = useState<{ anchor: HTMLElement; project: Project } | null>(null)

  const [formOpen, setFormOpen] = useState(false)
  const [editing, setEditing] = useState<Project | null>(null)

  const [membersOpen, setMembersOpen] = useState(false)
  const [membersProject, setMembersProject] = useState<Project | null>(null)

  const [deleteTarget, setDeleteTarget] = useState<Project | null>(null)
  const [deleteCounts, setDeleteCounts] = useState<Record<string, number> | null>(null)
  const [deleteBusy, setDeleteBusy] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const res = await projectsApi.list(undefined, true)
      setProjects(res.data || [])
    } catch { setError('项目列表加载失败，请重试。') } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { load() }, [load])

  const saved = () => { void load(); void refreshProjects() }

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
      saved()
    } catch (e: any) {
      alert(e?.message || '操作失败')
    }
  }

  const openDelete = (p: Project) => { setDeleteTarget(p); setDeleteCounts(null) }
  const confirmDelete = async () => {
    if (!deleteTarget || deleteBusy) return
    setDeleteBusy(true)
    try {
      await projectsApi.delete(deleteTarget.id)
      setDeleteTarget(null)
      saved()
    } catch (e: any) {
      if (e?.code === 409 && e?.data) setDeleteCounts(e.data)
      else { setError(e?.message || '删除失败'); setDeleteTarget(null) }
    } finally { setDeleteBusy(false) }
  }

  const confirmForceDelete = async () => {
    if (!deleteTarget) return
    setDeleteBusy(true)
    try {
      await projectsApi.delete(deleteTarget.id, true)
      setDeleteTarget(null)
      setDeleteCounts(null)
      saved()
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

  const keyword = search.trim().toLowerCase()
  const visibleProjects = projects.filter(p => (!keyword || [p.name, p.code, p.country, p.manager].some(v => v?.toLowerCase().includes(keyword))) && (availability === 'all' || (availability === 'active' ? p.is_active : !p.is_active)))
  return (
    <Box>
      {!embedded && <PageHeader title="项目信息与成员" subtitle="维护项目信息、使用状态与项目成员" action={<Button variant="contained" startIcon={<AddIcon />} onClick={openCreate}>新建项目</Button>} />}
      <Paper variant="outlined" sx={{ p: 2, mb: 2 }}>
        <Stack direction="row" gap={1.5} alignItems="center" flexWrap="wrap">
          <Box sx={{ flex: 1, minWidth: 160 }}><Typography fontWeight={700}>项目目录</Typography><Typography variant="body2" color="text.secondary">{projects.length} 个项目 · {projects.filter(p => p.is_active).length} 个已启用</Typography></Box>
          <TextField label="搜索项目" placeholder="名称、编号或负责人" value={search} onChange={e => setSearch(e.target.value)} sx={{ width: 240 }} />
          <TextField select label="使用状态" value={availability} onChange={e => setAvailability(e.target.value)} sx={{ width: 140 }}><MenuItem value="all">全部</MenuItem><MenuItem value="active">已启用</MenuItem><MenuItem value="inactive">已停用</MenuItem></TextField>
          {embedded && <Button variant="contained" startIcon={<AddIcon />} onClick={openCreate}>新建项目</Button>}
        </Stack>
      </Paper>
      {error && <Alert severity="error" action={<Button onClick={load}>重试</Button>} sx={{ mb: 2 }}>{error}</Alert>}
      {loading ? <Box sx={{ display: 'flex', justifyContent: 'center', py: 4 }}><CircularProgress size={28} /></Box> : <TableContainer component={Paper} variant="outlined">
        <Table size="small"><TableHead><TableRow><TableCell>项目</TableCell><TableCell>国家 / 地区</TableCell><TableCell>项目负责人</TableCell><TableCell>状态</TableCell><TableCell>工程结构</TableCell><TableCell align="right">操作</TableCell></TableRow></TableHead><TableBody>
          {visibleProjects.map(p => <TableRow key={p.id} hover>
            <TableCell><Typography variant="body2" fontWeight={700}>{p.name}</Typography><Typography variant="caption" color="text.secondary">{p.code}</Typography></TableCell>
            <TableCell>{p.country || '未填写'}</TableCell><TableCell>{p.manager || '未填写'}</TableCell>
            <TableCell><Stack direction="row" gap={0.5}><Chip size="small" variant="outlined" label={STATUS_LABELS[p.status] || p.status} />{!p.is_active && <Chip size="small" label="已停用" />}</Stack></TableCell>
            <TableCell>{p.workpoint_count ?? 0} 个节点</TableCell>
            <TableCell align="right"><Stack direction="row" justifyContent="flex-end" gap={0.5}><Button size="small" startIcon={<EditIcon />} onClick={() => openEdit(p)}>编辑</Button><Button size="small" onClick={() => openMembers(p)}>成员</Button><Button size="small" aria-label={`更多操作 ${p.name}`} onClick={e => setMore({ anchor: e.currentTarget, project: p })}>更多</Button></Stack></TableCell>
          </TableRow>)}
          {visibleProjects.length === 0 && <TableRow><TableCell colSpan={6} align="center" sx={{ py: 4 }}>没有匹配的项目</TableCell></TableRow>}
        </TableBody></Table>
      </TableContainer>}
      <Menu anchorEl={more?.anchor || null} open={!!more} onClose={() => setMore(null)}>
        <MenuItem onClick={() => { if (more) toggleActive(more.project); setMore(null) }}>{more?.project.is_active ? '停用项目' : '恢复项目'}</MenuItem>
        <MenuItem sx={{ color: 'error.main' }} onClick={() => { if (more) openDelete(more.project); setMore(null) }}>删除项目</MenuItem>
      </Menu>

      {/* 新建/编辑弹窗 */}
      <ProjectFormDialog
        open={formOpen}
        initial={editing}
        onClose={() => setFormOpen(false)}
        onSaved={saved}
      />

      {/* 成员分配弹窗 */}
      <ProjectMembersDialog
        open={membersOpen}
        project={membersProject}
        onClose={() => setMembersOpen(false)}
        onSaved={load}
      />

      {/* 删除确认（含 409 下挂计数） */}
      <Dialog open={!!deleteTarget} onClose={() => !deleteBusy && setDeleteTarget(null)} maxWidth="xs" fullWidth>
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
          <Button disabled={deleteBusy} onClick={() => setDeleteTarget(null)}>取消</Button>
          {deleteCounts ? (
            <Button color="error" variant="contained" onClick={confirmForceDelete} disabled={deleteBusy}>
              {deleteBusy ? '删除中...' : '确认级联删除'}
            </Button>
          ) : (
            <Button color="error" variant="contained" onClick={confirmDelete} disabled={deleteBusy}>
              {deleteBusy ? '删除中...' : '确认删除'}
            </Button>
          )}
        </DialogActions>
      </Dialog>
    </Box>
  )
}

export default ProjectManagePage
