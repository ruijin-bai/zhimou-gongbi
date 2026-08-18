/** DailyLogEditor — 日报编辑器（左右分栏） */
import React, { useState, useEffect, useRef } from 'react'
import { Box, Grid, Paper, Typography, Button, Chip, Dialog, DialogTitle, DialogContent, DialogActions, TextField, Alert, Checkbox, FormControlLabel, Stack, CircularProgress } from '@mui/material'
import SaveIcon from '@mui/icons-material/Save'
import SendIcon from '@mui/icons-material/Send'
import CheckCircleIcon from '@mui/icons-material/CheckCircle'
import UndoIcon from '@mui/icons-material/Undo'
import HistoryIcon from '@mui/icons-material/History'
import type { DailyLogDetail, TemplateSection, SiteImage } from '../../types'
import { dailyLogsApi } from '../../api/dailyLogs'
import { imagesApi } from '../../api/images'
import { templatesApi } from '../../api/templates'
import { DAILY_LOG_STATUS_LABELS, DAILY_LOG_STATUS_COLORS } from '../../utils/constants'
import DailyLogForm from './DailyLogForm'
import BoundImages from './BoundImages'
import { useAuth } from '../../hooks/useAuth'
import { useProject } from '../../store/ProjectContext'
import { useToastError } from '../../hooks/useToastError'
import { useUIContext } from '../../store/UIContext'
import { offlineDrafts } from '../../utils/offlineDrafts'

interface Props {
  log: DailyLogDetail
  onSaved?: () => void
  onStatusChange?: () => void
}

