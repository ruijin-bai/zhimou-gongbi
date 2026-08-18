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
import CloseIcon from '@mui/icons-material/Close'
import PageHeader from '../components/common/PageHeader'
import ConfirmDialog from '../components/common/ConfirmDialog'
import { issuesApi, type Issue, type IssueStats } from '../api/issues'
import { imagesApi } from '../api/images'
import { workpointsApi } from '../api/workpoints'
import { useProject } from '../store/ProjectContext'
import { useToastError } from '../hooks/useToastError'
import type { Workpoint, SiteImage } from '../types'

const STATUS_LABELS: Record<Issue['status'], string> = {
  open: '已发现',
  dispatched: '已派发',
  rectifying: '整改中',
  resolved: '待复查',
  closed: '已销项',
  voided: '已作废',
}
const STATUS_COLORS: Record<Issue['status'], string> = {
  open: '#C0392B',
  dispatched: '#7C5CBF',
  rectifying: '#E0A100',
  resolved: '#3D83BD',
  closed: '#2E7D5B',
  voided: '#718096',
}
const NEXT_STATUS: Record<Issue['status'], Issue['status']> = {
  open: 'dispatched',
  dispatched: 'rectifying',
  rectifying: 'resolved',
  resolved: 'closed',
  closed: 'closed',
  voided: 'voided',
}
const CATEGORIES = ['质量', '安全', '进度', '资源', '其他']
const RISK_LABELS: Record<Issue['risk_level'], string> = { low: '低风险', medium: '一般风险', high: '较大风险', critical: '重大风险' }
const RISK_COLORS: Record<Issue['risk_level'], string> = { low: '#2E7D5B', medium: '#3D83BD', high: '#D97706', critical: '#C0392B' }

