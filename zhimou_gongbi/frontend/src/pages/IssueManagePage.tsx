/** IssueManagePage — 现场问题闭环管理（发现→派发→整改→复查→销项） */
import React, { useState, useEffect, useCallback } from 'react'
import {
  Box, Typography, Paper, Table, TableBody, TableCell, TableContainer,
  TableHead, TableRow, Button, Chip, Dialog, DialogTitle, DialogContent,
  DialogActions, TextField, MenuItem, Select, FormControl, InputLabel,
  Stack, Tabs, Tab, Tooltip, IconButton,
} from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'
import FlagIcon from '@mui/icons-material/Flag'
import PageHeader from '../components/common/PageHeader'
import ConfirmDialog from '../components/common/ConfirmDialog'
import { issuesApi, type Issue, type IssueStats } from '../api/issues'
import { workpointsApi } from '../api/workpoints'
import { useProject } from '../store/ProjectContext'
import { useToastError } from '../hooks/useToastError'
import type { Workpoint } from '../types'

const STATUS_LABELS: Record<Issue['status'], string> = {
  open: '待整改',
  rectifying: '整改中',
  resolved: '已整改',
  closed: '已销项',
}
const STATUS_COLORS: Record<Issue['status'], string> = {
  open: '#C0392B',
  rectifying: '#E0A100',
  resolved: '#3D83BD',
  closed: '#2E7D5B',
}
const NEXT_STATUS: Record<Issue['status'], Issue['status']> = {
  open: 'rectifying',
  rectifying: 'resolved',
  resolved: 'closed',
  closed: 'closed',
}
const CATEGORIES = ['质量', '安全', '进度', '资源', '其他']

