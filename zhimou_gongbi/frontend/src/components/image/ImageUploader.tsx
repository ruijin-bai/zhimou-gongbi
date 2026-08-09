/** ImageUploader — 拖拽批量上传 */
import React, { useState, useCallback } from 'react'
import { Box, Button, Typography, LinearProgress, Paper, Select, MenuItem, FormControl, InputLabel } from '@mui/material'
import CloudUploadIcon from '@mui/icons-material/CloudUpload'
import { imagesApi } from '../../api/images'
import { useProject } from '../../store/ProjectContext'
import type { Workpoint, CaptureMethod } from '../../types'
import { CAPTURE_METHOD_LABELS } from '../../utils/constants'

interface Props {
  workpoints: Workpoint[]
  onUploaded?: () => void
  onError?: (msg: string) => void
}

const ImageUploader: React.FC<Props> = ({ workpoints, onUploaded, onError }) => {
  const [dragOver, setDragOver] = useState(false)
  const [files, setFiles] = useState<File[]>([])
  const [uploading, setUploading] = useState(false)
  const [progress, setProgress] = useState(0)
  const [workpointId, setWorkpointId] = useState('')
  const [captureMethod, setCaptureMethod] = useState<CaptureMethod>('phone')
  const { currentProject } = useProject()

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
    if (files.length === 0) return
    setUploading(true)
    setProgress(0)
    try {
      const res = await imagesApi.upload(files, workpointId || undefined, undefined, captureMethod, currentProject?.id)
      setProgress(100)
      setFiles([])
      onUploaded?.()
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
        <FormControl size="small" sx={{ minWidth: 200 }}>
          <InputLabel>选择工点</InputLabel>
          <Select value={workpointId} onChange={(e) => setWorkpointId(e.target.value)} label="选择工点">
            {workpoints.map((wp) => (
              <MenuItem key={wp.id} value={wp.id}>{wp.name}</MenuItem>
            ))}
          </Select>
        </FormControl>
        <FormControl size="small" sx={{ minWidth: 120 }}>
          <InputLabel>采集方式</InputLabel>
          <Select value={captureMethod} onChange={(e) => setCaptureMethod(e.target.value as CaptureMethod)} label="采集方式">
            {Object.entries(CAPTURE_METHOD_LABELS).map(([k, v]) => (
              <MenuItem key={k} value={k}>{v}</MenuItem>
            ))}
          </Select>
        </FormControl>
      </Box>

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
          {uploading && <LinearProgress variant="determinate" value={progress} sx={{ mb: 1 }} />}
          <Button variant="contained" color="primary" onClick={handleUpload} disabled={uploading || files.length === 0}>
            {uploading ? '上传中...' : `上传 ${files.length} 个文件`}
          </Button>
        </Box>
      )}
    </Paper>
  )
}

export default ImageUploader
