/** PeriodSelector — 周期选择器 */
import React from 'react'
import { Box, ToggleButtonGroup, ToggleButton, TextField, MenuItem, FormControl, InputLabel, Select } from '@mui/material'
import type { Workpoint } from '../../types'

interface Props {
  periodType: 'weekly' | 'monthly'
  onPeriodTypeChange: (type: 'weekly' | 'monthly') => void
  dateValue: string
  onDateChange: (value: string) => void
  workpointId: string
  onWorkpointChange: (id: string) => void
  workpoints: Workpoint[]
}

const PeriodSelector: React.FC<Props> = ({
  periodType, onPeriodTypeChange, dateValue, onDateChange,
  workpointId, onWorkpointChange, workpoints,
}) => {
  return (
    <Box sx={{ display: 'flex', gap: 2, mb: 2, flexWrap: 'wrap', alignItems: 'center' }}>
      <ToggleButtonGroup
        value={periodType}
        exclusive
        onChange={(_, v) => v && onPeriodTypeChange(v)}
        size="small"
      >
        <ToggleButton value="weekly" sx={{ color: '#5A6675', '&.Mui-selected': { color: '#1565A0', bgcolor: 'rgba(21,101,160,0.12)' } }}>周报</ToggleButton>
        <ToggleButton value="monthly" sx={{ color: '#5A6675', '&.Mui-selected': { color: '#1565A0', bgcolor: 'rgba(21,101,160,0.12)' } }}>月报</ToggleButton>
      </ToggleButtonGroup>

      <TextField
        size="small"
        type={periodType === 'weekly' ? 'date' : 'month'}
        label={periodType === 'weekly' ? '周开始日期' : '月份'}
        value={dateValue}
        onChange={(e) => onDateChange(e.target.value)}
        sx={{ width: 200 }}
        InputLabelProps={{ shrink: true }}
      />

      <FormControl size="small" sx={{ minWidth: 200 }}>
        <InputLabel>分部分项</InputLabel>
        <Select value={workpointId} onChange={(e) => onWorkpointChange(e.target.value)} label="分部分项">
          {workpoints.map((wp) => <MenuItem key={wp.id} value={wp.id}>{wp.name}</MenuItem>)}
        </Select>
      </FormControl>
    </Box>
  )
}

export default PeriodSelector