const IssueManagePage: React.FC = () => {
  const { currentProject, projectKey } = useProject()
  const toastError = useToastError()
  const [issues, setIssues] = useState<Issue[]>([])
  const [stats, setStats] = useState<IssueStats | null>(null)
  const [workpoints, setWorkpoints] = useState<Workpoint[]>([])
  const [statusFilter, setStatusFilter] = useState<string>('')
  const [dialogOpen, setDialogOpen] = useState(false)
  const [form, setForm] = useState({ title: '', category: '质量', responsibility: '', deadline: '', workpoint_id: '' })
  const [deleteTarget, setDeleteTarget] = useState<Issue | null>(null)

  const load = useCallback(async () => {
    if (!currentProject?.id) return
    try {
      const [list, stat] = await Promise.all([
        issuesApi.list({ project_id: currentProject.id, status: statusFilter || undefined }),
        issuesApi.stats(currentProject.id),
      ])
      setIssues(list.data || [])
      setStats(stat.data || null)
    } catch (e) { toastError(e, '加载问题失败') }
  }, [currentProject?.id, statusFilter, toastError])

  useEffect(() => { load() }, [load, projectKey])
  useEffect(() => {
    if (!currentProject?.id) return
    workpointsApi.list(undefined, currentProject.id).then((r) => setWorkpoints(r.data || [])).catch(() => setWorkpoints([]))
  }, [currentProject?.id, projectKey])

  const handleCreate = async () => {
    if (!form.title.trim() || !currentProject) return
    try {
      await issuesApi.create({ project_id: currentProject.id, title: form.title.trim(), category: form.category, responsibility: form.responsibility || undefined, deadline: form.deadline || undefined, workpoint_id: form.workpoint_id || undefined })
      setDialogOpen(false)
      setForm({ title: '', category: '质量', responsibility: '', deadline: '', workpoint_id: '' })
      load()
    } catch (e) { toastError(e, '登记失败') }
  }

  const handleAdvance = async (issue: Issue) => {
    const next = NEXT_STATUS[issue.status]
    if (next === issue.status) return
    try {
      await issuesApi.update(issue.id, { status: next })
      load()
    } catch (e) { toastError(e, '状态流转失败') }
  }

  const handleDelete = async () => {
    if (!deleteTarget) return
    try {
      await issuesApi.remove(deleteTarget.id)
      setDeleteTarget(null)
      load()
    } catch (e) { toastError(e, '删除失败') }
  }

  const statChips: { key: keyof IssueStats; label: string; color: string }[] = [
    { key: 'open', label: '待整改', color: '#C0392B' },
    { key: 'rectifying', label: '整改中', color: '#E0A100' },
    { key: 'resolved', label: '已整改', color: '#3D83BD' },
    { key: 'closed', label: '已销项', color: '#2E7D5B' },
  ]

  return (
    <Box>
      <PageHeader title="现场问题" subtitle="问题闭环管理：发现 → 派发（责任/期限）→ 整改 → 复查 → 销项" />

      {/* 状态统计 */}
      <Stack direction="row" spacing={1} sx={{ mb: 2, flexWrap: 'wrap' }}>
        {statChips.map((s) => (
          <Chip
            key={s.key}
            label={`${s.label} ${stats?.[s.key] ?? 0}`}
            onClick={() => setStatusFilter(statusFilter === s.key ? '' : s.key)}
            sx={{ bgcolor: `${s.color}14`, color: s.color, border: `1px solid ${s.color}33`, fontWeight: 600, cursor: 'pointer' }}
          />
        ))}
        <Button size="small" variant="contained" startIcon={<AddIcon />} onClick={() => setDialogOpen(true)} sx={{ ml: 'auto' }}>
          登记问题
        </Button>
      </Stack>

      <Tabs value={statusFilter} onChange={(_, v) => setStatusFilter(v)} sx={{ mb: 2 }} variant="scrollable" allowScrollButtonsMobile>
        <Tab value="" label="全部" />
        {Object.entries(STATUS_LABELS).map(([k, v]) => <Tab key={k} value={k} label={v} />)}
      </Tabs>

      <TableContainer component={Paper} sx={{ border: '1px solid #E2E8F0', borderRadius: 2 }}>
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell sx={{ fontWeight: 600 }}>问题描述</TableCell>
              <TableCell>类别</TableCell>
              <TableCell>分部分项</TableCell>
              <TableCell>责任单位</TableCell>
              <TableCell>期限</TableCell>
              <TableCell>状态</TableCell>
              <TableCell align="right">操作</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {issues.map((issue) => (
              <TableRow key={issue.id} hover>
                <TableCell sx={{ maxWidth: 320, color: '#1F2933' }}>
                  <Typography sx={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', fontWeight: 500 }}>{issue.title}</Typography>
                </TableCell>
                <TableCell><Chip size="small" label={issue.category || '其他'} sx={{ bgcolor: '#EEF2F6', color: '#1F2933' }} /></TableCell>
                <TableCell sx={{ color: '#5A6675', fontSize: 12 }}>{workpoints.find((w) => w.id === issue.workpoint_id)?.name || '—'}</TableCell>
                <TableCell sx={{ color: '#5A6675' }}>{issue.responsibility || '—'}</TableCell>
                <TableCell sx={{ color: issue.deadline && issue.deadline < new Date().toISOString().slice(0, 10) && issue.status !== 'closed' ? '#C0392B' : '#5A6675', fontSize: 12 }}>
                  {issue.deadline || '—'}
                </TableCell>
                <TableCell>
                  <Chip size="small" label={STATUS_LABELS[issue.status]} sx={{ bgcolor: `${STATUS_COLORS[issue.status]}18`, color: STATUS_COLORS[issue.status], fontWeight: 600 }} />
                </TableCell>
                <TableCell align="right">
                  <Tooltip title={issue.status === 'closed' ? '已销项' : `流转为「${STATUS_LABELS[NEXT_STATUS[issue.status]]}」`}>
                    <span>
                      <IconButton size="small" disabled={issue.status === 'closed'} onClick={() => handleAdvance(issue)} sx={{ color: '#1565A0' }}>
                        <FlagIcon fontSize="small" />
                      </IconButton>
                    </span>
                  </Tooltip>
                  <IconButton size="small" color="error" onClick={() => setDeleteTarget(issue)}><DeleteOutlineIcon fontSize="small" /></IconButton>
                </TableCell>
              </TableRow>
            ))}
            {issues.length === 0 && (
              <TableRow><TableCell colSpan={7} align="center" sx={{ py: 5, color: '#90A0B0' }}>
                <FlagIcon sx={{ fontSize: 40, color: '#CBD5E1', mb: 1, display: 'block', margin: '0 auto' }} />
                暂无问题，点击「登记问题」创建，或由日报中的问题自动归集
              </TableCell></TableRow>
            )}
          </TableBody>
        </Table>
      </TableContainer>

      {/* 登记问题对话框 */}
      <Dialog open={dialogOpen} onClose={() => setDialogOpen(false)} maxWidth="sm" fullWidth>
        <DialogTitle>登记现场问题</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ mt: 1 }}>
            <TextField label="问题描述" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} multiline rows={2} placeholder="例如：K0+100 段路基压实度不足" />
            <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap' }}>
              <FormControl size="small" sx={{ minWidth: 120 }}>
                <InputLabel>类别</InputLabel>
                <Select value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} label="类别">
                  {CATEGORIES.map((c) => <MenuItem key={c} value={c}>{c}</MenuItem>)}
                </Select>
              </FormControl>
              <FormControl size="small" sx={{ minWidth: 180 }}>
                <InputLabel>分部分项</InputLabel>
                <Select value={form.workpoint_id} onChange={(e) => setForm({ ...form, workpoint_id: e.target.value })} label="分部分项">
                  <MenuItem value="">不指定</MenuItem>
                  {workpoints.map((w) => <MenuItem key={w.id} value={w.id}>{w.name}</MenuItem>)}
                </Select>
              </FormControl>
            </Box>
            <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap' }}>
              <TextField size="small" label="责任单位/责任人" value={form.responsibility} onChange={(e) => setForm({ ...form, responsibility: e.target.value })} sx={{ flex: 1 }} />
              <TextField size="small" type="date" label="整改期限" value={form.deadline} InputLabelProps={{ shrink: true }} onChange={(e) => setForm({ ...form, deadline: e.target.value })} sx={{ flex: 1 }} />
            </Box>
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDialogOpen(false)}>取消</Button>
          <Button variant="contained" onClick={handleCreate} disabled={!form.title.trim()}>登记</Button>
        </DialogActions>
      </Dialog>

      <ConfirmDialog
        open={!!deleteTarget}
        title="删除问题"
        content={`确认删除问题「${deleteTarget?.title}」？`}
        confirmText="删除"
        cancelText="取消"
        confirmColor="error"
        onConfirm={handleDelete}
        onCancel={() => setDeleteTarget(null)}
      />
    </Box>
  )
}

export default IssueManagePage
