/** ResultCard — 6类要素结果卡片（可编辑） */
import React, { useState } from 'react'
import { Card, CardContent, Typography, Box, Chip, IconButton, TextField, Button, Tooltip } from '@mui/material'
import EditIcon from '@mui/icons-material/Edit'
import CheckIcon from '@mui/icons-material/Check'
import CloseIcon from '@mui/icons-material/Close'
import type { RecognitionResult } from '../../types'
import { RECOGNITION_ELEMENTS, RECOGNITION_SOURCE_LABELS } from '../../utils/constants'
import { CONTROLLED_DICTIONARY } from '../../utils/controlledDictionary'
import { formatConfidence } from '../../utils/confidence'

interface Props {
  result: RecognitionResult | null
  onSave?: (data: Partial<RecognitionResult>) => void
  onConfirm?: () => void
  confirmed?: boolean
}

const ResultCard: React.FC<Props> = ({ result, onSave, onConfirm, confirmed = false }) => {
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
    onConfirm?.()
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
              <Tooltip title="大模型自报的置信度未经校准（calibration），只能用于粗排，不能当作「可信概率」。模型未给出时如实显示「未评估」，不编造数字。">
                <Chip
                  label={result.confidence == null ? '置信度未评估' : `置信度 ${formatConfidence(result.confidence)}（未校准）`}
                  size="small"
                  sx={{ bgcolor: '#EEF2F6', color: '#3D83BD', cursor: 'help' }}
                />
              </Tooltip>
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
        {!editing && <Box sx={{ mb: 1.5 }}>
          <Chip label={confirmed ? '已人工确认，可写入日报' : 'AI 建议待人工确认'} color={confirmed ? 'success' : 'warning'} size="small" sx={{ mr: 1 }} />
          {!confirmed && <Button size="small" onClick={onConfirm}>确认纳入日报</Button>}
        </Box>}

        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
          {RECOGNITION_ELEMENTS.map((el) => (
            <Box key={el.key} sx={{ display: 'flex', alignItems: 'flex-start', gap: 1 }}>
              <Typography variant="body2" sx={{ color: '#5A6675', minWidth: 80, flexShrink: 0, pt: 0.5 }}>
                {el.icon} {el.label}
              </Typography>
              {editing ? (
                <>
                  <TextField
                    size="small"
                    fullWidth
                    multiline
                    value={values[el.key] || ''}
                    inputProps={CONTROLLED_DICTIONARY[el.key] ? { list: `dictionary-${el.key}` } : undefined}
                    onChange={(e) => setValues({ ...values, [el.key]: e.target.value })}
                    sx={{ '& .MuiOutlinedInput-root': { bgcolor: '#FFFFFF' } }}
                  />
                  {CONTROLLED_DICTIONARY[el.key] && <datalist id={`dictionary-${el.key}`}>{CONTROLLED_DICTIONARY[el.key].map((v) => <option key={v} value={v} />)}</datalist>}
                </>
              ) : (
                <Typography variant="body2" sx={{ color: '#1F2933', flex: 1 }}>
                  {(result as any)[el.key] || '-'}
                </Typography>
              )}
            </Box>
          ))}
        </Box>

        {/* 判断依据：模型凭什么这么说 —— 没有理由的结论无法被现场复核，等于黑箱 */}
        <Box sx={{ mt: 2, p: 1.5, borderRadius: 1, bgcolor: '#F4F6F9' }}>
          <Typography variant="caption" sx={{ color: '#5A6675', display: 'block', mb: 0.5 }}>
            判断依据（模型的说明，仅供复核参考）
          </Typography>
          <Typography variant="body2" sx={{ color: result.rationale ? '#1F2933' : '#8A94A0', fontStyle: result.rationale ? 'normal' : 'italic' }}>
            {result.rationale || '模型未给出判断依据 —— 请对照原始影像逐项核实'}
          </Typography>
        </Box>
      </CardContent>
    </Card>
  )
}

export default ResultCard
