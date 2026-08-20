/** ImageUploader — 拖拽批量上传 */
import React, { useState, useCallback, useEffect, useMemo } from 'react'
import { Autocomplete, Box, Button, Typography, LinearProgress, Paper, Select, MenuItem, FormControl, InputLabel, TextField, Alert, createFilterOptions } from '@mui/material'
import CloudUploadIcon from '@mui/icons-material/CloudUpload'
import { imagesApi } from '../../api/images'
import { useProject } from '../../store/ProjectContext'
import { NODE_TYPE_LABELS, type Workpoint, type CaptureMethod } from '../../types'
import { CAPTURE_METHOD_LABELS } from '../../utils/constants'

interface Props {
  workpoints: Workpoint[]
  onUploaded?: (workpointId: string) => void
  onError?: (msg: string) => void
}

const workpointFilter = createFilterOptions<Workpoint>({
  stringify: (item) => `${item.name} ${item.code || ''}`,
})

const ImageUploader: React.FC<Props> = ({ workpoints, onUploaded, onError }) => {
  const [dragOver, setDragOver] = useState(false)
  const [files, setFiles] = useState<File[]>([])
  const [uploading, setUploading] = useState(false)
  const [selectedPath, setSelectedPath] = useState<string[]>([])
  const [workpointId, setWorkpointId] = useState('')
  const [captureMethod, setCaptureMethod] = useState<CaptureMethod>('phone')
  const { currentProject } = useProject()

  const childrenByParent = useMemo(() => {
    const groups = new Map<string, Workpoint[]>()
    workpoints.forEach((item) => {
      if (!item.parent_id) return
      groups.set(item.parent_id, [...(groups.get(item.parent_id) || []), item])
    })
    return groups
  }, [workpoints])
  const rootWorkpoints = useMemo(
    () => workpoints.filter((item) => !item.parent_id && childrenByParent.has(item.id)),
    [childrenByParent, workpoints],
  )
  const selectionLevels = useMemo(() => {
    const levels = [rootWorkpoints]
    selectedPath.forEach((id) => {
      const children = childrenByParent.get(id) || []
      if (children.length) levels.push(children)
    })
    return levels
  }, [childrenByParent, rootWorkpoints, selectedPath])

  useEffect(() => {
    setSelectedPath([])
    setWorkpointId('')
  }, [currentProject?.id])

  const getLevelLabel = (options: Workpoint[], index: number) => {
    const prefix = ['①', '②', '③', '④', '⑤', '⑥'][index] || `第${index + 1}级`
    const isLeafLevel = options.length > 0 && options.every((item) => !childrenByParent.has(item.id))
    if (isLeafLevel) return `${prefix} 填报分项`
    const nodeTypes = [...new Set(options.map((item) => item.node_type))]
    if (nodeTypes.length === 1 && nodeTypes[0] === 'unit' && options.every((item) => /bridge/i.test(item.name))) {
      return `${prefix} 桥梁工程`
    }
    return nodeTypes.length === 1 ? `${prefix} ${NODE_TYPE_LABELS[nodeTypes[0]]}` : `${prefix} 清单层级`
  }

  const getItemCode = (item: Workpoint) => {
    const parts = item.code?.split('-ITEM-')
    return (parts && parts[parts.length - 1]) || item.code || '未编码'
  }
  const getOptionLabel = (item: Workpoint, isLeafLevel: boolean) => (
    isLeafLevel ? `${getItemCode(item)} · ${item.name}` : item.name
  )

  const selectAtLevel = (levelIndex: number, item: Workpoint | null) => {
    const nextPath = item ? [...selectedPath.slice(0, levelIndex), item.id] : selectedPath.slice(0, levelIndex)
    setSelectedPath(nextPath)
    setWorkpointId(item && !childrenByParent.has(item.id) ? item.id : '')
  }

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
        {selectionLevels.map((options, levelIndex) => {
          const selected = options.find((item) => item.id === selectedPath[levelIndex]) || null
          const isLeafLevel = options.length > 0 && options.every((item) => !childrenByParent.has(item.id))
          return (
            <Autocomplete
              key={`${levelIndex}-${selectedPath[levelIndex - 1] || 'root'}`}
              size="small"
              options={options}
              value={selected}
              onChange={(_, value) => selectAtLevel(levelIndex, value)}
              getOptionLabel={(item) => getOptionLabel(item, isLeafLevel)}
              filterOptions={workpointFilter}
              isOptionEqualToValue={(option, value) => option.id === value.id}
              renderInput={(params) => (
                <TextField
                  {...params}
                  required={isLeafLevel}
                  label={getLevelLabel(options, levelIndex)}
                  placeholder={isLeafLevel ? '输入名称或编码搜索' : '选择或搜索'}
                />
              )}
              sx={{ minWidth: 220, flex: isLeafLevel ? 1.2 : 1 }}
            />
          )
        })}
        <FormControl size="small" sx={{ minWidth: 120 }}>
          <InputLabel>采集方式</InputLabel>
          <Select value={captureMethod} onChange={(e) => setCaptureMethod(e.target.value as CaptureMethod)} label="采集方式">
            {Object.entries(CAPTURE_METHOD_LABELS).map(([k, v]) => (
              <MenuItem key={k} value={k}>{v}</MenuItem>
            ))}
          </Select>
        </FormControl>
      </Box>
      {!workpointId && <Alert severity="info" sx={{ mb: 2 }}>按清单树逐级定位。桥梁会继续显示上部结构、下部结构等层级，直至选择最终填报分项。</Alert>}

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
