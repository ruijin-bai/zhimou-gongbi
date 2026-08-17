/** TemplateManagePage — 系统管理 · 日报模板（栏目可配置：增删/启停/排序/项目归属） */
import React, { useState, useEffect, useCallback } from 'react'
import {
  Box, Typography, Table, TableBody, TableCell, TableContainer,
  TableHead, TableRow, Paper, Button, Chip, Dialog, DialogTitle, DialogContent,
  DialogActions, TextField, Switch, FormControlLabel, IconButton, Autocomplete,
  Stack, Tooltip, MenuItem,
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

const TemplateManagePage: React.FC<{ embedded?: boolean }> = ({ embedded = false }) => {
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
      { key: 'weather', label: '天气', enabled: true, field_type: 'text' },
      { key: 'construction_part', label: '施工部位', enabled: true, field_type: 'text', analysis_enabled: true, aggregation: 'count' },
      { key: 'process', label: '工序内容', enabled: true, field_type: 'textarea' },
      { key: 'personnel', label: '人员投入', enabled: true, field_type: 'textarea' },
      { key: 'machinery', label: '机械投入', enabled: true, field_type: 'textarea' },
      { key: 'materials', label: '材料使用', enabled: true, field_type: 'textarea' },
      { key: 'completion', label: '完成情况', enabled: true, field_type: 'textarea' },
      { key: 'issues', label: '现场问题', enabled: true, field_type: 'textarea', analysis_enabled: true, aggregation: 'count' },
      { key: 'next_day_plan', label: '次日计划', enabled: true, field_type: 'textarea' },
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
    setSections((prev) => [...prev, { key: `custom_${Date.now() % 100000}`, label: '自定义字段', enabled: true, field_type: 'text', analysis_enabled: false, aggregation: 'none' }])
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
      {!embedded && <PageHeader title="日报模板" subtitle="配置可填写、可审核、可汇总的字段；模板变更仅作用于之后新建的日报" />}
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

            <Typography variant="subtitle2" sx={{ color: '#1F2933' }}>字段定义（类型、单位与汇总口径决定后续的数据资产能力）</Typography>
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
                      <TableCell sx={{ minWidth: 145 }}>
                        <TextField select size="small" label="类型" value={s.field_type || 'textarea'} onChange={(e) => updateSection(idx, { field_type: e.target.value as TemplateSection['field_type'] })} fullWidth>
                          <MenuItem value="text">短文本</MenuItem>
                          <MenuItem value="textarea">长文本</MenuItem>
                          <MenuItem value="number">数值</MenuItem>
                          <MenuItem value="date">日期</MenuItem>
                          <MenuItem value="select">单选</MenuItem>
                          <MenuItem value="multiselect">多选</MenuItem>
                          <MenuItem value="boolean">是/否</MenuItem>
                        </TextField>
                      </TableCell>
                      <TableCell sx={{ minWidth: 135 }}>
                        <TextField size="small" label="单位/选项" value={s.field_type === 'select' || s.field_type === 'multiselect' ? (s.options || []).join('、') : (s.unit || '')}
                          onChange={(e) => updateSection(idx, s.field_type === 'select' || s.field_type === 'multiselect' ? { options: e.target.value.split(/[、,，]/).map((v) => v.trim()).filter(Boolean) } : { unit: e.target.value })} fullWidth />
                      </TableCell>
                      <TableCell sx={{ minWidth: 125 }}>
                        <TextField select size="small" label="汇总" value={s.aggregation || 'none'} onChange={(e) => updateSection(idx, { aggregation: e.target.value as TemplateSection['aggregation'], analysis_enabled: e.target.value !== 'none' })} fullWidth>
                          <MenuItem value="none">不汇总</MenuItem>
                          <MenuItem value="sum">求和</MenuItem>
                          <MenuItem value="avg">平均</MenuItem>
                          <MenuItem value="latest">最新值</MenuItem>
                          <MenuItem value="count">计数</MenuItem>
                        </TextField>
                      </TableCell>
                      <TableCell width={80}>
                        <FormControlLabel control={<Switch size="small" checked={!!s.required} onChange={(e) => updateSection(idx, { required: e.target.checked })} />} label="必填" sx={{ m: 0 }} />
                      </TableCell>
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
            <Button size="small" startIcon={<AddIcon />} onClick={addSection} sx={{ alignSelf: 'flex-start' }}>添加字段</Button>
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
