/** TemplateManagePage — 系统管理 · 日报模板（栏目可配置：增删/启停/排序/项目归属） */
import React, { useState, useEffect, useCallback, useRef } from 'react'
import {
  Box, Typography, Table, TableBody, TableCell, TableContainer,
  TableHead, TableRow, Paper, Button, Chip, Dialog, DialogTitle, DialogContent,
  DialogActions, TextField, Switch, FormControlLabel, IconButton, Autocomplete,
  Stack, Tooltip, MenuItem, Grid, Collapse,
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
import { useUIContext } from '../store/UIContext'
import type { DailyLogTemplate, TemplateSection, Project } from '../types'

interface ProjectOption {
  id: string
  name: string
  code: string
}

const TemplateManagePage: React.FC<{ embedded?: boolean }> = ({ embedded = false }) => {
  const toastError = useToastError()
  const { setUnsavedChanges, requestNavigation } = useUIContext()
  const baseline = useRef('')
  const captureBaseline = useRef(false)
  const [scopeProjectId, setScopeProjectId] = useState<string | null>(null)
  const [templates, setTemplates] = useState<DailyLogTemplate[]>([])
  const [projects, setProjects] = useState<Project[]>([])
  const [dialogOpen, setDialogOpen] = useState(false)
  const [editing, setEditing] = useState<DailyLogTemplate | null>(null)
  const [name, setName] = useState('')
  const [project, setProject] = useState<ProjectOption | null>(null)
  const [sections, setSections] = useState<TemplateSection[]>([])
  const [deleteTarget, setDeleteTarget] = useState<DailyLogTemplate | null>(null)
  const [saving, setSaving] = useState(false)
  const [expandedField, setExpandedField] = useState<number | null>(null)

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
    setExpandedField(null)
    setName('')
    setProject(null)
    setScopeProjectId(null)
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
    captureBaseline.current = true
    setDialogOpen(true)
  }

  const openEdit = (tpl: DailyLogTemplate) => {
    setEditing(tpl)
    setExpandedField(null)
    setName(tpl.name)
    setScopeProjectId(tpl.project_id || null)
    setProject(tpl.project_id ? projects.find(p => p.id === tpl.project_id) || { id: tpl.project_id, name: '当前项目（信息未加载）', code: tpl.project_id } : null)
    setSections(tpl.sections?.length ? tpl.sections : [])
    captureBaseline.current = true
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
    if (saving) return
    if (!name.trim()) { toastError(new Error('请输入模板名称')); return }
    if (!sections.length) { toastError(new Error('至少需要一个栏目')); return }
    setSaving(true)
    try {
      const payload = { name: name.trim(), project_id: scopeProjectId, sections }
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

  useEffect(() => { if (scopeProjectId) { const loaded = projects.find(p => p.id === scopeProjectId); if (loaded) setProject(loaded) } }, [projects, scopeProjectId])

  const formState = JSON.stringify({ name, project_id: scopeProjectId, sections })
  useEffect(() => {
    if (!dialogOpen) return
    if (captureBaseline.current) { baseline.current = formState; captureBaseline.current = false }
    const dirty = formState !== baseline.current
    setUnsavedChanges(dirty || saving, undefined, saving ? { message: '模板正在保存，请等待完成。', blocked: true } : undefined)
    const guard = (event: BeforeUnloadEvent) => { if (dirty || saving) { event.preventDefault(); event.returnValue = '' } }
    window.addEventListener('beforeunload', guard)
    return () => { setUnsavedChanges(false); window.removeEventListener('beforeunload', guard) }
  }, [dialogOpen, formState, saving, setUnsavedChanges])
  const closeEditor = () => { if (!saving) requestNavigation(() => setDialogOpen(false)) }

  return (
    <Box>
      {!embedded && <PageHeader title="日报字段模板" subtitle="配置之后新建日报的填报栏目与统计口径" action={<Button variant="contained" startIcon={<AddIcon />} onClick={openCreate}>新建模板</Button>} />}
      {embedded && <Paper variant="outlined" sx={{ p: 2, mb: 2 }}><Stack direction="row" alignItems="center" gap={2}><Box sx={{ flex: 1 }}><Typography fontWeight={700}>日报字段模板</Typography><Typography variant="body2" color="text.secondary">模板变更作用于之后新建的日报，已有日报保持原有栏目。</Typography></Box><Button variant="contained" startIcon={<AddIcon />} onClick={openCreate}>新建模板</Button></Stack></Paper>}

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
                    {(tpl.sections || []).filter((s) => s.enabled !== false).slice(0, 4).map((s) => (
                      <Chip key={s.key} size="small" label={s.label} sx={{ bgcolor: '#EEF2F6', color: '#1F2933', fontWeight: 500 }} />
                    ))}
                    {(tpl.sections || []).filter(s => s.enabled !== false).length > 4 && <Typography variant="caption" color="text.secondary">等 {(tpl.sections || []).filter(s => s.enabled !== false).length} 个字段</Typography>}
                  </Stack>
                </TableCell>
                <TableCell>
                  <Chip size="small" label={tpl.is_active ? '启用' : '停用'} color={tpl.is_active ? 'success' : 'default'} />
                </TableCell>
                <TableCell align="right">
                  <IconButton size="small" aria-label={`编辑模板 ${tpl.name}`} onClick={() => openEdit(tpl)}><EditIcon fontSize="small" /></IconButton>
                  <IconButton size="small" color="error" aria-label={`删除模板 ${tpl.name}`} onClick={() => setDeleteTarget(tpl)}><DeleteOutlineIcon fontSize="small" /></IconButton>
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

      <Dialog open={dialogOpen} onClose={closeEditor} maxWidth="lg" fullWidth>
        <DialogTitle>{editing ? `编辑模板 · ${editing.name}` : '新建日报模板'}</DialogTitle>
        <DialogContent>
          <Stack spacing={2.5} sx={{ pt: 1 }}>
            <Grid container spacing={2}><Grid item xs={12} sm={6}><TextField fullWidth label="模板名称" disabled={saving} value={name} onChange={e => setName(e.target.value)} /></Grid><Grid item xs={12} sm={6}><Autocomplete disabled={saving} size="small" options={[...projects.map(p => ({ id: p.id, name: p.name, code: p.code })), ...(project && !projects.some(p => p.id === project.id) ? [project] : [])]} getOptionLabel={(o: ProjectOption) => `${o.name}（${o.code}）`} value={project} isOptionEqualToValue={(option, value) => option.id === value.id} onChange={(_, value) => { setProject(value); setScopeProjectId(value?.id || null) }} renderInput={params => <TextField {...params} label="适用范围" helperText="留空时作为全局默认；选择项目时作为该项目模板。" />} noOptionsText="无项目" /></Grid></Grid>
            <Grid container spacing={2}>
              <Grid item xs={12} md={8}>
                <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mb: 1.5 }}><Typography fontWeight={700}>填报字段 · {sections.length} 项</Typography><Button size="small" startIcon={<AddIcon />} disabled={saving} onClick={addSection}>添加字段</Button></Stack>
                <Stack spacing={1.5}>
                  {sections.map((s, idx) => <Paper key={s.key} variant="outlined" sx={{ p: 1.5, opacity: s.enabled === false ? 0.65 : 1 }}>
                    <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap">
                      <TextField label={`字段 ${idx + 1}`} disabled={saving} size="small" value={s.label} onChange={e => updateSection(idx, { label: e.target.value })} sx={{ flex: 1, minWidth: 150 }} />
                      <FormControlLabel control={<Switch size="small" disabled={saving} checked={s.enabled !== false} onChange={e => updateSection(idx, { enabled: e.target.checked })} />} label="显示" sx={{ mr: 0 }} />
                      <Tooltip title="上移"><span><IconButton aria-label={`上移字段 ${s.label}`} size="small" disabled={saving || idx === 0} onClick={() => { setExpandedField(null); moveSection(idx, -1) }}><ArrowUpwardIcon fontSize="small" /></IconButton></span></Tooltip>
                      <Tooltip title="下移"><span><IconButton aria-label={`下移字段 ${s.label}`} size="small" disabled={saving || idx === sections.length - 1} onClick={() => { setExpandedField(null); moveSection(idx, 1) }}><ArrowDownwardIcon fontSize="small" /></IconButton></span></Tooltip>
                      <IconButton aria-label={`删除字段 ${s.label}`} size="small" color="error" disabled={saving} onClick={() => { setExpandedField(null); removeSection(idx) }}><DeleteOutlineIcon fontSize="small" /></IconButton>
                    </Stack>
                    <Stack direction="row" gap={1.5} alignItems="center" flexWrap="wrap" sx={{ mt: 1.5 }}>
                      <TextField select size="small" label="输入类型" disabled={saving} value={s.field_type || 'textarea'} onChange={e => updateSection(idx, { field_type: e.target.value as TemplateSection['field_type'] })} sx={{ minWidth: 145 }}><MenuItem value="text">短文本</MenuItem><MenuItem value="textarea">长文本</MenuItem><MenuItem value="number">数值</MenuItem><MenuItem value="date">日期</MenuItem><MenuItem value="select">单选</MenuItem><MenuItem value="multiselect">多选</MenuItem><MenuItem value="boolean">是 / 否</MenuItem></TextField>
                      <FormControlLabel control={<Switch size="small" disabled={saving} checked={!!s.required} onChange={e => updateSection(idx, { required: e.target.checked })} />} label="必填" sx={{ m: 0 }} />
                      <Button size="small" onClick={() => setExpandedField(expandedField === idx ? null : idx)} aria-expanded={expandedField === idx}>{expandedField === idx ? '收起统计设置' : '单位、选项与汇总'}</Button>
                    </Stack>
                    <Collapse in={expandedField === idx}><Grid container spacing={1.5} sx={{ pt: 2 }}><Grid item xs={12} sm={6}><TextField fullWidth size="small" disabled={saving} label={s.field_type === 'select' || s.field_type === 'multiselect' ? '可选项' : '单位'} value={s.field_type === 'select' || s.field_type === 'multiselect' ? (s.options || []).join('、') : s.unit || ''} onChange={e => updateSection(idx, s.field_type === 'select' || s.field_type === 'multiselect' ? { options: e.target.value.split(/[、,，]/).map(v => v.trim()).filter(Boolean) } : { unit: e.target.value })} helperText={s.field_type === 'select' || s.field_type === 'multiselect' ? '多项使用顿号或逗号分隔。' : '保持同类数量的单位一致。'} /></Grid><Grid item xs={12} sm={6}><TextField fullWidth select size="small" disabled={saving} label="汇总方式" value={s.aggregation || 'none'} onChange={e => updateSection(idx, { aggregation: e.target.value as TemplateSection['aggregation'], analysis_enabled: e.target.value !== 'none' })}><MenuItem value="none">不汇总</MenuItem><MenuItem value="sum">求和</MenuItem><MenuItem value="avg">平均</MenuItem><MenuItem value="latest">最新值</MenuItem><MenuItem value="count">计数</MenuItem></TextField></Grid></Grid></Collapse>
                  </Paper>)}
                </Stack>
              </Grid>
              <Grid item xs={12} md={4}><Paper variant="outlined" sx={{ p: 2, bgcolor: 'background.default', position: { md: 'sticky' }, top: 0 }}><Typography fontWeight={700}>填报栏目预览</Typography><Typography variant="body2" color="text.secondary" sx={{ mt: 0.5, mb: 2 }}>按当前显示状态与顺序预览；保存后用于新建日报。</Typography>{sections.filter(s => s.enabled !== false).map(s => <Box key={s.key} sx={{ py: 1.25, borderTop: '1px solid', borderColor: 'divider' }}><Typography variant="body2">{s.label}{s.required ? ' *' : ''}</Typography><Typography variant="caption" color="text.secondary">{s.unit || ((s.field_type === 'select' || s.field_type === 'multiselect') ? (s.options || []).join('、') : '待填报')}</Typography></Box>)}</Paper></Grid>
            </Grid>
          </Stack>
        </DialogContent>
        <DialogActions><Button disabled={saving} onClick={closeEditor}>取消</Button><Button variant="contained" onClick={handleSave} disabled={saving}>{saving ? '保存中…' : '保存模板'}</Button></DialogActions>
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
