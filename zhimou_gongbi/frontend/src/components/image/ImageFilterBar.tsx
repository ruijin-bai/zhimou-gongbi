/** ImageFilterBar — 筛选条 */
import React from 'react'
import { Box, Select, MenuItem, FormControl, InputLabel, Button, TextField } from '@mui/material'
import RefreshIcon from '@mui/icons-material/Refresh'
import type { Workpoint, CaptureMethod, RecognitionStatus, UploaderBrief } from '../../types'
import { CAPTURE_METHOD_LABELS, RECOGNITION_STATUS_LABELS } from '../../utils/constants'

interface Props {
  workpoints: Workpoint[]
  /** 项目内去重上传人（用于"上传人"筛选） */
  uploaders?: UploaderBrief[]
  filters: {
    workpoint_id?: string
    part_id?: string
    recognition_status?: string
    capture_method?: string
    /** 上传人：''=全部；'me'=当前用户；否则为 userId */
    uploader_id?: string
    /** 上传时间范围（YYYY-MM-DD） */
    start_date?: string
    end_date?: string
  }
  onFilterChange: (filters: any) => void
  onReset?: () => void
}

const ImageFilterBar: React.FC<Props> = ({ workpoints, uploaders = [], filters, onFilterChange, onReset }) => {
  return (
    <Box sx={{ display: 'flex', gap: 2, mb: 2, flexWrap: 'wrap', alignItems: 'center' }}>
      <FormControl size="small" sx={{ minWidth: 180 }}>
        <InputLabel>工点</InputLabel>
        <Select value={filters.workpoint_id || ''} onChange={(e) => onFilterChange({ ...filters, workpoint_id: e.target.value })} label="工点">
          <MenuItem value="">全部工点</MenuItem>
          {workpoints.map((wp) => <MenuItem key={wp.id} value={wp.id}>{wp.name}</MenuItem>)}
        </Select>
      </FormControl>

      <FormControl size="small" sx={{ minWidth: 160 }}>
        <InputLabel>上传人</InputLabel>
        <Select value={filters.uploader_id || ''} onChange={(e) => onFilterChange({ ...filters, uploader_id: e.target.value })} label="上传人">
          <MenuItem value="">全部上传人</MenuItem>
          <MenuItem value="me">我上传的</MenuItem>
          {uploaders.map((u) => (
            <MenuItem key={u.id} value={u.id}>{u.name}</MenuItem>
          ))}
        </Select>
      </FormControl>

      <FormControl size="small" sx={{ minWidth: 140 }}>
        <InputLabel>识别状态</InputLabel>
        <Select value={filters.recognition_status || ''} onChange={(e) => onFilterChange({ ...filters, recognition_status: e.target.value })} label="识别状态">
          <MenuItem value="">全部</MenuItem>
          {Object.entries(RECOGNITION_STATUS_LABELS).map(([k, v]) => <MenuItem key={k} value={k}>{v}</MenuItem>)}
        </Select>
      </FormControl>

      <FormControl size="small" sx={{ minWidth: 120 }}>
        <InputLabel>采集方式</InputLabel>
        <Select value={filters.capture_method || ''} onChange={(e) => onFilterChange({ ...filters, capture_method: e.target.value })} label="采集方式">
          <MenuItem value="">全部</MenuItem>
          {Object.entries(CAPTURE_METHOD_LABELS).map(([k, v]) => <MenuItem key={k} value={k}>{v}</MenuItem>)}
        </Select>
      </FormControl>

      <TextField
        size="small"
        type="date"
        label="上传起始"
        value={filters.start_date || ''}
        InputLabelProps={{ shrink: true }}
        onChange={(e) => {
          const next = { ...filters }
          if (e.target.value) next.start_date = e.target.value
          else delete next.start_date
          onFilterChange(next)
        }}
        sx={{ minWidth: 160 }}
      />

      <TextField
        size="small"
        type="date"
        label="上传截止"
        value={filters.end_date || ''}
        InputLabelProps={{ shrink: true }}
        onChange={(e) => {
          const next = { ...filters }
          if (e.target.value) next.end_date = e.target.value
          else delete next.end_date
          onFilterChange(next)
        }}
        sx={{ minWidth: 160 }}
      />

      {onReset && (
        <Button size="small" startIcon={<RefreshIcon />} onClick={onReset} sx={{ color: '#5A6675' }}>重置</Button>
      )}
    </Box>
  )
}

export default ImageFilterBar
