/** ImageFilterBar — 筛选条 */
import React from 'react'
import { Box, Select, MenuItem, FormControl, InputLabel, Button, TextField } from '@mui/material'
import WorkpointPicker from '../common/WorkpointPicker'
import RefreshIcon from '@mui/icons-material/Refresh'
import type { Workpoint, UploaderBrief } from '../../types'
import { CAPTURE_METHOD_LABELS, RECOGNITION_STATUS_LABELS } from '../../utils/constants'

interface Props {
  workpoints: Workpoint[]
  /** 项目内去重上传人（用于"上传人"筛选） */
  uploaders?: UploaderBrief[]
  filters: {
    workpoint_id?: string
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
  const advancedCount = [filters.recognition_status, filters.capture_method, filters.start_date, filters.end_date].filter(Boolean).length
  const hasFilters = Object.values(filters).some(Boolean)
  return (
    <Box sx={{ mb: 2 }}>
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: 'minmax(0, 1fr) 180px auto' }, gap: 1.5, alignItems: 'start' }}>
        <WorkpointPicker workpoints={workpoints} value={filters.workpoint_id || ''} onChange={id => onFilterChange({ ...filters, workpoint_id: id })} label="施工分项" allowEmpty emptyLabel="全部分项" sx={{ minWidth: 0 }} />
        <FormControl size="small"><InputLabel>上传人</InputLabel><Select value={filters.uploader_id || ''} onChange={e => onFilterChange({ ...filters, uploader_id: e.target.value })} label="上传人"><MenuItem value="">全部上传人</MenuItem><MenuItem value="me">我上传的</MenuItem>{uploaders.map(u => <MenuItem key={u.id} value={u.id}>{u.name}</MenuItem>)}</Select></FormControl>
        {onReset && <Button size="small" startIcon={<RefreshIcon />} disabled={!hasFilters} onClick={onReset} sx={{ mt: 0.5, color: '#5A6675', justifySelf: 'start' }}>重置筛选</Button>}
      </Box>
      <Box component="details" sx={{ mt: 1.25, '& summary': { fontSize: 12, color: '#5A6675', cursor: 'pointer' } }}>
        <summary>时间、采集方式与识别状态{advancedCount ? ` · 已设置 ${advancedCount} 项` : ''}</summary>
        <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, minmax(0, 1fr))', lg: 'repeat(4, minmax(0, 1fr))' }, gap: 1.5, mt: 1.5 }}>
          <TextField size="small" type="date" label="上传起始" value={filters.start_date || ''} InputLabelProps={{ shrink: true }} onChange={e => { const next = { ...filters }; if (e.target.value) next.start_date = e.target.value; else delete next.start_date; onFilterChange(next) }} />
          <TextField size="small" type="date" label="上传截止" value={filters.end_date || ''} InputLabelProps={{ shrink: true }} onChange={e => { const next = { ...filters }; if (e.target.value) next.end_date = e.target.value; else delete next.end_date; onFilterChange(next) }} />
          <FormControl size="small"><InputLabel>采集方式</InputLabel><Select value={filters.capture_method || ''} onChange={e => onFilterChange({ ...filters, capture_method: e.target.value })} label="采集方式"><MenuItem value="">全部</MenuItem>{Object.entries(CAPTURE_METHOD_LABELS).map(([key, value]) => <MenuItem key={key} value={key}>{value}</MenuItem>)}</Select></FormControl>
          <FormControl size="small"><InputLabel>识别状态</InputLabel><Select value={filters.recognition_status || ''} onChange={e => onFilterChange({ ...filters, recognition_status: e.target.value })} label="识别状态"><MenuItem value="">全部</MenuItem>{Object.entries(RECOGNITION_STATUS_LABELS).map(([key, value]) => <MenuItem key={key} value={key}>{value}</MenuItem>)}</Select></FormControl>
        </Box>
      </Box>
    </Box>
  )
}

export default ImageFilterBar
