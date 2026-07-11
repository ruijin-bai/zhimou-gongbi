/** ResultCard — 6类要素结果卡片（可编辑） */
import React, { useState } from 'react'
import { Card, CardContent, Typography, Box, Chip, IconButton, TextField, Button } from '@mui/material'
import EditIcon from '@mui/icons-material/Edit'
import CheckIcon from '@mui/icons-material/Check'
import CloseIcon from '@mui/icons-material/Close'
import type { RecognitionResult } from '../../types'
import { RECOGNITION_ELEMENTS, RECOGNITION_SOURCE_LABELS } from '../../utils/constants'

interface Props {
  result: RecognitionResult | null
  onSave?: (data: Partial<RecognitionResult>) => void
}

const ResultCard: React.FC<Props> = ({ result, onSave }) => {
  const [editing, setEditing] = useState(false)
  const [values, setValues] = useState<Record<string, string>>({})

  React.useEffect(() => {
    if (result) {
      const v: Record<string, string> = {}
      RECOGNITION_ELEMENTS.forEach((el) => {
        v[el.key] = (result as any)[el.key] || ''
      })
      setValues(v)
    }
  }, [result])

  if (!result) {
    return (
      <Card sx={{ p: 3, textAlign: 'center', bgcolor: '#FFFFFF' }}>
        <Typography variant="body2" sx={{ color: '#5A6675' }}>暂无识别结果</Typography>
      </Card>
    )
  }

  const handleSave = () => {
    onSave?.(values)
    setEditing(false)
  }

  return (
    <Card sx={{ bgcolor: '#FFFFFF' }}>
      <CardContent>
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
          <Typography variant="h6" sx={{ color: '#1F2933' }}>识别结果</Typography>
          <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
            <Chip
              label={RECOGNITION_SOURCE_LABELS[result.source]}
              size="small"
              sx={{ bgcolor: result.source === 'ai' ? 'rgba(46, 125, 91, 0.12)' : 'rgba(224, 123, 57, 0.12)', color: result.source === 'ai' ? '#2E7D5B' : '#E07B39' }}
            />
            {result.source === 'ai' && (
              <Chip label={`置信度 ${(result.confidence * 100).toFixed(0)}%`} size="small" sx={{ bgcolor: '#EEF2F6', color: '#3D83BD' }} />
            )}
            {editing ? (
              <>
                <IconButton size="small" color="success" onClick={handleSave}><CheckIcon /></IconButton>
                <IconButton size="small" color="error" onClick={() => setEditing(false)}><CloseIcon /></IconButton>
              </>
            ) : (
              <IconButton size="small" onClick={() => setEditing(true)} sx={{ color: '#5A6675' }}><EditIcon /></IconButton>
            )}
          </Box>
        </Box>

        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
          {RECOGNITION_ELEMENTS.map((el) => (
            <Box key={el.key} sx={{ display: 'flex', alignItems: 'flex-start', gap: 1 }}>
              <Typography variant="body2" sx={{ color: '#5A6675', minWidth: 80, flexShrink: 0, pt: 0.5 }}>
                {el.icon} {el.label}
              </Typography>
              {editing ? (
                <TextField
                  size="small"
                  fullWidth
                  multiline
                  value={values[el.key] || ''}
                  onChange={(e) => setValues({ ...values, [el.key]: e.target.value })}
                  sx={{ '& .MuiOutlinedInput-root': { bgcolor: '#FFFFFF' } }}
                />
              ) : (
                <Typography variant="body2" sx={{ color: '#1F2933', flex: 1 }}>
                  {(result as any)[el.key] || '-'}
                </Typography>
              )}
            </Box>
          ))}
        </Box>
      </CardContent>
    </Card>
  )
}

export default ResultCard
