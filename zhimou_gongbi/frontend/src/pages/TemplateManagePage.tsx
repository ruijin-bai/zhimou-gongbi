/** TemplateManagePage — 系统管理 · 日报模板（栏目可配置：增删/启停/排序/项目归属） */
import React, { useState, useEffect, useCallback } from 'react'
import {
  Box, Typography, Table, TableBody, TableCell, TableContainer,
  TableHead, TableRow, Paper, Button, Chip, Dialog, DialogTitle, DialogContent,
  DialogActions, TextField, Switch, FormControlLabel, IconButton, Autocomplete,
  Stack, Tooltip,
} from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import EditIcon from '@mui/icons-material/Edit'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'
import ArrowUpwardIcon from '@mui/icons-material/ArrowUpward'
import ArrowDownwardIcon from '@mui/icons-material/ArrowDownward'
import ArticleIcon from '@mui/icons-material/Article'
import PageHeader from '../components/common/PageHeader'
import ConfirmDialog from '../components/common/ConfirmDialog'
import { templatesApi } from '../api/templates'
import { projectsApi } from '../api/projects'
import { useToastError } from '../hooks/useToastError'
import type { DailyLogTemplate, TemplateSection, Project } from '../types'

interface ProjectOption {
  id: string
  name: string
  code: string
}

