/** PeriodSelector — 周期选择器 */
import React from 'react'
import { Box, ToggleButtonGroup, ToggleButton, TextField, MenuItem, FormControl, InputLabel, Select } from '@mui/material'
import type { Workpoint } from '../../types'

/** workpointId 用该哨兵值表示「项目级汇总」（一份汇总，而非 N 份分项报表） */
export const PROJECT_LEVEL_VALUE = '__all__'

interface Props {
  periodType: 'weekly' | 'monthly'
  onPeriodTypeChange: (type: 'weekly' | 'monthly') => void
  dateValue: string
  onDateChange: (value: string) => void
  workpointId: string
  onWorkpointChange: (id: string) => void
  workpoints: Workpoint[]
  disabled?: boolean
  hidePeriodType?: boolean
}

const PeriodSelector: React.FC<Props> = ({
  periodType, onPeriodTypeChange, dateValue, onDateChange,
  workpointId, onWorkpointChange, workpoints, disabled = false, hidePeriodType = false,
}) => {
  return (
    <Box sx={{ display: 'flex', gap: 2, mb: 2, flexWrap: 'wrap', alignItems: 'center' }}>
      {!hidePeriodType && <ToggleButtonGroup
        disabled={disabled}
        value={periodType}
        exclusive
        onChange={(_, v) => v && onPeriodTypeChange(v)}
        size="small"
      >
        <ToggleButton value="weekly" sx={{ color: '#5A6675', '&.Mui-selected': { color: '#1565A0', bgcolor: 'rgba(21,101,160,0.12)' } }}>周报</ToggleButton>
        <ToggleButton value="monthly" sx={{ color: '#5A6675', '&.Mui-selected': { color: '#1565A0', bgcolor: 'rgba(21,101,160,0.12)' } }}>月报</ToggleButton>
      </ToggleButtonGroup>}

      <TextField
        disabled={disabled}
        size="small"
        type={periodType === 'weekly' ? 'date' : 'month'}
        label={periodType === 'weekly' ? '所属周（任选一周内日期）' : '月份'}
        value={periodType === 'monthly' ? dateValue.slice(0, 7) : dateValue}
        onChange={(e) => onDateChange(e.target.value)}
        sx={{ width: 200 }}
        InputLabelProps={{ shrink: true }}
      />

      <FormControl disabled={disabled} size="small" sx={{ minWidth: 200 }}>
        <InputLabel>统计范围</InputLabel>
        <Select value={workpointId} onChange={(e) => onWorkpointChange(e.target.value)} label="统计范围">
          <MenuItem value={PROJECT_LEVEL_VALUE}>全部（项目级汇总）</MenuItem>
          {workpoints.map((wp) => <MenuItem key={wp.id} value={wp.id}>{wp.name}</MenuItem>)}
        </Select>
      </FormControl>
    </Box>
  )
}

export default PeriodSelector