const IssueManagePage: React.FC = () => {
  const { currentProject, projectKey } = useProject()
  const toastError = useToastError()
  const [issues, setIssues] = useState<Issue[]>([])
  const [stats, setStats] = useState<IssueStats | null>(null)
  const [workpoints, setWorkpoints] = useState<Workpoint[]>([])
  const [statusFilter, setStatusFilter] = useState<string>('')
  const [dialogOpen, setDialogOpen] = useState(false)
  const [form, setForm] = useState({ title: '', category: '质量', risk_level: 'medium' as Issue['risk_level'], control_measures: '', responsibility: '', deadline: '', workpoint_id: '' })
  const [deleteTarget, setDeleteTarget] = useState<Issue | null>(null)
  const [transitionTarget, setTransitionTarget] = useState<Issue | null>(null)
  const [evidenceNote, setEvidenceNote] = useState('')
  const [evidenceImageId, setEvidenceImageId] = useState('')
  const [images, setImages] = useState<SiteImage[]>([])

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
  useEffect(() => {
    if (!currentProject?.id) return
    imagesApi.list({ project_id: currentProject.id, page_size: 100 }).then((r) => setImages(r.data?.items || [])).catch(() => setImages([]))
  }, [currentProject?.id, projectKey])

  const handleCreate = async () => {
    if (!form.title.trim() || !currentProject) return
    try {
      await issuesApi.create({ project_id: currentProject.id, title: form.title.trim(), category: form.category, risk_level: form.risk_level, control_measures: form.control_measures || undefined, responsibility: form.responsibility || undefined, deadline: form.deadline || undefined, workpoint_id: form.workpoint_id || undefined })
      setDialogOpen(false)
      setForm({ title: '', category: '质量', risk_level: 'medium', control_measures: '', responsibility: '', deadline: '', workpoint_id: '' })
      load()
    } catch (e) { toastError(e, '登记失败') }
  }

  const handleAdvance = async (issue: Issue) => {
    const next = NEXT_STATUS[issue.status]
    if (next === issue.status) return
    if (next === 'resolved' || next === 'closed') {
      setTransitionTarget(issue)
      setEvidenceNote('')
      setEvidenceImageId('')
      return
    }
    try {
      await issuesApi.update(issue.id, { status: next })
      load()
    } catch (e) { toastError(e, '状态流转失败') }
  }

  const handleEvidenceTransition = async () => {
    if (!transitionTarget || !evidenceNote.trim() || !evidenceImageId) return
    const next = NEXT_STATUS[transitionTarget.status]
    try {
      await issuesApi.update(transitionTarget.id, next === 'resolved'
        ? { status: next, rectification_note: evidenceNote.trim(), rectification_image_id: evidenceImageId }
        : { status: next, review_note: evidenceNote.trim(), review_image_id: evidenceImageId })
      setTransitionTarget(null)
      load()
    } catch (e) { toastError(e, '提交证据失败') }
  }

  const handleVoid = async (issue: Issue) => {
    try {
      await issuesApi.update(issue.id, { status: 'voided' })
      load()
    } catch (e) { toastError(e, '作废失败') }
  }

  const handleCollect = async () => {
    if (!currentProject) return
    try {
      const result = await issuesApi.collectFromLogs(currentProject.id)
      window.alert(`已归集 ${result.data?.collected ?? 0} 条日报问题`)
      load()
    } catch (e) { toastError(e, '日报问题归集失败') }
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
    { key: 'dispatched', label: '已派发', color: '#7C5CBF' },
    { key: 'rectifying', label: '整改中', color: '#E0A100' },
    { key: 'resolved', label: '已整改', color: '#3D83BD' },
    { key: 'closed', label: '已销项', color: '#2E7D5B' },
  ]

  return (
    <Box>
      <PageHeader title="现场问题" subtitle="问题闭环管理：发现 → 派发（责任/期限）→ 整改 → 复查 → 销项；全过程留痕可追溯" />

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
        <Chip label={`逾期 ${stats?.overdue ?? 0}`} sx={{ bgcolor: '#FFF1F0', color: '#C0392B', border: '1px solid #F5C2C0', fontWeight: 600 }} />
        <Button size="small" variant="text" onClick={handleCollect}>从日报归集</Button>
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
              <TableCell>风险</TableCell>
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
                <TableCell><Chip size="small" label={RISK_LABELS[issue.risk_level]} sx={{ bgcolor: `${RISK_COLORS[issue.risk_level]}18`, color: RISK_COLORS[issue.risk_level], fontWeight: 600 }} /></TableCell>
                <TableCell sx={{ color: '#5A6675', fontSize: 12 }}>{workpoints.find((w) => w.id === issue.workpoint_id)?.name || '—'}</TableCell>
                <TableCell sx={{ color: '#5A6675' }}>{issue.responsibility || '—'}</TableCell>
                <TableCell sx={{ color: issue.overdue ? '#C0392B' : '#5A6675', fontSize: 12 }}>
                  {issue.deadline || '—'}{issue.overdue ? '（逾期）' : ''}
                </TableCell>
                <TableCell>
                  <Chip size="small" label={STATUS_LABELS[issue.status]} sx={{ bgcolor: `${STATUS_COLORS[issue.status]}18`, color: STATUS_COLORS[issue.status], fontWeight: 600 }} />
                </TableCell>
                <TableCell align="right">
                  <Tooltip title={['closed', 'voided'].includes(issue.status) ? STATUS_LABELS[issue.status] : `流转为「${STATUS_LABELS[NEXT_STATUS[issue.status]]}」`}>
                    <span>
                      <IconButton size="small" disabled={['closed', 'voided'].includes(issue.status)} onClick={() => handleAdvance(issue)} sx={{ color: '#1565A0' }}>
                        <FlagIcon fontSize="small" />
                      </IconButton>
                    </span>
                  </Tooltip>
                  <Tooltip title="作废（不可恢复）"><span><IconButton size="small" disabled={['closed', 'voided'].includes(issue.status)} onClick={() => handleVoid(issue)} sx={{ color: '#718096' }}><CloseIcon fontSize="small" /></IconButton></span></Tooltip>
                  <IconButton size="small" color="error" onClick={() => setDeleteTarget(issue)}><DeleteOutlineIcon fontSize="small" /></IconButton>
                </TableCell>
              </TableRow>
            ))}
            {issues.length === 0 && (
              <TableRow><TableCell colSpan={8} align="center" sx={{ py: 5, color: '#90A0B0' }}>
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
              <FormControl size="small" sx={{ minWidth: 120 }}>
                <InputLabel>风险等级</InputLabel>
                <Select value={form.risk_level} onChange={(e) => setForm({ ...form, risk_level: e.target.value as Issue['risk_level'] })} label="风险等级">
                  {Object.entries(RISK_LABELS).map(([value, label]) => <MenuItem key={value} value={value}>{label}</MenuItem>)}
                </Select>
              </FormControl>
            </Box>
            <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap' }}>
              <TextField size="small" label="责任单位/责任人" value={form.responsibility} onChange={(e) => setForm({ ...form, responsibility: e.target.value })} sx={{ flex: 1 }} />
              <TextField size="small" type="date" label="整改期限" value={form.deadline} InputLabelProps={{ shrink: true }} onChange={(e) => setForm({ ...form, deadline: e.target.value })} sx={{ flex: 1 }} />
            </Box>
            <TextField size="small" label="风险管控措施" value={form.control_measures} onChange={(e) => setForm({ ...form, control_measures: e.target.value })} multiline rows={2} placeholder="填写临时控制、整改要求或停工条件" />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDialogOpen(false)}>取消</Button>
          <Button variant="contained" onClick={handleCreate} disabled={!form.title.trim()}>登记</Button>
        </DialogActions>
      </Dialog>

      <Dialog open={!!transitionTarget} onClose={() => setTransitionTarget(null)} maxWidth="sm" fullWidth>
        <DialogTitle>{transitionTarget?.status === 'rectifying' ? '提交整改证据' : '提交复查并销项'}</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ mt: 1 }}>
            <Typography variant="body2" color="text.secondary">提交后将留存本次{transitionTarget?.status === 'rectifying' ? '整改' : '复查'}说明及影像，作为不可缺失的闭环证据。</Typography>
            <TextField label={transitionTarget?.status === 'rectifying' ? '整改说明' : '复查结论'} value={evidenceNote} onChange={(e) => setEvidenceNote(e.target.value)} multiline rows={3} required />
            <FormControl fullWidth size="small" required>
              <InputLabel>佐证影像</InputLabel>
              <Select value={evidenceImageId} onChange={(e) => setEvidenceImageId(e.target.value)} label="佐证影像">
                <MenuItem value="">请选择已上传影像</MenuItem>
                {images.map((image) => <MenuItem key={image.id} value={image.id}>{image.original_filename || image.id} · {image.capture_time?.slice(0, 10) || '未标注时间'}</MenuItem>)}
              </Select>
            </FormControl>
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setTransitionTarget(null)}>取消</Button>
          <Button variant="contained" onClick={handleEvidenceTransition} disabled={!evidenceNote.trim() || !evidenceImageId}>确认提交</Button>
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
