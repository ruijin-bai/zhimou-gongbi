/** DailyLogForm — 可配置栏目文本表单 + 结构化数据区（栏目来自日报模板，默认内置） */
import React from 'react'
import { Box, TextField, Grid, Typography, Paper, InputAdornment } from '@mui/material'
import { DAILY_LOG_SECTIONS } from '../../utils/constants'
import type { TemplateSection } from '../../types'

interface Props {
  data: Record<string, any>
  onChange: (field: string, value: string) => void
  readOnly?: boolean
  /** 日报模板栏目（未传则用内置默认） */
  sections?: TemplateSection[]
}

const DailyLogForm: React.FC<Props> = ({ data, onChange, readOnly = false, sections }) => {
  const activeSections = (
    sections && sections.length
      ? sections
      : DAILY_LOG_SECTIONS.map((s) => ({ ...s, enabled: true }))
  ).filter((s) => s.enabled !== false)
  return (
    <Box>
      {/* 结构化数据区：技术员填写关键数字，驱动产值汇集与周月报自动汇总 */}
      <Paper variant="outlined" sx={{ p: 1.5, mb: 2, bgcolor: '#F4F6F9', borderColor: '#1565A0' }}>
        <Typography variant="body2" sx={{ color: '#1565A0', mb: 1, fontWeight: 600 }}>
          关键数据（结构化 · 用于产值与报表自动汇总）
        </Typography>
        <Grid container spacing={1.5}>
          <Grid item xs={6} sm={4} md={2}>
            <TextField
              fullWidth size="small" type="number" label="现场人数" value={data.personnel_count ?? ''}
              onChange={(e) => onChange('personnel_count', e.target.value)} disabled={readOnly}
              InputProps={{ endAdornment: <InputAdornment position="end">人</InputAdornment> }}
            />
          </Grid>
          <Grid item xs={6} sm={4} md={2}>
            <TextField
              fullWidth size="small" type="number" label="机械台数" value={data.machinery_count ?? ''}
              onChange={(e) => onChange('machinery_count', e.target.value)} disabled={readOnly}
              InputProps={{ endAdornment: <InputAdornment position="end">台</InputAdornment> }}
            />
          </Grid>
          <Grid item xs={6} sm={4} md={2}>
            <TextField
              fullWidth size="small" type="number" label="完成工程量" value={data.quantity_done ?? ''}
              onChange={(e) => onChange('quantity_done', e.target.value)} disabled={readOnly}
            />
          </Grid>
          <Grid item xs={6} sm={4} md={1.5}>
            <TextField
              fullWidth size="small" label="单位" value={data.quantity_unit ?? ''} placeholder="m³/t"
              onChange={(e) => onChange('quantity_unit', e.target.value)} disabled={readOnly}
            />
          </Grid>
          <Grid item xs={6} sm={4} md={2}>
            <TextField
              fullWidth size="small" type="number" label="完成度" value={data.completion_percent ?? ''}
              onChange={(e) => onChange('completion_percent', e.target.value)} disabled={readOnly}
              inputProps={{ min: 0, max: 100 }}
              InputProps={{ endAdornment: <InputAdornment position="end">%</InputAdornment> }}
            />
          </Grid>
          <Grid item xs={6} sm={4} md={2}>
            <TextField
              fullWidth size="small" label="分包队伍" value={data.crew ?? ''} placeholder="土方队/结构队"
              onChange={(e) => onChange('crew', e.target.value)} disabled={readOnly}
            />
          </Grid>
          <Grid item xs={6} sm={4} md={2.5}>
            <TextField
              fullWidth size="small" type="number" label="当日产值" value={data.daily_output_value ?? ''}
              onChange={(e) => onChange('daily_output_value', e.target.value)} disabled={readOnly}
              InputProps={{ endAdornment: <InputAdornment position="end">元</InputAdornment> }}
            />
          </Grid>
        </Grid>
      </Paper>

      {/* 文本栏目区：描述性内容（栏目由日报模板配置，AI 草稿填充 + 人工编辑补充） */}
      <Grid container spacing={2}>
        {activeSections.map((section) => (
          <Grid item xs={12} sm={6} key={section.key}>
            <Typography variant="body2" sx={{ color: '#5A6675', mb: 0.5, fontWeight: 600 }}>
              {section.label}
            </Typography>
            <TextField
              fullWidth
              size="small"
              multiline={section.key !== 'weather'}
              rows={section.key === 'weather' ? 1 : 3}
              value={data[section.key] || ''}
              onChange={(e) => onChange(section.key, e.target.value)}
              disabled={readOnly}
              sx={{
                '& .MuiOutlinedInput-root': {
                  bgcolor: '#FFFFFF',
                },
              }}
            />
          </Grid>
        ))}
      </Grid>
    </Box>
  )
}

export default DailyLogForm