const DailyLogEditor: React.FC<Props> = ({ log, onSaved, onStatusChange }) => {
  const { canReview } = useAuth()
  const { currentProject } = useProject()
  const toastError = useToastError()
  const { showSnackbar, setUnsavedChanges } = useUIContext()
  const [data, setData] = useState<Record<string, any>>({})
  const [sections, setSections] = useState<TemplateSection[] | null>(null)
  const [saving, setSaving] = useState(false)
  const [returnDialogOpen, setReturnDialogOpen] = useState(false)
  const [returnReason, setReturnReason] = useState('')
  const [versionsOpen, setVersionsOpen] = useState(false)
  const [versions, setVersions] = useState<any[]>([])
  const [dirty, setDirty] = useState(false)
  const [evidenceOpen, setEvidenceOpen] = useState(false)
  const [evidenceLoading, setEvidenceLoading] = useState(false)
  const [evidenceCandidates, setEvidenceCandidates] = useState<SiteImage[]>([])
  const [selectedEvidence, setSelectedEvidence] = useState<Set<string>>(new Set())
  const [offlineDraft, setOfflineDraft] = useState<{ saved_at: string; data: Record<string, unknown> } | null>(null)
  const saveRef = useRef<() => Promise<boolean>>(async () => false)

  const openVersions = async () => {
    try {
      const res = await dailyLogsApi.getVersions(log.id)
      setVersions(res.data || [])
      setVersionsOpen(true)
    } catch { /* 忽略 */ }
  }

  // 优先使用创建日报时冻结的模板快照，保证模板改版后历史日报仍可正确解释。
  useEffect(() => {
    const snapshotFields = log.template_snapshot?.fields
    if (snapshotFields?.length) {
      setSections(snapshotFields)
      return
    }
    templatesApi.getActive(currentProject?.id).then((res) => {
      if (res.data?.sections?.length) setSections(res.data.sections)
    }).catch(() => setSections(null))
  }, [currentProject?.id])

  useEffect(() => {
    setData({
      weather: log.weather,
      crew: log.crew ?? '',
      construction_part: log.construction_part,
      process: log.process,
      personnel: log.personnel,
      machinery: log.machinery,
      materials: log.materials,
      completion: log.completion,
      issues: log.issues,
      next_day_plan: log.next_day_plan,
      // 结构化字段
      personnel_count: log.personnel_count ?? '',
      machinery_count: log.machinery_count ?? '',
      quantity_done: log.quantity_done ?? '',
      quantity_unit: log.quantity_unit ?? '',
      completion_percent: log.completion_percent ?? '',
      daily_output_value: log.daily_output_value ?? '',
      field_values: log.field_values || {},
    })
    setDirty(false)
  }, [log])
  useEffect(() => { setOfflineDraft(offlineDrafts.get(log.id)) }, [log.id])

  // 浏览器关闭/刷新时同样提示；侧栏与退出操作由 UIContext 的统一弹窗处理。
  useEffect(() => {
    if (!dirty) return
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault()
      event.returnValue = ''
    }
    window.addEventListener('beforeunload', onBeforeUnload)
    return () => window.removeEventListener('beforeunload', onBeforeUnload)
  }, [dirty])

  useEffect(() => {
    setUnsavedChanges(dirty, () => saveRef.current())
    return () => setUnsavedChanges(false)
  }, [dirty, setUnsavedChanges])

  const handleChange = (field: string, value: any, dynamic = false) => {
    setDirty(true)
    setData((prev) => dynamic
      ? { ...prev, field_values: { ...(prev.field_values || {}), [field]: value } }
      : { ...prev, [field]: value }
    )
  }

  const handleSave = async (): Promise<boolean> => {
    setSaving(true)
    try {
      await dailyLogsApi.update(log.id, data)
      setDirty(false)
      offlineDrafts.remove(log.id)
      setOfflineDraft(null)
      showSnackbar('日报草稿已保存', 'success')
      onSaved?.()
      return true
    } catch (err: any) {
      offlineDrafts.save(log.id, data)
      setOfflineDraft(offlineDrafts.get(log.id))
      toastError(err, '网络不可用，草稿已安全保存在本机，恢复网络后可继续保存')
      return false
    } finally {
      setSaving(false)
    }
  }
  saveRef.current = handleSave

  const handleSubmit = async () => {
    try {
      // 状态流转不携带表单内容；有修改时必须先成功保存，避免“已提交但内容未入库”。
      if (dirty && !(await handleSave())) return
      await dailyLogsApi.submit(log.id)
      showSnackbar('已提交复核', 'success')
      onStatusChange?.()
    } catch (err) {
      toastError(err, '提交失败')
    }
  }

  const restoreOfflineDraft = () => {
    if (!offlineDraft) return
    setData((current) => ({ ...current, ...offlineDraft.data }))
    setDirty(true)
    setOfflineDraft(null)
    showSnackbar('已恢复本机弱网草稿，请确认后保存提交', 'info')
  }

  const handleApprove = async () => {
    try {
      await dailyLogsApi.approve(log.id)
      onStatusChange?.()
    } catch (err) {
      toastError(err, '审核失败')
    }
  }

  const handleReturn = async (reason: string) => {
    try {
      await dailyLogsApi.return(log.id, reason)
      setReturnDialogOpen(false)
      setReturnReason('')
      onStatusChange?.()
    } catch (err) {
      toastError(err, '退回失败')
    }
  }

  const handleRemoveImage = async (imageId: string) => {
    await dailyLogsApi.unbindImage(log.id, imageId)
    onSaved?.()
  }

  const openEvidencePicker = async () => {
    setEvidenceOpen(true)
    setEvidenceLoading(true)
    setSelectedEvidence(new Set())
    try {
      const response = await imagesApi.list({
        project_id: log.project_id || undefined,
        workpoint_id: log.workpoint_id,
        start_date: log.date,
        end_date: log.date,
        page_size: 100,
      })
      const bound = new Set((log.images || []).map((image) => image.id))
      setEvidenceCandidates((response.data?.items || []).filter((image) => !bound.has(image.id)))
    } catch (err) {
      toastError(err, '加载当日现场影像失败')
    } finally {
      setEvidenceLoading(false)
    }
  }

  const bindSelectedEvidence = async () => {
    if (!selectedEvidence.size) return
    setEvidenceLoading(true)
    try {
      await dailyLogsApi.bindImages(log.id, [...selectedEvidence])
      setEvidenceOpen(false)
      showSnackbar(`已绑定 ${selectedEvidence.size} 张现场影像`, 'success')
      onSaved?.()
    } catch (err) {
      toastError(err, '绑定影像失败')
    } finally {
      setEvidenceLoading(false)
    }
  }

  const canEdit = log.status === 'draft' || log.status === 'returned'
  const canSubmit = canEdit
  const canApproveOrReturn = canReview && log.status === 'pending_review'
  const closureMissing = [
    !String(data.process || '').trim() ? '工序内容' : '',
    !String(data.completion || '').trim() ? '完成情况' : '',
    data.personnel_count === '' || data.personnel_count == null ? '现场人数' : '',
    data.machinery_count === '' || data.machinery_count == null ? '机械台数' : '',
    (data.quantity_done === '' || data.quantity_done == null) && (data.completion_percent === '' || data.completion_percent == null) ? '完成工程量或完成度' : '',
    data.quantity_done !== '' && data.quantity_done != null && !String(data.quantity_unit || '').trim() ? '工程量单位' : '',
    !(log.images || []).length ? '至少 1 张现场影像' : '',
  ].filter(Boolean)
  const closureReady = closureMissing.length === 0

  return (
    <Box>
      {offlineDraft && <Alert severity="warning" sx={{ mb: 2 }} action={<Button color="inherit" size="small" onClick={restoreOfflineDraft}>恢复草稿</Button>}>本机存在 {offlineDraft.saved_at.slice(0, 16).replace('T', ' ')} 保存的弱网草稿。</Alert>}
      {/* 顶部信息 */}
      <Paper sx={{ p: 2, mb: 2, bgcolor: '#FFFFFF' }}>
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <Box sx={{ display: 'flex', gap: 2, alignItems: 'center' }}>
            <Typography variant="h6" sx={{ color: '#1F2933' }}>{log.date}</Typography>
            <Chip
              label={DAILY_LOG_STATUS_LABELS[log.status]}
              sx={{ bgcolor: `${DAILY_LOG_STATUS_COLORS[log.status]}20`, color: DAILY_LOG_STATUS_COLORS[log.status] }}
            />
            <Typography variant="body2" sx={{ color: '#5A6675' }}>版本 v{log.version}</Typography>
            {log.status === 'submitted' && (
              <Typography variant="caption" sx={{ color: '#2E7D5B' }}>
                已批准
              </Typography>
            )}
            <Button size="small" startIcon={<HistoryIcon />} onClick={openVersions} sx={{ color: '#5A6675' }}>历史版本</Button>
          </Box>
          <Box sx={{ display: 'flex', gap: 1 }}>
            {canEdit && (
              <Button variant="outlined" startIcon={<SaveIcon />} onClick={handleSave} disabled={saving}>
                {saving ? '保存中...' : '保存草稿'}
              </Button>
            )}
            {canSubmit && (
            <Button variant="contained" color="primary" startIcon={<SendIcon />} onClick={handleSubmit} disabled={saving || !closureReady}>
                提交复核
              </Button>
            )}
            {canApproveOrReturn && (
              <>
                <Button variant="contained" color="success" startIcon={<CheckCircleIcon />} onClick={handleApprove} disabled={!closureReady}>
                  审核通过
                </Button>
                <Button variant="outlined" color="error" startIcon={<UndoIcon />} onClick={() => setReturnDialogOpen(true)}>
                  退回修改
                </Button>
              </>
            )}
          </Box>
        </Box>
      </Paper>

      <Alert severity={closureReady ? 'success' : 'warning'} sx={{ mb: 2 }}>
        <Typography variant="body2" fontWeight={700}>{closureReady ? '日报证据闭环完整，可提交或审核' : '日报尚不能进入正式数据资产'}</Typography>
        {!closureReady && <Typography variant="caption">待补充：{closureMissing.join('、')}</Typography>}
      </Alert>

      {/* 左右分栏 */}
      <Grid container spacing={2}>
        {/* 左栏：表单 */}
        <Grid item xs={12} md={8}>
          <Paper sx={{ p: 2, bgcolor: '#FFFFFF' }}>
            <DailyLogForm data={data} onChange={handleChange} readOnly={!canEdit} sections={sections || undefined} />
          </Paper>
        </Grid>
        {/* 右栏：绑定影像 */}
        <Grid item xs={12} md={4}>
          <Paper sx={{ p: 2, bgcolor: '#FFFFFF' }}>
            <Typography variant="subtitle2" sx={{ color: '#5A6675', mb: 1.5 }}>
              绑定影像 ({log.images?.length || 0})
            </Typography>
            {canEdit && <Button fullWidth variant="outlined" onClick={openEvidencePicker} sx={{ mb: 1.5 }}>从当日影像选择</Button>}
            <BoundImages
              images={log.images || []}
              onRemove={canEdit ? handleRemoveImage : undefined}
              readOnly={!canEdit}
            />
          </Paper>
        </Grid>
      </Grid>

      <Dialog open={evidenceOpen} onClose={() => setEvidenceOpen(false)} maxWidth="sm" fullWidth>
        <DialogTitle>绑定当日现场影像</DialogTitle>
        <DialogContent dividers>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
            仅显示当前分部分项在 {log.date} 采集、且尚未绑定到本日报的影像。
          </Typography>
          {evidenceLoading ? <Box sx={{ py: 4, textAlign: 'center' }}><CircularProgress size={28} /></Box> : (
            <Stack spacing={0.5}>
              {evidenceCandidates.map((image) => <FormControlLabel
                key={image.id}
                control={<Checkbox checked={selectedEvidence.has(image.id)} onChange={(event) => setSelectedEvidence((previous) => {
                  const next = new Set(previous)
                  if (event.target.checked) next.add(image.id); else next.delete(image.id)
                  return next
                })} />}
                label={`${image.original_filename || '现场影像'} · ${image.recognition_status === 'recognized' ? '已识别' : image.recognition_status === 'failed' ? '识别失败' : '待识别'}`}
              />)}
              {!evidenceCandidates.length && <Alert severity="info">当前日期和分部分项下没有可绑定影像，请先到影像中心上传并归档。</Alert>}
            </Stack>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setEvidenceOpen(false)}>取消</Button>
          <Button variant="contained" disabled={!selectedEvidence.size || evidenceLoading} onClick={bindSelectedEvidence}>绑定所选影像</Button>
        </DialogActions>
      </Dialog>

      {/* 退回原因对话框（替代原生 prompt，UX 更一致） */}
      <Dialog open={returnDialogOpen} onClose={() => setReturnDialogOpen(false)} maxWidth="sm" fullWidth>
        <DialogTitle>退回日报修改</DialogTitle>
        <DialogContent>
          <TextField
            autoFocus
            margin="dense"
            label="退回原因"
            fullWidth
            multiline
            rows={3}
            value={returnReason}
            onChange={(e) => setReturnReason(e.target.value)}
            placeholder="请填写需要修改的具体内容，技术员将看到此说明"
          />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setReturnDialogOpen(false)}>取消</Button>
          <Button
            color="error"
            variant="contained"
            disabled={!returnReason.trim()}
            onClick={() => handleReturn(returnReason.trim())}
          >
            确认退回
          </Button>
        </DialogActions>
      </Dialog>

      {/* 历史版本（交工资料留痕） */}
      <Dialog open={versionsOpen} onClose={() => setVersionsOpen(false)} maxWidth="md" fullWidth>
        <DialogTitle sx={{ color: '#1F2933' }}>历史版本（共 {versions.length} 份）</DialogTitle>
        <DialogContent>
          {versions.length === 0 ? (
            <Typography variant="body2" sx={{ color: '#5A6675', py: 3, textAlign: 'center' }}>暂无历史版本</Typography>
          ) : (
            <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
              {versions.map((v) => (
                <Paper key={v.id} variant="outlined" sx={{ p: 1.5, bgcolor: '#F7F9FC' }}>
                  <Typography variant="caption" sx={{ color: '#1565A0', fontWeight: 700 }}>
                    v{v.version} · {v.created_at?.slice(0, 16)?.replace('T', ' ')}
                  </Typography>
                  <Box sx={{ mt: 0.5 }}>
                    {v.data?.process && <VersionField k="工序" v={v.data.process} />}
                    {v.data?.personnel && <VersionField k="人员" v={v.data.personnel} />}
                    {v.data?.completion && <VersionField k="完成情况" v={v.data.completion} />}
                    {v.data?.issues && <VersionField k="问题" v={v.data.issues} />}
                    {v.data?.daily_output_value && <VersionField k="产值" v={`¥${v.data.daily_output_value}`} />}
                  </Box>
                </Paper>
              ))}
            </Box>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setVersionsOpen(false)}>关闭</Button>
        </DialogActions>
      </Dialog>
    </Box>
  )
}

const VersionField: React.FC<{ k: string; v: string }> = ({ k, v }) => (
  <Typography variant="caption" sx={{ color: '#5A6675', display: 'block' }}>
    <b style={{ color: '#1F2933' }}>{k}：</b>{v}
  </Typography>
)

export default DailyLogEditor
