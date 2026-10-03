import React, { useCallback, useEffect, useRef, useState } from 'react'
import { Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Stack, TextField, Typography } from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { effectAttachmentsApi, type CostAttachmentReviewInput, type CostCheckResult, type EffectCostAttachment } from '../../api/effectAttachments'
import type { EffectMeasurement, EffectStudy } from '../../api/effects'
import { getLiveToken } from '../../api/client'
import { useAuth } from '../../hooks/useAuth'
import { useProject } from '../../store/ProjectContext'

export type EffectWriteGate = <T>(operation: () => Promise<T>) => Promise<T>
const checkLabels: Record<CostCheckResult, string> = { consistent: '原声明与凭证一致', inconsistent: '原声明与凭证不一致', insufficient: '依据不足' }
const evidenceLabels: Record<EffectCostAttachment['cost_evidence_status'], string> = { attached_unreviewed: '已附原件 · 未核对', human_checked_consistent: '人工核对一致 · 非认证', inconsistent: '核对不一致', insufficient: '核对依据不足', unavailable: '原件不可用，旧核对不可沿用', superseded_revision: '旧测量版本附件' }
const amountText = (amount: string | null, currency: string | null) => amount === null ? '未知' : `${amount} ${currency || '币种未知'}`
const decimalText = (value: string) => { const [whole, fraction = ''] = value.split('.'); return `${whole.replace(/^0+(?=\d)/, '')}${fraction.replace(/0+$/, '') ? `.${fraction.replace(/0+$/, '')}` : ''}` }
const message = (e: unknown) => {
  const value = e as { code?: number; message?: string; data?: { detail?: unknown } }
  if (value.code === 409) return '版本或原件已变化，本次操作未覆盖。已请求刷新；核对表单仍保留，请关闭后重新打开当前凭证再核对。'
  if (value.code === 403) return '当前岗位或独立核对身份不满足要求。'
  return typeof value.data?.detail === 'string' ? value.data.detail : value.message || '费用凭证操作失败，请重试'
}
interface ReviewDraft {
  attachment: EffectCostAttachment; studyVersion: number; measurementSha: string
  result: CostCheckResult; amount: string; currency: string; pages: string; basis: string; note: string
}
export interface EffectCostAttachmentsProps {
  study: EffectStudy; record: EffectMeasurement; busy: boolean; reload: () => Promise<void>
  runWrite?: EffectWriteGate
}
const EffectCostAttachments: React.FC<EffectCostAttachmentsProps> = ({ study, record, busy, reload, runWrite }) => {
  const { user, token, canCreateRecords, canReview } = useAuth()
  const { currentProject } = useProject()
  const scope = `${currentProject?.id || ''}:${user?.id || ''}:${token || ''}:${study.id}:${record.id}`
  const scopeRef = useRef(scope); scopeRef.current = scope
  const mounted = useRef(true)
  const requests = useRef(0)
  const locked = useRef(false)
  const [open, setOpen] = useState(false)
  const [loading, setLoading] = useState(false)
  const [loaded, setLoaded] = useState(false)
  const [working, setWorking] = useState(false)
  const [attachments, setAttachments] = useState<EffectCostAttachment[]>([])
  const [file, setFile] = useState<File | null>(null)
  const [draft, setDraft] = useState<ReviewDraft | null>(null)
  const [error, setError] = useState('')
  const [reviewError, setReviewError] = useState('')
  const [notice, setNotice] = useState('')
  const projectId = study.project_id
  const isCurrent = useCallback(() => mounted.current && scopeRef.current === scope && !!token && getLiveToken() === token && localStorage.getItem('token') === token && currentProject?.id === projectId, [scope, token, currentProject?.id, projectId])
  const unavailableScope = currentProject?.id !== projectId || record.project_id !== projectId || record.study_id !== study.id
  const disabled = busy || working || loading || unavailableScope
  const writable = study.status === 'frozen' && record.current_revision
  const uploader = canCreateRecords && writable && (canReview || record.operator_id === user?.id)
  const load = useCallback(async () => {
    if (!isCurrent()) return
    const request = ++requests.current
    setLoading(true); setError('')
    try {
      const response = await effectAttachmentsApi.list(projectId, study.id, record.id)
      if (!isCurrent() || request !== requests.current) return
      if (response.data.some(item => item.project_id !== projectId || item.study_id !== study.id || item.measurement_id !== record.id || item.measurement_sha256 !== record.measurement_sha256 || item.measurement_revision !== record.revision)) throw new Error('附件与当前项目或精确测量不一致，已拒绝显示。')
      setAttachments(response.data); setLoaded(true)
    } catch (e) { if (isCurrent() && request === requests.current) { setAttachments([]); setLoaded(false); setError(message(e)) } }
    finally { if (isCurrent() && request === requests.current) setLoading(false) }
  }, [isCurrent, projectId, study.id, record.id, record.measurement_sha256, record.revision])
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; requests.current += 1 } }, [])
  useEffect(() => { setAttachments([]); setLoaded(false); setFile(null); setDraft(null); setError(''); setReviewError(''); setNotice(''); setWorking(false); return () => { requests.current += 1 } }, [scope])
  useEffect(() => { if (open) void load() }, [open, load, study.version])
  const chooseFile = (candidate?: File) => {
    setFile(null); setError(''); setNotice('')
    if (!candidate) return
    if (!candidate.size || candidate.size > 10 * 1024 * 1024) { setError('请选非空PNG/JPEG/PDF原件，单份最多10MiB。'); return }
    if (!/\.(png|jpe?g|pdf)$/i.test(candidate.name) || (candidate.type && !['image/png', 'image/jpeg', 'application/pdf'].includes(candidate.type))) { setError('只接受PNG/JPEG/PDF；服务端还会检查实际原件类型。'); return }
    setFile(candidate)
  }
  const write = async <T,>(operation: () => Promise<T>): Promise<T> => {
    if (!isCurrent() || locked.current || disabled) throw new Error('当前操作尚未完成，请稍候。')
    locked.current = true; setWorking(true); setError(''); setNotice('')
    try {
      const result = await (runWrite ? runWrite(operation) : operation())
      if (!runWrite && isCurrent()) await reload()
      return result
    } catch (e) {
      if (isCurrent()) {
        if (!runWrite && (e as { code?: number }).code === 409) await reload()
        if (isCurrent()) setError(message(e))
      }
      throw e
    } finally { locked.current = false; if (isCurrent()) setWorking(false) }
  }
  const upload = async () => {
    if (!file || !uploader) return
    try {
      await write(() => effectAttachmentsApi.upload(projectId, study.id, record.id, file, study.version, record.measurement_sha256))
      if (!isCurrent()) return
      setFile(null); setNotice('原件已受控归档，仍需上传人与原操作人之外的经理人工核对。'); await load()
    } catch { /* write retained the selected file and visible error */ }
  }
  const download = async (attachment: EffectCostAttachment) => {
    if (disabled || locked.current || !isCurrent()) return
    locked.current = true; setWorking(true); setError('')
    try { await effectAttachmentsApi.download(projectId, attachment, isCurrent) }
    catch (e) { if (isCurrent()) setError(message(e)) }
    finally { locked.current = false; if (isCurrent()) setWorking(false) }
  }
  const beginReview = (attachment: EffectCostAttachment) => {
    setReviewError('')
    setDraft({ attachment, studyVersion: study.version, measurementSha: record.measurement_sha256, result: 'insufficient', amount: '', currency: '', pages: '', basis: '', note: '' })
  }
  const saveReview = async () => {
    if (!draft || disabled) return
    if (!canReview || !writable || record.operator_id === user?.id || draft.attachment.uploaded_by === user?.id) { setReviewError('当前身份不能独立核对这条记录，或研究/测量已不允许写入。'); return }
    if (!draft.basis.trim()) { setReviewError('请填写实际人工核对依据。'); return }
    if (draft.amount && (!/^\d+(\.\d{1,6})?$/.test(draft.amount) || !Number.isFinite(Number(draft.amount)))) { setReviewError('原件金额须为非负实测值，最多6位小数；未知留空。'); return }
    if (draft.currency && !/^[A-Z]{3}$/.test(draft.currency)) { setReviewError('原件币种须为三位大写代码；未知留空。'); return }
    const pageText = draft.pages.trim()
    if (pageText && !/^\d+(?:[,，\s]+\d+)*$/.test(pageText)) { setReviewError('页码请填正整数，以逗号分开，例如1,2。'); return }
    const pages = pageText ? pageText.split(/[,，\s]+/).map(Number) : []
    if (pages.length > 100 || new Set(pages).size !== pages.length || pages.some(page => !Number.isSafeInteger(page) || page < 1 || page > draft.attachment.page_count)) { setReviewError(`页码须不重复且在1至${draft.attachment.page_count}范围内，最多100页。`); return }
    if (draft.result === 'consistent' && (!draft.amount || !draft.currency || !pages.length || record.actual_cost === null || record.currency === null || decimalText(draft.amount) !== decimalText(record.actual_cost) || draft.currency !== record.currency)) { setReviewError('一致结论需原声明金额与币种明确，并与您从原件核对的金额、币种一致，且填写实际核对页码。'); return }
    const payload: CostAttachmentReviewInput = { expected_version: draft.studyVersion, expected_measurement_sha256: draft.measurementSha, expected_byte_sha256: draft.attachment.byte_sha256,
      result: draft.result, observed_amount: draft.amount || null, observed_currency: draft.currency || null, page_numbers: pages, verification_basis: draft.basis.trim(), note: draft.note.trim() || null }
    setReviewError('')
    try {
      await write(() => effectAttachmentsApi.review(projectId, draft.attachment.id, payload))
      if (!isCurrent()) return
      setDraft(null); setNotice('人工费用核对已记录，只适用于该精确测量和原件，不代表计量或财务认证。'); await load()
    } catch (e) { if (isCurrent()) setReviewError(message(e)) }
  }
  if (unavailableScope) return null
  return <Accordion expanded={open} onChange={(_, expanded) => { if (!working) setOpen(expanded) }} disableGutters elevation={0} sx={{ borderTop: '1px solid #E2E8F0', '&:before': { display: 'none' } }}>
    <AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="body2">费用凭证与人工核对{open && loaded && !loading ? ` · ${attachments.length} 份原件` : ''}</Typography></AccordionSummary>
    <AccordionDetails sx={{ px: 0 }}><Stack spacing={1.5}>
      <Typography variant="body2">原费用声明：{amountText(record.actual_cost, record.currency)}；账单引用：{record.bill_reference || '未知'}</Typography>
      <Typography variant="caption" color="text.secondary">PNG/JPEG/PDF单份最多10MiB；原件鉴权下载。人工核对只确认声明与原件是否一致，不代表业主计量或财务认证。</Typography>
      {error && <Alert severity="error">{error}</Alert>}{notice && <Alert severity="success">{notice}</Alert>}
      <Stack direction="row" spacing={1} useFlexGap flexWrap="wrap"><Button size="small" variant="outlined" disabled={disabled} onClick={() => { void load() }}>刷新凭证</Button>{uploader && <><Button component="label" size="small" variant="outlined" disabled={disabled}>选择费用原件<input hidden type="file" accept=".png,.jpg,.jpeg,.pdf,image/png,image/jpeg,application/pdf" onChange={e => { chooseFile(e.target.files?.[0]); e.target.value = '' }} /></Button><Button size="small" variant="contained" disabled={disabled || !file} onClick={() => { void upload() }}>上传费用原件</Button></>}</Stack>
      {file && <Typography variant="caption" sx={{ overflowWrap: 'anywhere' }}>待上传：{file.name} · {(file.size / 1024).toFixed(1)}KiB</Typography>}
      {loading && <CircularProgress size={18} />}
      {loaded && !loading && !attachments.length && !error && <Typography variant="body2" color="text.secondary">该测量版本暂无费用凭证，费用仍为未核验声明。</Typography>}
      {attachments.map(attachment => {
        const own = attachment.uploaded_by === user?.id || record.operator_id === user?.id
        const reviewable = canReview && writable && attachment.current_revision !== false && attachment.original_available === true
        return <Box key={attachment.id} sx={{ border: '1px solid #E2E8F0', p: 1.5, minWidth: 0 }}><Stack spacing={1}>
          <Typography variant="body2" sx={{ fontWeight: 600, overflowWrap: 'anywhere' }}>{attachment.original_filename}</Typography>
          <Stack direction="row" spacing={1} useFlexGap flexWrap="wrap"><Chip size="small" label={evidenceLabels[attachment.cost_evidence_status]} /><Typography variant="caption">{attachment.page_count} 页 · {(attachment.size_bytes / 1024).toFixed(1)}KiB · 测量版本 {attachment.measurement_revision}</Typography></Stack>
          <Typography variant="caption" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>原件SHA256：{attachment.byte_sha256}</Typography>
          <Stack direction="row" spacing={1} useFlexGap flexWrap="wrap"><Button size="small" variant="outlined" disabled={disabled || attachment.original_available !== true} onClick={() => { void download(attachment) }}>鉴权下载原件</Button>{canReview && writable && <Button size="small" variant="outlined" disabled={disabled || !reviewable || own} onClick={() => beginReview(attachment)}>人工核对费用</Button>}</Stack>
          {canReview && writable && own && <Typography variant="caption" color="text.secondary">上传人或原操作人不能自核，请另一位有权限的经理核对原件。</Typography>}
          {attachment.original_available === false && <Typography variant="caption" color="warning.main">原件缺失或已变化，不能下载或沿用旧核对结论。</Typography>}
          {attachment.all_reviews.map(review => <Box key={review.id}><Typography variant="body2">{checkLabels[review.result]}{review.current_match ? ' · 当前匹配' : ' · 历史核对'} · {review.created_at}</Typography><Typography variant="caption" display="block">原件观察金额：{amountText(review.observed_amount, review.observed_currency)}；核对页码：{review.page_numbers.join('、') || '未知'}</Typography><Typography variant="caption" display="block" sx={{ overflowWrap: 'anywhere' }}>依据：{review.verification_basis}</Typography>{review.note && <Typography variant="caption" display="block" sx={{ overflowWrap: 'anywhere' }}>{review.note}</Typography>}</Box>)}
        </Stack></Box>
      })}
      {draft && <Dialog open fullWidth maxWidth="sm" onClose={working || busy ? undefined : () => setDraft(null)} PaperProps={{ sx: { m: { xs: 1, sm: 3 }, width: { xs: 'calc(100% - 16px)', sm: '100%' } } }}><DialogTitle>独立人工费用核对</DialogTitle><DialogContent dividers><Stack spacing={2}>
        {reviewError && <Alert severity="error">{reviewError}</Alert>}
        <Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>{draft.attachment.original_filename} · {draft.attachment.page_count} 页；原声明：{amountText(record.actual_cost, record.currency)}</Typography>
        <Typography variant="caption" color="text.secondary">先下载原件，逐页核对实际金额、币种和引用。观察值须来自原件，空白为未知，0可保留。核对不代表计量认证。</Typography>
        {study.version !== draft.studyVersion && <Alert severity="warning">研究版本已变化。当前表单保留原内容，请关闭后重新打开当前凭证再核对。</Alert>}
        <TextField id="effect-cost-check-result" label="人工核对结论" size="small" select disabled={disabled} value={draft.result} onChange={e => setDraft(old => old ? { ...old, result: e.target.value as CostCheckResult } : old)}>{Object.entries(checkLabels).map(([value, label]) => <MenuItem key={value} value={value}>{label}</MenuItem>)}</TextField>
        <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 120px' }, gap: 2 }}><TextField label="原件观察金额（未知留空）" size="small" value={draft.amount} disabled={disabled} inputProps={{ inputMode: 'decimal' }} onChange={e => setDraft(old => old ? { ...old, amount: e.target.value } : old)} /><TextField label="原件币种" size="small" value={draft.currency} disabled={disabled} inputProps={{ maxLength: 3 }} onChange={e => setDraft(old => old ? { ...old, currency: e.target.value.toUpperCase() } : old)} /></Box>
        <TextField label="实际核对页码" size="small" value={draft.pages} disabled={disabled} onChange={e => setDraft(old => old ? { ...old, pages: e.target.value } : old)} helperText={`以逗号分开，例如1,2；原件共${draft.attachment.page_count}页。`} />
        <TextField label="人工核对依据" size="small" multiline minRows={2} value={draft.basis} disabled={disabled} inputProps={{ maxLength: 2000 }} onChange={e => setDraft(old => old ? { ...old, basis: e.target.value } : old)} required />
        <TextField label="核对说明（可空）" size="small" multiline minRows={2} value={draft.note} disabled={disabled} inputProps={{ maxLength: 3000 }} onChange={e => setDraft(old => old ? { ...old, note: e.target.value } : old)} />
        <Typography variant="caption" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>精确测量摘要：{draft.measurementSha}<br />原件字节摘要：{draft.attachment.byte_sha256}</Typography>
      </Stack></DialogContent><DialogActions><Button disabled={working || busy} onClick={() => setDraft(null)}>取消</Button><Button variant="contained" disabled={disabled} onClick={() => { void saveReview() }}>{working ? '保存中…' : '保存人工核对'}</Button></DialogActions></Dialog>}
    </Stack></AccordionDetails>
  </Accordion>
}
export default EffectCostAttachments
