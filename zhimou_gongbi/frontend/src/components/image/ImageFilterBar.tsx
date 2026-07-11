/** ImageFilterBar — 筛选条 */
import React from 'react'
import { Box, Select, MenuItem, FormControl, InputLabel, TextField, Button } from '@mui/material'
import RefreshIcon from '@mui/icons-material/Refresh'
import type { Workpoint, CaptureMethod, RecognitionStatus } from '../../types'
import { CAPTURE_METHOD_LABELS, RECOGNITION_STATUS_LABELS } from '../../utils/constants'

interface Props {
  workpoints: Workpoint[]
  filters: {
    workpoint_id?: string
    part_id?: string
    recognition_status?: string
    capture_method?: string
  }
  onFilterChange: (filters: any) => void
  onReset?: () => void
}

const ImageFilterBar: React.FC<Props> = ({ workpoints, filters, onFilterChange, onReset }) => {
  return (
    <Box sx={{ display: 'flex', gap: 2, mb: 2, flexWrap: 'wrap', alignItems: 'center' }}>
      <FormControl size="small" sx={{ minWidth: 180 }}>
        <InputLabel>工点</InputLabel>
        <Select value={filters.workpoint_id || ''} onChange={(e) => onFilterChange({ ...filters, workpoint_id: e.target.value })} label="工点">
          <MenuItem value="">全部工点</MenuItem>
          {workpoints.map((wp) => <MenuItem key={wp.id} value={wp.id}>{wp.name}</MenuItem>)}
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
      {onReset && (
        <Button size="small" startIcon={<RefreshIcon />} onClick={onReset} sx={{ color: '#5A6675' }}>重置</Button>
      )}
    </Box>
  )
}

export default ImageFilterBar
