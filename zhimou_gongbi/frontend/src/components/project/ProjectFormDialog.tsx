/**
 * ProjectFormDialog — 新建/编辑项目弹窗
 * 字段：名称 / 编号 / 国家 / 位置 / 项目经理 / 开工日期 / 状态 / 描述 / 启用状态（编辑时）
 */
import React, { useState, useEffect, useRef } from 'react'
import {
  Dialog, DialogTitle, DialogContent, DialogActions, TextField, Button,
  MenuItem, Box, FormControl, InputLabel, Select, Typography,
} from '@mui/material'
import { projectsApi } from '../../api/projects'
import type { Project, ProjectStatus } from '../../types'
import { useUIContext } from '../../store/UIContext'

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
  timezone: string
  weekly_report_end_weekday: number | ''
  data_environment: 'production' | 'demo' | 'legacy_unknown'
}

const EMPTY: FormState = {
  name: '', code: '', country: '', location: '', manager: '',
  start_date: '', status: 'active', description: '', is_active: true,
  timezone: '', weekly_report_end_weekday: '', data_environment: 'legacy_unknown',
}

interface Props {
  open: boolean
  initial?: Project | null
  onClose: () => void
  onSaved: () => void
}

const ProjectFormDialog: React.FC<Props> = ({ open, initial, onClose, onSaved }) => {
  const { setUnsavedChanges } = useUIContext()
  const [form, setForm] = useState<FormState>(EMPTY)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [baseline, setBaseline] = useState('')
  const [discard, setDiscard] = useState(false)
  const busy = useRef(false)
  const dirty = JSON.stringify(form) !== baseline
  useEffect(() => {
    if (!open) return
    setUnsavedChanges(dirty || saving, undefined, saving ? { blocked: true, message: '项目正在保存，请等待完成。' } : undefined)
    const guard = (event: BeforeUnloadEvent) => { if (dirty || saving) { event.preventDefault(); event.returnValue = '' } }
    window.addEventListener('beforeunload', guard)
    return () => { setUnsavedChanges(false); window.removeEventListener('beforeunload', guard) }
  }, [open, dirty, saving, setUnsavedChanges])

  useEffect(() => {
    if (!open) return
    setError('')
    setDiscard(false)
    if (initial) {
      const restored = {
        name: initial.name,
        code: initial.code,
        country: initial.country || '',
        location: initial.location || '',
        manager: initial.manager || '',
        start_date: initial.start_date || '',
        status: initial.status,
        description: initial.description || '',
        is_active: initial.is_active,
        timezone: initial.timezone || '',
        weekly_report_end_weekday: initial.weekly_report_end_weekday ?? '' as const,
        data_environment: initial.data_environment || 'legacy_unknown' as const,
      }
      setForm(restored)
      setBaseline(JSON.stringify(restored))
    } else {
      setForm(EMPTY)
      setBaseline(JSON.stringify(EMPTY))
    }
  }, [open, initial])

  const setField = (key: keyof FormState, value: any) => setForm({ ...form, [key]: value })
  const close = () => {
    if (busy.current) return
    if (JSON.stringify(form) !== baseline) setDiscard(true)
    else onClose()
  }

  const handleSave = async () => {
    if (busy.current) return
    if (!form.name.trim() || !form.code.trim()) {
      setError('请填写项目名称和编号')
      return
    }
    busy.current = true
    setSaving(true)
    setError('')
    try {
      const payload = {
        name: form.name.trim(),
        code: form.code.trim(),
        country: form.country || null,
        location: form.location || null,
        manager: form.manager || null,
        status: form.status,
        description: form.description || null,
        start_date: form.start_date || null,
        is_active: form.is_active,
        timezone: form.timezone || null,
        weekly_report_end_weekday: form.weekly_report_end_weekday === '' ? null : form.weekly_report_end_weekday,
        data_environment: form.data_environment,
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
      busy.current = false
      setSaving(false)
    }
  }

  return (
    <><Dialog open={open} onClose={close} disableEscapeKeyDown={saving} maxWidth="sm" fullWidth>
      <DialogTitle sx={{ color: '#1F2933' }}>{initial ? '编辑项目' : '新建项目'}</DialogTitle>
      <DialogContent>
        <Box component="fieldset" disabled={saving} sx={{ display: 'flex', flexDirection: 'column', gap: 2, mt: 1, border: 0, p: 0, minWidth: 0 }}>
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
          <TextField label="项目时区" value={form.timezone} onChange={e => setField('timezone', e.target.value)} helperText="IANA名称，例如Africa/Lagos；未配置不猜测施工日期" />
          <TextField select label="周报结算日" value={form.weekly_report_end_weekday} onChange={e => setField('weekly_report_end_weekday', e.target.value === '' ? '' : Number(e.target.value))} helperText="例如周四结算：周五至下周四，起止日均计入。旧报告保留原周期；计划日期不变。">
            <MenuItem value="">沿用自然周（周一至周日）</MenuItem>
            {['周一', '周二', '周三', '周四', '周五', '周六', '周日'].map((label, day) => <MenuItem key={day} value={day}>{label}</MenuItem>)}
          </TextField>
          <TextField select label="数据环境" value={form.data_environment} onChange={e => setField('data_environment', e.target.value)}>
            <MenuItem value="legacy_unknown">历史未配置</MenuItem><MenuItem value="production">实际业务</MenuItem><MenuItem value="demo">独立演示环境</MenuItem>
          </TextField>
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
        <Button disabled={saving} onClick={close}>取消</Button>
        <Button variant="contained" onClick={handleSave} disabled={saving}>
          {saving ? '保存中...' : '保存'}
        </Button>
      </DialogActions>
    </Dialog><Dialog open={open && discard} onClose={() => setDiscard(false)} maxWidth="xs" fullWidth>
      <DialogTitle>项目输入尚未保存</DialogTitle>
      <DialogContent><Typography>放弃后，本次输入将丢失。</Typography></DialogContent>
      <DialogActions><Button onClick={() => setDiscard(false)}>继续编辑</Button><Button color="error" onClick={() => { setDiscard(false); onClose() }}>放弃输入</Button></DialogActions>
    </Dialog></>
  )
}

export default ProjectFormDialog
