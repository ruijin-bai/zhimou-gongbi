import React, { useState } from 'react'
import { Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Stack, TextField, Typography } from '@mui/material'
import type { EffectMeasurement, EffectReviewInput, EffectStudy, QualityResult } from '../../api/effects'

export const qualityLabels: Record<QualityResult, string> = { accepted: '质量条件全部通过', needs_revision: '需要修订', rejected: '未通过', insufficient: '依据不足' }
interface Props { study: EffectStudy; record: EffectMeasurement; busy: boolean; onClose: () => void; onSave: (value: EffectReviewInput) => Promise<void> }
const MeasurementReviewDialog: React.FC<Props> = ({ study, record, busy, onClose, onSave }) => {
  const [result, setResult] = useState<QualityResult>('insufficient')
  const [criteria, setCriteria] = useState<Record<string, boolean | null>>(() => Object.fromEntries(study.quality_criteria.map(item => [item, null])))
  const [reference, setReference] = useState('')
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const save = async () => {
    if (result === 'accepted' && study.quality_criteria.some(item => criteria[item] !== true)) { setError('只有逐条确认全部冻结质量条件通过，才能记录“全部通过”。'); return }
    setError('')
    try { await onSave({ expected_version: study.version, expected_measurement_sha256: record.measurement_sha256, quality_result: result, criteria_results: criteria, evidence_reference: reference.trim() || null, note: note.trim() || null }) }
    catch (e) { setError(e instanceof Error ? e.message : '复核保存失败') }
  }
  return <Dialog open fullWidth maxWidth="sm" onClose={busy ? undefined : onClose} PaperProps={{ sx: { m: { xs: 1, sm: 3 }, width: { xs: 'calc(100% - 16px)', sm: '100%' } } }}>
    <DialogTitle>独立质量复核 · 版本 {record.revision}</DialogTitle>
    <DialogContent dividers><Stack spacing={2}>
      {error && <Alert severity="error">{error}</Alert>}
      <Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>{record.pair_id} · {record.method === 'manual' ? '人工方法' : '使用智眸工笔'}；本次复核只绑定这条精确版本，后续修订不继承通过结论。</Typography>
      {study.quality_criteria.map((item, index) => <Box key={item} sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 130px' }, gap: 1, alignItems: 'center' }}>
        <Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>{index + 1}. {item}</Typography>
        <TextField id={`effect-review-criterion-${index}`} label={`条件${index + 1}结论`} select size="small" disabled={busy} value={criteria[item] === true ? 'yes' : criteria[item] === false ? 'no' : 'unknown'} onChange={e => setCriteria(old => ({ ...old, [item]: e.target.value === 'yes' ? true : e.target.value === 'no' ? false : null }))}><MenuItem value="unknown">尚未核对</MenuItem><MenuItem value="yes">通过</MenuItem><MenuItem value="no">未通过</MenuItem></TextField>
      </Box>)}
      <TextField id="effect-review-result" label="总体质量结论" select size="small" disabled={busy} value={result} onChange={e => setResult(e.target.value as QualityResult)}>{Object.entries(qualityLabels).map(([value, label]) => <MenuItem key={value} value={value}>{label}</MenuItem>)}</TextField>
      <TextField label="复核依据引用（可空）" size="small" value={reference} disabled={busy} inputProps={{ maxLength: 500 }} onChange={e => setReference(e.target.value)} helperText="填写实际输出、检查记录或受控资料引用；声明引用不等于工程验收认证。" />
      <TextField label="复核说明" size="small" multiline minRows={2} value={note} disabled={busy} inputProps={{ maxLength: 3000 }} onChange={e => setNote(e.target.value)} />
      <Typography variant="caption" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>被复核记录摘要：{record.measurement_sha256}</Typography>
    </Stack></DialogContent>
    <DialogActions><Button disabled={busy} onClick={onClose}>取消</Button><Button variant="contained" disabled={busy} onClick={save}>{busy ? '保存中…' : '保存独立复核'}</Button></DialogActions>
  </Dialog>
}
export default MeasurementReviewDialog
