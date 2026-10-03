import { useEffect, useRef, useState } from 'react'
import { Alert, Button, MenuItem, Stack, TextField, Typography } from '@mui/material'
import { imagesApi } from '../../api/images'
import type { SiteImage } from '../../types'
import { closureError, useClosureContext } from './closureContext'

export default function EvidencePicker({ label, value, onChange, workpointId, disabled = false }: {
  label: string; value: string; onChange: (id: string) => void; workpointId?: string | null; disabled?: boolean
}) {
  const { key, projectId, isCurrent, user } = useClosureContext()
  const [images, setImages] = useState<SiteImage[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const request = useRef(0)
  const canUpload = ['technician', 'project_manager', 'manager', 'admin'].includes(user?.role || '')
  useEffect(() => {
    const seq = ++request.current
    setImages([]); setError('')
    if (!projectId) return
    imagesApi.list({ project_id: projectId, page_size: 100 }).then(res => {
      if (isCurrent(key) && seq === request.current) setImages(res.data.items || [])
    }).catch(e => { if (isCurrent(key) && seq === request.current) setError(closureError(e, '影像加载失败')) })
    return () => { request.current += 1 }
  }, [key, projectId, isCurrent])
  const options = images.filter(image => image.project_id === projectId && (!workpointId || !image.workpoint_id || image.workpoint_id === workpointId))
  const upload = async (file?: File) => {
    if (!file || !projectId || !isCurrent(key)) return
    setBusy(true); setError('')
    try {
      const res = await imagesApi.uploadOne(file, workpointId || undefined, undefined, 'phone', projectId, undefined, crypto.randomUUID())
      if (!isCurrent(key)) return
      const image = res.data?.[0]
      if (!image?.id || image.project_id !== projectId) throw new Error('上传返回的影像未属于当前项目')
      setImages(items => [image, ...items.filter(item => item.id !== image.id)])
      onChange(image.id)
    } catch (e) { if (isCurrent(key)) setError(closureError(e, '上传失败')) }
    finally { if (isCurrent(key)) setBusy(false) }
  }
  return <Stack spacing={0.75} sx={{ minWidth: 0 }}>
    <TextField select fullWidth size="small" label={label} SelectProps={{ inputProps: { 'aria-label': label } }} value={value} disabled={disabled || busy} onChange={e => onChange(e.target.value)}>
      <MenuItem value="">请选择本项目已上传影像</MenuItem>
      {value && !options.some(image => image.id === value) && <MenuItem value={value}>已关联影像 · {value}</MenuItem>}
      {options.map(image => <MenuItem key={image.id} value={image.id} sx={{ whiteSpace: 'normal', overflowWrap: 'anywhere' }}>{image.original_filename || image.id}</MenuItem>)}
    </TextField>
    {canUpload && <Button component="label" size="small" variant="outlined" disabled={disabled || busy} sx={{ alignSelf: 'flex-start' }}>{busy ? '上传中…' : `上传${label}`}<input aria-label={`上传${label}`} type="file" accept="image/*" hidden onChange={e => { const file = e.target.files?.[0]; e.target.value = ''; void upload(file) }} /></Button>}
    <Typography variant="caption" color="text.secondary">使用已保存的影像编号；发现、整改、复查分别留证。</Typography>
    {error && <Alert severity="error">{error}</Alert>}
  </Stack>
}
