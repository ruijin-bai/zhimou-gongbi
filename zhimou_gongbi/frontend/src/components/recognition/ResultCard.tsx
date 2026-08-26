/** ResultCard — 6类要素结果卡片（可编辑 + 服务器端人工复核状态） */
import React, { useState } from 'react'
import { Card, CardContent, Typography, Box, Chip, IconButton, TextField, Button } from '@mui/material'
import EditIcon from '@mui/icons-material/Edit'
import CheckIcon from '@mui/icons-material/Check'
import CloseIcon from '@mui/icons-material/Close'
import type { RecognitionResult } from '../../types'
import { RECOGNITION_ELEMENTS, RECOGNITION_SOURCE_LABELS } from '../../utils/constants'
import { CONTROLLED_DICTIONARY } from '../../utils/controlledDictionary'

type ReviewStatus = 'pending_review' | 'confirmed' | 'rejected'
type TrustedRecognitionResult = RecognitionResult & {
  review_status?: ReviewStatus
  reviewed_by?: string | null
  reviewed_at?: string | null
  review_note?: string | null
  needs_review?: boolean
}

interface Props {
  result: RecognitionResult | null
  onSave?: (data: Partial<RecognitionResult>) => void
  onConfirm?: () => void
  onReject?: () => void
  reviewing?: boolean
}

const ResultCard: React.FC<Props> = ({ result, onSave, onConfirm, onReject, reviewing = false }) => {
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

  const trusted = result as TrustedRecognitionResult
  const reviewStatus: ReviewStatus = trusted.review_status || 'pending_review'
  const reviewLabel = reviewStatus === 'confirmed'
    ? '已人工确认，可进入正式日报'
    : reviewStatus === 'rejected'
      ? '已人工驳回，禁止进入正式日报'
      : 'AI 建议待人工确认'
  const reviewColor: 'success' | 'error' | 'warning' = reviewStatus === 'confirmed'
    ? 'success'
    : reviewStatus === 'rejected'
      ? 'error'
      : 'warning'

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

        {!editing && (
          <Box sx={{ mb: 1.5 }}>
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
              <Chip label={reviewLabel} color={reviewColor} size="small" />
              {trusted.needs_review && <Chip label="模型标记：需重点复核" color="warning" variant="outlined" size="small" />}
              {reviewStatus !== 'confirmed' && <Button size="small" onClick={onConfirm} disabled={reviewing}>人工确认</Button>}
              {reviewStatus !== 'rejected' && <Button size="small" color="error" onClick={onReject} disabled={reviewing}>驳回</Button>}
            </Box>
            {(trusted.reviewed_at || trusted.review_note) && (
              <Typography variant="caption" sx={{ display: 'block', mt: 0.75, color: '#5A6675' }}>
                {trusted.reviewed_at ? `最近复核：${new Date(trusted.reviewed_at).toLocaleString('zh-CN')}` : ''}
                {trusted.review_note ? `${trusted.reviewed_at ? ' · ' : ''}${trusted.review_note}` : ''}
              </Typography>
            )}
          </Box>
        )}

        {editing && (
          <Typography variant="caption" sx={{ display: 'block', mb: 1.5, color: '#E07B39' }}>
            修改识别内容后，服务器会自动撤销原人工确认，必须重新确认才能进入正式日报。
          </Typography>
        )}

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
      </CardContent>
    </Card>
  )
}

export default ResultCard
