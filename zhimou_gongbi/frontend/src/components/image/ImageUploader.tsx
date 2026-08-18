/** ImageUploader — 拖拽批量上传 */
import React, { useState, useCallback } from 'react'
import { Autocomplete, Box, Button, Typography, LinearProgress, Paper, Select, MenuItem, FormControl, InputLabel, TextField, Alert } from '@mui/material'
import CloudUploadIcon from '@mui/icons-material/CloudUpload'
import { imagesApi } from '../../api/images'
import { useProject } from '../../store/ProjectContext'
import type { Workpoint, CaptureMethod } from '../../types'
import { CAPTURE_METHOD_LABELS } from '../../utils/constants'

interface Props {
  workpoints: Workpoint[]
  onUploaded?: (workpointId: string) => void
  onError?: (msg: string) => void
}

const ImageUploader: React.FC<Props> = ({ workpoints, onUploaded, onError }) => {
  const [dragOver, setDragOver] = useState(false)
  const [files, setFiles] = useState<File[]>([])
  const [uploading, setUploading] = useState(false)
  const [workpointId, setWorkpointId] = useState('')
  const [captureMethod, setCaptureMethod] = useState<CaptureMethod>('phone')
  const { currentProject } = useProject()
  const parentIds = new Set(workpoints.map((item) => item.parent_id).filter(Boolean))
  const reportableWorkpoints = workpoints.filter((item) => !parentIds.has(item.id))
  const selectedWorkpoint = reportableWorkpoints.find((item) => item.id === workpointId) || null

  const handleDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault()
    setDragOver(false)
    const droppedFiles = Array.from(e.dataTransfer.files)
    setFiles((prev) => [...prev, ...droppedFiles])
  }, [])

  const handleSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const fileList = e.target.files
    if (fileList) {
      setFiles((prev) => [...prev, ...Array.from(fileList)])
    }
  }

  const handleUpload = async () => {
    if (files.length === 0 || !workpointId) return
    setUploading(true)
    try {
      await imagesApi.upload(files, workpointId || undefined, undefined, captureMethod, currentProject?.id)
      setFiles([])
      onUploaded?.(workpointId)
    } catch (err: any) {
      console.error('上传失败:', err)
      onError?.(err?.response?.data?.message || err?.message || '上传失败，请重试')
    } finally {
      setUploading(false)
    }
  }

  return (
    <Paper sx={{ p: 3, bgcolor: '#FFFFFF', border: '1px solid #E2E8F0' }}>
      <Box sx={{ display: 'flex', gap: 2, mb: 2, flexWrap: 'wrap' }}>
        <Autocomplete
          size="small"
          options={reportableWorkpoints}
          value={selectedWorkpoint}
          onChange={(_, value) => setWorkpointId(value?.id || '')}
          getOptionLabel={(wp) => `${wp.name}${wp.code ? `（${wp.code}）` : ''}`}
          isOptionEqualToValue={(option, value) => option.id === value.id}
          renderInput={(params) => <TextField {...params} required label="填报分项" placeholder="输入名称或编码搜索" />}
          sx={{ minWidth: 320, flex: 1 }}
        />
        <FormControl size="small" sx={{ minWidth: 120 }}>
          <InputLabel>采集方式</InputLabel>
          <Select value={captureMethod} onChange={(e) => setCaptureMethod(e.target.value as CaptureMethod)} label="采集方式">
            {Object.entries(CAPTURE_METHOD_LABELS).map(([k, v]) => (
              <MenuItem key={k} value={k}>{v}</MenuItem>
            ))}
          </Select>
        </FormControl>
      </Box>
      {!workpointId && <Alert severity="info" sx={{ mb: 2 }}>先确定填报分项，上传后的影像将自动进入该分项的识别与日报流程。</Alert>}

      <Box
        onDragOver={(e) => { e.preventDefault(); setDragOver(true) }}
        onDragLeave={() => setDragOver(false)}
        onDrop={handleDrop}
        sx={{
          border: `2px dashed ${dragOver ? '#1565A0' : '#E2E8F0'}`,
          borderRadius: 2,
          p: 4,
          textAlign: 'center',
          cursor: 'pointer',
          bgcolor: dragOver ? 'rgba(21,101,160,0.08)' : 'transparent',
          transition: 'all 0.2s',
        }}
        onClick={() => document.getElementById('file-input')?.click()}
      >
        <input id="file-input" type="file" multiple accept="image/*,video/*" onChange={handleSelect} style={{ display: 'none' }} />
        <CloudUploadIcon sx={{ fontSize: 48, color: '#1565A0', mb: 1 }} />
        <Typography variant="body1" sx={{ color: '#1F2933' }}>拖拽文件到此处或点击选择</Typography>
        <Typography variant="body2" sx={{ color: '#5A6675', mt: 0.5 }}>支持 JPG/PNG/MP4，单文件 ≤ 50MB</Typography>
      </Box>

      {files.length > 0 && (
        <Box sx={{ mt: 2 }}>
          <Typography variant="body2" sx={{ color: '#5A6675', mb: 1 }}>已选择 {files.length} 个文件</Typography>
          {uploading && <LinearProgress sx={{ mb: 1 }} />}
          <Button variant="contained" color="primary" onClick={handleUpload} disabled={uploading || files.length === 0 || !workpointId}>
            {uploading ? '上传中...' : `上传 ${files.length} 个文件`}
          </Button>
        </Box>
      )}
    </Paper>
  )
}

export default ImageUploader