const TemplateManagePage: React.FC = () => {
  const toastError = useToastError()
  const [templates, setTemplates] = useState<DailyLogTemplate[]>([])
  const [projects, setProjects] = useState<Project[]>([])
  const [dialogOpen, setDialogOpen] = useState(false)
  const [editing, setEditing] = useState<DailyLogTemplate | null>(null)
  const [name, setName] = useState('')
  const [project, setProject] = useState<ProjectOption | null>(null)
  const [sections, setSections] = useState<TemplateSection[]>([])
  const [deleteTarget, setDeleteTarget] = useState<DailyLogTemplate | null>(null)
  const [saving, setSaving] = useState(false)

  const load = useCallback(async () => {
    try {
      const res = await templatesApi.list()
      setTemplates(res.data || [])
    } catch (e) { toastError(e, '加载模板失败') }
  }, [toastError])

  const loadProjects = useCallback(async () => {
    try {
      const res = await projectsApi.list(undefined, true)
      setProjects(res.data || [])
    } catch { setProjects([]) }
  }, [])

  useEffect(() => { load(); loadProjects() }, [load, loadProjects])

  const openCreate = () => {
    setEditing(null)
    setName('')
    setProject(null)
    setSections([
      { key: 'weather', label: '天气', enabled: true },
      { key: 'construction_part', label: '施工部位', enabled: true },
      { key: 'process', label: '工序内容', enabled: true },
      { key: 'personnel', label: '人员投入', enabled: true },
      { key: 'machinery', label: '机械投入', enabled: true },
      { key: 'materials', label: '材料使用', enabled: true },
      { key: 'completion', label: '完成情况', enabled: true },
      { key: 'issues', label: '现场问题', enabled: true },
      { key: 'next_day_plan', label: '次日计划', enabled: true },
    ])
    setDialogOpen(true)
  }

  const openEdit = (tpl: DailyLogTemplate) => {
    setEditing(tpl)
    setName(tpl.name)
    setProject(projects.find((p) => p.id === tpl.project_id) || null)
    setSections(tpl.sections?.length ? tpl.sections : [])
    setDialogOpen(true)
  }

  const updateSection = (idx: number, patch: Partial<TemplateSection>) => {
    setSections((prev) => prev.map((s, i) => (i === idx ? { ...s, ...patch } : s)))
  }
  const addSection = () => {
    setSections((prev) => [...prev, { key: `custom_${Date.now() % 100000}`, label: '自定义栏目', enabled: true }])
  }
  const removeSection = (idx: number) => setSections((prev) => prev.filter((_, i) => i !== idx))
  const moveSection = (idx: number, dir: -1 | 1) => {
    setSections((prev) => {
      const next = [...prev]
      const j = idx + dir
      if (j < 0 || j >= next.length) return prev
      ;[next[idx], next[j]] = [next[j], next[idx]]
      return next
    })
  }

  const handleSave = async () => {
    if (!name.trim()) { toastError(new Error('请输入模板名称')); return }
    if (!sections.length) { toastError(new Error('至少需要一个栏目')); return }
    setSaving(true)
    try {
      const payload = { name: name.trim(), project_id: project?.id || null, sections }
      if (editing) {
        await templatesApi.update(editing.id!, payload)
      } else {
        await templatesApi.create(payload)
      }
      setDialogOpen(false)
      load()
    } catch (e) { toastError(e, '保存模板失败') } finally { setSaving(false) }
  }

  const handleDelete = async () => {
    if (!deleteTarget) return
    try {
      await templatesApi.remove(deleteTarget.id!)
      setDeleteTarget(null)
      load()
    } catch (e) { toastError(e, '删除失败') }
  }

  return (
    <Box>
      <PageHeader title="日报模板" subtitle="配置不同项目/全局的日报栏目，编辑日报时按项目匹配生效" />
      <Button variant="contained" startIcon={<AddIcon />} onClick={openCreate} sx={{ mb: 2 }}>
        新建模板
      </Button>

      <TableContainer component={Paper} sx={{ border: '1px solid #E2E8F0', borderRadius: 2 }}>
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell>模板名称</TableCell>
              <TableCell>适用范围</TableCell>
              <TableCell>栏目</TableCell>
              <TableCell>状态</TableCell>
              <TableCell align="right">操作</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {templates.map((tpl) => (
              <TableRow key={tpl.id} hover>
                <TableCell sx={{ fontWeight: 600, color: '#1F2933' }}>{tpl.name}</TableCell>
                <TableCell>
                  {tpl.project_id
                    ? <Chip size="small" label={projects.find((p) => p.id === tpl.project_id)?.name || '专属项目'} color="primary" variant="outlined" />
                    : <Chip size="small" label="全局默认" color="secondary" variant="outlined" />}
                </TableCell>
                <TableCell>
                  <Stack direction="row" spacing={0.5} sx={{ flexWrap: 'wrap', gap: 0.5 }}>
                    {(tpl.sections || []).filter((s) => s.enabled !== false).map((s) => (
                      <Chip key={s.key} size="small" label={s.label} sx={{ bgcolor: '#EEF2F6', color: '#1F2933', fontWeight: 500 }} />
                    ))}
                  </Stack>
                </TableCell>
                <TableCell>
                  <Chip size="small" label={tpl.is_active ? '启用' : '停用'} color={tpl.is_active ? 'success' : 'default'} />
                </TableCell>
                <TableCell align="right">
                  <IconButton size="small" onClick={() => openEdit(tpl)}><EditIcon fontSize="small" /></IconButton>
                  <IconButton size="small" color="error" onClick={() => setDeleteTarget(tpl)}><DeleteOutlineIcon fontSize="small" /></IconButton>
                </TableCell>
              </TableRow>
            ))}
            {templates.length === 0 && (
              <TableRow><TableCell colSpan={5} align="center" sx={{ py: 5, color: '#5A6675' }}>
                <ArticleIcon sx={{ fontSize: 40, color: '#CBD5E1', mb: 1 }} />
                <Typography variant="body2">暂无模板，点击「新建模板」创建。未配置模板时系统使用内置默认栏目。</Typography>
              </TableCell></TableRow>
            )}
          </TableBody>
        </Table>
      </TableContainer>

      {/* 新建/编辑对话框 */}
      <Dialog open={dialogOpen} onClose={() => setDialogOpen(false)} maxWidth="md" fullWidth>
        <DialogTitle sx={{ color: '#1F2933' }}>{editing ? `编辑模板 · ${editing.name}` : '新建日报模板'}</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ mt: 1 }}>
            <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap' }}>
              <TextField label="模板名称" value={name} onChange={(e) => setName(e.target.value)} sx={{ flex: 1, minWidth: 200 }} />
              <Autocomplete
                sx={{ flex: 1, minWidth: 240 }}
                size="small"
                options={projects.map((p) => ({ id: p.id, name: p.name, code: p.code }))}
                getOptionLabel={(o: ProjectOption) => `${o.name}（${o.code}）`}
                value={project}
                onChange={(_e, v) => setProject(v)}
                renderInput={(params) => <TextField {...params} label="适用范围（留空=全局默认）" placeholder="选择项目…" />}
                noOptionsText="无项目"
              />
            </Box>

            <Typography variant="subtitle2" sx={{ color: '#1F2933' }}>栏目配置（启用的栏目会显示在日报编辑页）</Typography>
            <TableContainer component={Paper} variant="outlined">
              <Table size="small">
                <TableBody>
                  {sections.map((s, idx) => (
                    <TableRow key={idx} hover>
                      <TableCell width={40}>
                        <FormControlLabel
                          control={<Switch size="small" checked={s.enabled !== false} onChange={(e) => updateSection(idx, { enabled: e.target.checked })} />}
                          label=""
                        />
                      </TableCell>
                      <TableCell>
                        <TextField
                          size="small"
                          value={s.label}
                          onChange={(e) => updateSection(idx, { label: e.target.value })}
                          placeholder="栏目名称"
                        />
                      </TableCell>
                      <TableCell width={40} sx={{ color: '#9AA3B0', fontSize: '0.7rem' }}>{s.key}</TableCell>
                      <TableCell width={110}>
                        <Tooltip title="上移"><IconButton size="small" disabled={idx === 0} onClick={() => moveSection(idx, -1)}><ArrowUpwardIcon fontSize="small" /></IconButton></Tooltip>
                        <Tooltip title="下移"><IconButton size="small" disabled={idx === sections.length - 1} onClick={() => moveSection(idx, 1)}><ArrowDownwardIcon fontSize="small" /></IconButton></Tooltip>
                        <Tooltip title="删除栏目"><IconButton size="small" color="error" onClick={() => removeSection(idx)}><DeleteOutlineIcon fontSize="small" /></IconButton></Tooltip>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
            <Button size="small" startIcon={<AddIcon />} onClick={addSection} sx={{ alignSelf: 'flex-start' }}>添加栏目</Button>
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDialogOpen(false)}>取消</Button>
          <Button variant="contained" onClick={handleSave} disabled={saving}>{saving ? '保存中…' : '保存模板'}</Button>
        </DialogActions>
      </Dialog>

      <ConfirmDialog
        open={!!deleteTarget}
        title="删除模板"
        content={`确认删除模板「${deleteTarget?.name}」？删除后该项目将回退到全局默认模板。`}
        confirmText="删除"
        cancelText="取消"
        confirmColor="error"
        onConfirm={handleDelete}
        onCancel={() => setDeleteTarget(null)}
      />
    </Box>
  )
}

export default TemplateManagePage
