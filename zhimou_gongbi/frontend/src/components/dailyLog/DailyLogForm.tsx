/** DailyLogForm — 由模板字段定义驱动的施工信息采集表单。 */
import React from 'react'
import { Box, TextField, Grid, Typography, Paper, InputAdornment, Checkbox, FormControlLabel, MenuItem } from '@mui/material'
import { DAILY_LOG_SECTIONS } from '../../utils/constants'
import type { TemplateSection } from '../../types'

const CORE_FIELDS = new Set([
  'weather', 'crew', 'construction_part', 'process', 'personnel', 'machinery', 'materials',
  'completion', 'issues', 'next_day_plan', 'personnel_count', 'machinery_count', 'quantity_done',
  'quantity_unit', 'completion_percent', 'daily_output_value',
])

interface Props {
  data: Record<string, any>
  onChange: (field: string, value: any, dynamic?: boolean) => void
  readOnly?: boolean
  /** 日报模板字段；未传时使用兼容旧数据的内置默认字段。 */
  sections?: TemplateSection[]
}

const DailyLogForm: React.FC<Props> = ({ data, onChange, readOnly = false, sections }) => {
  const defaultSections: TemplateSection[] = DAILY_LOG_SECTIONS.map((s) => ({ ...s, enabled: true }))
  const activeSections: TemplateSection[] = (sections?.length ? sections : defaultSections)
    .filter((s) => s.enabled !== false)
  const readValue = (field: TemplateSection) => CORE_FIELDS.has(field.key)
    ? (data[field.key] ?? '')
    : (data.field_values?.[field.key] ?? (field.field_type === 'multiselect' ? [] : ''))
  const writeValue = (field: TemplateSection, value: any) => onChange(field.key, value, !CORE_FIELDS.has(field.key))

  const renderField = (field: TemplateSection) => {
    const type = field.field_type || 'textarea'
    const value = readValue(field)
    if (type === 'boolean') {
      return <FormControlLabel
        control={<Checkbox checked={Boolean(value)} onChange={(e) => writeValue(field, e.target.checked)} disabled={readOnly} />}
        label={field.label}
      />
    }
    if (type === 'select' || type === 'multiselect') {
      return <TextField
        select fullWidth size="small" label={field.label} required={field.required} disabled={readOnly}
        value={value} SelectProps={{ multiple: type === 'multiselect' }}
        onChange={(e) => writeValue(field, e.target.value)}
      >
        {(field.options || []).map((option) => <MenuItem key={option} value={option}>{option}</MenuItem>)}
      </TextField>
    }
    return <TextField
      fullWidth size="small" label={field.label} required={field.required} disabled={readOnly}
      type={type === 'number' ? 'number' : type === 'date' ? 'date' : 'text'}
      multiline={type === 'textarea'} rows={type === 'textarea' ? 3 : undefined}
      value={value} onChange={(e) => writeValue(field, e.target.value)}
      InputLabelProps={type === 'date' ? { shrink: true } : undefined}
      InputProps={field.unit ? { endAdornment: <InputAdornment position="end">{field.unit}</InputAdornment> } : undefined}
    />
  }

  return (
    <Box>
      <Paper variant="outlined" sx={{ p: 1.5, mb: 2, bgcolor: '#F4F6F9', borderColor: '#1565A0' }}>
        <Typography variant="body2" sx={{ color: '#1565A0', mb: 1, fontWeight: 600 }}>
          核心统计数据（用于产值、周报和月报自动汇总）
        </Typography>
        <Grid container spacing={1.5}>
          {[
            ['personnel_count', '现场人数', '人'], ['machinery_count', '机械台数', '台'],
            ['quantity_done', '完成工程量', ''], ['quantity_unit', '工程量单位', ''],
            ['completion_percent', '完成度', '%'], ['crew', '分包队伍', ''], ['daily_output_value', '当日产值', '元'],
          ].map(([key, label, unit]) => (
            <Grid item xs={6} sm={4} md={key === 'daily_output_value' ? 2.5 : 2} key={key}>
              <TextField
                fullWidth size="small" label={label} disabled={readOnly}
                required={['personnel_count', 'machinery_count'].includes(key)}
                type={['personnel_count', 'machinery_count', 'quantity_done', 'completion_percent', 'daily_output_value'].includes(key) ? 'number' : 'text'}
                value={data[key] ?? ''} onChange={(e) => onChange(key, e.target.value)}
                inputProps={key === 'completion_percent' ? { min: 0, max: 100 } : undefined}
                InputProps={unit ? { endAdornment: <InputAdornment position="end">{unit}</InputAdornment> } : undefined}
              />
            </Grid>
          ))}
        </Grid>
      </Paper>

      <Typography variant="body2" sx={{ color: '#1565A0', mb: 1, fontWeight: 600 }}>
        施工信息字段
        <Typography component="span" variant="caption" sx={{ ml: 1, color: '#5A6675' }}>带 * 的字段提交前必须填写；影像请在右侧绑定。</Typography>
      </Typography>
      <Grid container spacing={2}>
        {activeSections.map((field) => (
          <Grid item xs={12} sm={field.field_type === 'textarea' ? 12 : 6} key={field.key}>
            {renderField(field)}
          </Grid>
        ))}
      </Grid>
    </Box>
  )
}

export default DailyLogForm
