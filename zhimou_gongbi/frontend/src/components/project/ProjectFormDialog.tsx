/**
 * ProjectFormDialog — 新建/编辑项目弹窗
 * 字段：名称 / 编号 / 国家 / 位置 / 项目经理 / 开工日期 / 状态 / 描述 / 启用状态（编辑时）
 */
import React, { useState, useEffect } from 'react'
import {
  Dialog, DialogTitle, DialogContent, DialogActions, TextField, Button,
  MenuItem, Box, FormControl, InputLabel, Select, Typography,
} from '@mui/material'
import { projectsApi } from '../../api/projects'
import type { Project, ProjectStatus } from '../../types'

const STATUS_OPTIONS: { value: ProjectStatus; label: string }[] = [
  { value: 'active', label: '在建' },
  { value: 'completed', label: '完工' },
  { value: 'paused', label: '暂停' },
]

interface FormState {
  name: string
  code: string
  country: string
  location: string
  manager: string
  start_date: string
  status: ProjectStatus
  description: string
  is_active: boolean
}

const EMPTY: FormState = {
  name: '', code: '', country: '', location: '', manager: '',
  start_date: '', status: 'active', description: '', is_active: true,
}

interface Props {
  open: boolean
  initial?: Project | null
  onClose: () => void
  onSaved: () => void
}

const ProjectFormDialog: React.FC<Props> = ({ open, initial, onClose, onSaved }) => {
  const [form, setForm] = useState<FormState>(EMPTY)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!open) return
    setError('')
    if (initial) {
      setForm({
        name: initial.name,
        code: initial.code,
        country: initial.country || '',
        location: initial.location || '',
        manager: initial.manager || '',
        start_date: initial.start_date || '',
        status: initial.status,
        description: initial.description || '',
        is_active: initial.is_active,
      })
    } else {
      setForm(EMPTY)
    }
  }, [open, initial])

  const setField = (key: keyof FormState, value: any) => setForm({ ...form, [key]: value })

  const handleSave = async () => {
    if (!form.name || !form.code) {
      setError('请填写项目名称和编号')
      return
    }
    setSaving(true)
    setError('')
    try {
      const payload = {
        name: form.name,
        code: form.code,
        country: form.country || null,
        location: form.location || null,
        manager: form.manager || null,
        status: form.status,
        description: form.description || null,
        start_date: form.start_date || null,
        is_active: form.is_active,
      }
      if (initial) {
        await projectsApi.update(initial.id, payload)
      } else {
        await projectsApi.create(payload)
      }
      onSaved()
      onClose()
    } catch (e: any) {
      setError(e?.message || '保存失败')
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle sx={{ color: '#1F2933' }}>{initial ? '编辑项目' : '新建项目'}</DialogTitle>
      <DialogContent>
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, mt: 1 }}>
          <TextField label="项目名称" value={form.name} onChange={(e) => setField('name', e.target.value)} />
          <TextField
            label="项目编号"
            value={form.code}
            onChange={(e) => setField('code', e.target.value)}
            helperText="唯一标识，重复将报错"
          />
          <Box sx={{ display: 'flex', gap: 2 }}>
            <TextField label="国家" value={form.country} onChange={(e) => setField('country', e.target.value)} sx={{ flex: 1 }} />
            <TextField label="项目经理" value={form.manager} onChange={(e) => setField('manager', e.target.value)} sx={{ flex: 1 }} />
          </Box>
          <TextField label="项目位置" value={form.location} onChange={(e) => setField('location', e.target.value)} />
          <Box sx={{ display: 'flex', gap: 2 }}>
            <TextField
              label="开工日期" type="date" value={form.start_date}
              onChange={(e) => setField('start_date', e.target.value)}
              InputLabelProps={{ shrink: true }} sx={{ flex: 1 }}
            />
            <FormControl sx={{ flex: 1 }}>
              <InputLabel>状态</InputLabel>
              <Select label="状态" value={form.status} onChange={(e) => setField('status', e.target.value as ProjectStatus)}>
                {STATUS_OPTIONS.map((o) => <MenuItem key={o.value} value={o.value}>{o.label}</MenuItem>)}
              </Select>
            </FormControl>
          </Box>
          <TextField
            label="项目描述" value={form.description}
            onChange={(e) => setField('description', e.target.value)} multiline minRows={2}
          />
          {initial && (
            <FormControl>
              <InputLabel>启用状态</InputLabel>
              <Select
                label="启用状态"
                value={form.is_active ? 'true' : 'false'}
                onChange={(e) => setField('is_active', e.target.value === 'true')}
              >
                <MenuItem value="true">启用</MenuItem>
                <MenuItem value="false">停用</MenuItem>
              </Select>
            </FormControl>
          )}
          {error && <Typography sx={{ color: '#C0392B', fontSize: 14 }}>{error}</Typography>}
        </Box>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>取消</Button>
        <Button variant="contained" onClick={handleSave} disabled={saving}>
          {saving ? '保存中...' : '保存'}
        </Button>
      </DialogActions>
    </Dialog>
  )
}

export default ProjectFormDialog
