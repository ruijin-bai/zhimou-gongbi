/** DailyLogForm — 8栏目表单 */
import React from 'react'
import { Box, TextField, Grid, Typography } from '@mui/material'
import { DAILY_LOG_SECTIONS } from '../../utils/constants'

interface Props {
  data: Record<string, any>
  onChange: (field: string, value: string) => void
  readOnly?: boolean
}

const DailyLogForm: React.FC<Props> = ({ data, onChange, readOnly = false }) => {
  return (
    <Grid container spacing={2}>
      {DAILY_LOG_SECTIONS.map((section) => (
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
  )
}

export default DailyLogForm
