/** ImageUploader — 拖拽批量上传 */
import React, { useState, useCallback, useEffect, useRef } from 'react'
import { Box, Button, Typography, LinearProgress, Paper, Select, MenuItem, FormControl, InputLabel, TextField, Stack, CircularProgress } from '@mui/material'
import CloudUploadIcon from '@mui/icons-material/CloudUpload'
import CameraAltIcon from '@mui/icons-material/CameraAlt'
import { imagesApi } from '../../api/images'
import { dailyLogsApi, type ReportCandidate } from '../../api/dailyLogs'
import WorkpointPicker from '../common/WorkpointPicker'
import { useUIContext } from '../../store/UIContext'
import { useProject } from '../../store/ProjectContext'
import { today } from '../../utils/dateUtils'
import { colors } from '../../theme/tokens'
import { type Workpoint, type CaptureMethod } from '../../types'
import { CAPTURE_METHOD_LABELS } from '../../utils/constants'

interface Props {
  workpoints: Workpoint[]
  onUploaded?: (workpointId: string, imageIds: string[], captureDate: string, captureDates: string[], unknownDateCount: number) => void
  /** 兼容保留：逐张上传后错误已内部反馈，不再外抛 */
  onError?: (msg: string) => void
}

const ImageUploader: React.FC<Props> = ({ workpoints, onUploaded, onError }) => {
  const [showAllCandidates, setShowAllCandidates] = useState(false)
  const [dragOver, setDragOver] = useState(false)
  // 阶段 5 影像专项：逐张上传状态机（部分失败不影响其它图片，支持单张重试）
  type UploadItem = {
    key: string; file: File; status: 'waiting' | 'uploading' | 'success' | 'failed'
    errMsg?: string; kind?: 'certain' | 'unknown'
    idempotencyKey: string
  }
  const batchContext = useRef<{ projectId?: string; workpointId: string; method: string; time: string } | null>(null)
  const uploadedDates = useRef(new Map<string, string>())
  const uploadedIds = useRef(new Map<string, string>())
  const [files, setFiles] = useState<UploadItem[]>([])
  const [uploading, setUploading] = useState(false)
  const [workpointId, setWorkpointId] = useState('')
  const [captureMethod, setCaptureMethod] = useState<CaptureMethod>('phone')
  // 补填拍摄时间：照片经微信/截图传输时 EXIF 常被剥离，按上传时间归档会把昨天的照片归错档
  const [captureTime, setCaptureTime] = useState('')
  const { currentProject } = useProject()
  const { setUnsavedChanges } = useUIContext()
  const unfinished = files.some(file => file.status !== 'success')
  useEffect(() => {
    setUnsavedChanges(unfinished || uploading, undefined, { blocked: uploading, message: uploading ? '本批上传仍在处理中，请等待结果再离开。' : '本批还有未上传或结果未确认的文件。离开会丢失本机待传文件与重试信息；已上传影像仍保留在证据查询中。' })
    return () => setUnsavedChanges(false)
  }, [unfinished, uploading, setUnsavedChanges])
  useEffect(() => {
    if (!unfinished && !uploading) return
    const guard = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = '' }
    window.addEventListener('beforeunload', guard)
    return () => window.removeEventListener('beforeunload', guard)
  }, [unfinished, uploading])

  useEffect(() => { setWorkpointId('') }, [currentProject?.id])

  // 阶段 1C：今日候选分项 —— 上传时「确认」而不是 5 层「检索」；候选只是省事入口，失败静默降级
  const [candidates, setCandidates] = useState<ReportCandidate[]>([])
  useEffect(() => {
    if (!currentProject?.id) { setCandidates([]); return }
    let cancelled = false
    dailyLogsApi
      .reportCandidates({ date: today(), project_id: currentProject.id })
      .then((res) => { if (!cancelled) setCandidates(res.data?.candidates || []) })
      .catch(() => { if (!cancelled) setCandidates([]) })
    return () => { cancelled = true }
  }, [currentProject?.id])

  const pickDirectly = (id: string) => {
    if (!batchContext.current) setWorkpointId(id)
  }

  const toItem = (file: File): UploadItem => {
    // 幂等键语义（白总 2026-09-21）：= 一次上传任务的唯一身份，不是文件特征推导。
    // crypto.randomUUID：加入队列时生成一次，同一 UploadItem 重试永远复用；
    // 用户两次主动选择同一文件 = 两个上传任务，各自 UUID，不会被错误去重。
    return {
      key: `${file.name}-${file.size}-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      file, status: 'waiting', idempotencyKey: crypto.randomUUID(),
    }
  }

  const handleDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault()
    if (batchContext.current || uploading) return
    setDragOver(false)
    const droppedFiles = Array.from(e.dataTransfer.files)
    setFiles((prev) => [...prev, ...droppedFiles.map(toItem)])
  }, [])

  const handleSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (batchContext.current || uploading) return
    const fileList = e.target.files
    if (fileList) {
      setFiles((prev) => [...prev, ...Array.from(fileList).map(toItem)])
    }
  }

  /** 业务化错误文案：技术异常不直接抛给用户 */
  const humanizeUploadError = (err: any): string => {
    const msg: string = err?.response?.data?.message || err?.message || ''
    const status = err?.response?.status ?? (typeof err?.code === 'number' ? err.code : undefined)
    if (msg.includes('校验失败') || msg.includes('伪造')) return '文件内容与扩展名不符（可能已损坏或非真实照片），请重新拍摄或选择正确文件'
    if (msg.includes('过大') || msg.includes('限大小')) return '文件超过 50MB 上限，请压缩后重试'
    if (status === 413) return '文件超过服务器大小限制，请压缩后重试'
    if (!status) return '网络连接失败，请检查网络后点击重试'
    return msg || '上传失败，请重试'
  }

  const updateItem = (key: string, patch: Partial<UploadItem>) =>
    setFiles((prev) => prev.map((it) => (it.key === key ? { ...it, ...patch } : it)))

  const uploadItem = async (item: UploadItem) => {
    updateItem(item.key, { status: 'uploading', errMsg: undefined })
    try {
      const context = batchContext.current || { projectId: currentProject?.id, workpointId, method: captureMethod, time: captureTime }
      batchContext.current = context
      const response = await imagesApi.uploadOne(item.file, context.workpointId || undefined, undefined, context.method, context.projectId, context.time || undefined, item.idempotencyKey)
      const id = response.data?.[0]?.id
      if (!id) throw new Error('上传结果未确认，请重试')
      uploadedIds.current.set(item.key, id)
      const actualDate = response.data[0].capture_time?.slice(0, 10) || context.time.slice(0, 10)
      if (actualDate) uploadedDates.current.set(item.key, actualDate)
      updateItem(item.key, { status: 'success', kind: undefined })
      return true
    } catch (err: any) {
      // 失败分类：4xx（除 408/429）= 确定失败；timeout/断网/5xx = 结果未知（服务端可能已成功，重试安全——幂等键去重）
      const status: number | undefined = err?.response?.status ?? (typeof err?.code === 'number' ? err.code : undefined)
      const unknown = !status || status === 408 || status === 429 || status >= 500 || err?.code === 'ECONNABORTED'
      const kind: 'certain' | 'unknown' = unknown ? 'unknown' : 'certain'
      const msg = kind === 'unknown'
        ? '上传结果未确认（网络中断或服务超时），可安全重试，不会产生重复'
        : humanizeUploadError(err)
      updateItem(item.key, { status: 'failed', errMsg: msg, kind })
      onError?.(msg)
      return false
    }
  }

  const retryItem = async (key: string) => {
    const item = files.find((it) => it.key === key)
    if (!item || uploading) return
    setUploading(true)
    await uploadItem(item)
    setUploading(false)
    if (files.every(file => uploadedIds.current.has(file.key))) finishBatch()
  }

  const finishBatch = (batchFiles = files) => {
    const context = batchContext.current
    if (context && batchFiles.length && batchFiles.every(file => uploadedIds.current.has(file.key))) {
      const unknownDateCount = batchFiles.filter(file => !uploadedDates.current.has(file.key)).length
      const dates = [...new Set(batchFiles.map(file => uploadedDates.current.get(file.key)).filter((d): d is string => !!d))]
      onUploaded?.(context.workpointId, batchFiles.map(file => uploadedIds.current.get(file.key)!), dates.length === 1 && !unknownDateCount ? dates[0] : '', dates, unknownDateCount)
    }
  }

  const removeCertainFailure = (key: string) => {
    const item = files.find(file => file.key === key)
    if (uploading || item?.status !== 'failed' || item.kind !== 'certain') return
    const remaining = files.filter(file => file.key !== key)
    setFiles(remaining)
    if (!remaining.length) {
      batchContext.current = null
      uploadedIds.current.clear()
      uploadedDates.current.clear()
    } else finishBatch(remaining)
  }

  const handleUpload = async () => {
    if (uploading || files.length === 0 || !workpointId) return
    setUploading(true)
    // 逐张串行上传：单张失败不影响其它图片（阶段 5 影像专项，弱网/坏文件链）
    let allOk = true
    for (const item of files.filter((it) => it.status !== 'success')) {
      const ok = await uploadItem(item)
      if (!ok) allOk = false
    }
    setUploading(false)
    // 仅全部成功才通知父级刷新/切 Tab；有失败留在本页重试（阶段 5 批 3 纠偏）
    if (allOk) finishBatch()
  }

  return (
    <Paper sx={{ p: 3, bgcolor: '#FFFFFF', border: '1px solid #E2E8F0' }}>
      <Typography variant="subtitle1" sx={{ fontWeight: 700, mb: 1.5 }}>1. 选择施工分项</Typography>
      <WorkpointPicker workpoints={workpoints} value={workpointId} onChange={pickDirectly} label="所属施工分项" leafOnly disabled={!!batchContext.current || uploading}
        placeholder="搜索分项名称或清单编码" sx={{ minWidth: 0, width: '100%', mb: 1.5 }} />
      {workpointId && <Box sx={{ mb: 2, px: 1.5, py: 1.25, bgcolor: '#F4F8FC', borderLeft: '2px solid #1565A0' }}>
        <Typography variant="caption" color="text.secondary">请核对完整工程归属</Typography>
        <Typography variant="body2" sx={{ mt: 0.5, lineHeight: 1.6 }}>{(() => {
          const chain: string[] = []
          let cursor = workpoints.find(item => item.id === workpointId)
          let guard = 0
          while (cursor && guard++ < 8) { chain.unshift(cursor.name); cursor = cursor.parent_id ? workpoints.find(item => item.id === cursor!.parent_id) : undefined }
          return chain.join(' / ')
        })()}</Typography>
        <Typography variant="caption" color="text.secondary">清单编码：{workpoints.find(item => item.id === workpointId)?.code || '未记录'}</Typography>
      </Box>}
      {(() => {
        const pending = candidates.filter(item => !item.filled_today)
        if (!pending.length) return null
        const shown = showAllCandidates ? pending : pending.slice(0, 3)
        return <Box sx={{ mb: 2.5 }}>
          <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 0.75 }}>或选择本周计划与常用分项</Typography>
          <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: 'repeat(3, minmax(0, 1fr))' }, gap: 0.75 }}>
            {shown.map(item => <Button key={item.workpoint_id} data-testid="candidate-chip" disabled={!!batchContext.current || uploading} size="small" onClick={() => pickDirectly(item.workpoint_id)}
              sx={{ textAlign: 'left', minWidth: 0, justifyContent: 'flex-start', px: 1.25, py: 1, border: '1px solid', borderColor: workpointId === item.workpoint_id ? '#1565A0' : '#E2E8F0', bgcolor: workpointId === item.workpoint_id ? '#EEF5FB' : '#FFFFFF' }}>
              <Box sx={{ minWidth: 0 }}><Typography variant="body2" sx={{ fontWeight: 500, fontSize: 12, lineHeight: 1.5, display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>{item.name || item.code || '未命名分项'}</Typography><Typography variant="caption" color="text.secondary">{item.source_label}</Typography></Box>
            </Button>)}
          </Box>
          {pending.length > 3 && <Button disabled={!!batchContext.current || uploading} size="small" sx={{ mt: 0.5 }} onClick={() => setShowAllCandidates(value => !value)}>{showAllCandidates ? '收起候选' : `查看其余 ${pending.length - 3} 项`}</Button>}
        </Box>
      })()}
      <Box sx={{ mt: 2.5, pt: 2, mb: 1.5, borderTop: '1px solid #E2E8F0' }}>
        <Typography variant="subtitle1" sx={{ fontWeight: 700, mb: 1.5 }}>2. 选择现场影像</Typography>
        <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap', alignItems: 'flex-start' }}>
          <FormControl size="small" sx={{ minWidth: 120 }}><InputLabel>采集方式</InputLabel><Select disabled={!!batchContext.current} value={captureMethod} onChange={e => setCaptureMethod(e.target.value as CaptureMethod)} label="采集方式">{Object.entries(CAPTURE_METHOD_LABELS).map(([key, value]) => <MenuItem key={key} value={key}>{value}</MenuItem>)}</Select></FormControl>
          <TextField size="small" type="datetime-local" label="拍摄时间（可补填）" disabled={!!batchContext.current} value={captureTime} onChange={e => setCaptureTime(e.target.value)} InputLabelProps={{ shrink: true }} sx={{ minWidth: 0, width: { xs: '100%', sm: 260 } }} helperText="照片没有拍摄时间时补填，避免日报日期归错" />
        </Box>
      </Box>

      <Box
        onDragOver={(e) => { e.preventDefault(); setDragOver(true) }}
        onDragLeave={() => setDragOver(false)}
        onDrop={handleDrop}
        sx={{
          border: `2px dashed ${dragOver ? '#1565A0' : '#E2E8F0'}`,
          borderRadius: 2,
          p: 4,
          textAlign: 'center',
          cursor: 'pointer',
          bgcolor: dragOver ? 'rgba(21,101,160,0.08)' : 'transparent',
          transition: 'all 0.2s',
        }}
        onClick={() => { if (!batchContext.current && !uploading) document.getElementById('file-input')?.click() }}
      >
        <input id="file-input" disabled={uploading || !!batchContext.current} type="file" multiple accept="image/*,video/*" onChange={handleSelect} style={{ display: 'none' }} />
        {/* 现场用手机：单独给一个后置摄像头直拍入口，省掉"先拍照再进相册选" */}
        <input
          id="camera-input" disabled={uploading || !!batchContext.current} type="file" accept="image/*" capture="environment"
          onChange={handleSelect} style={{ display: 'none' }}
        />
        <CloudUploadIcon sx={{ fontSize: 48, color: '#1565A0', mb: 1 }} />
        <Typography variant="body1" sx={{ color: '#1F2933' }}>拖拽文件到此处或点击选择</Typography>
        <Typography variant="body2" sx={{ color: '#5A6675', mt: 0.5 }}>支持 JPG/PNG/MP4，单文件 ≤ 50MB</Typography>
        <Button
          variant="outlined"
          startIcon={<CameraAltIcon />}
          sx={{ mt: 1.5 }}
          onClick={(event) => {
            event.stopPropagation()
            document.getElementById('camera-input')?.click()
          }}
        >
          现场拍照上传
        </Button>
      </Box>

      {files.length > 0 && (() => {
        const okCount = files.filter((it) => it.status === 'success').length
        const failCount = files.filter((it) => it.status === 'failed').length
        const uploadingCount = files.filter((it) => it.status === 'uploading').length
        return (
        <Box sx={{ mt: 2 }}>
          <Typography variant="body2" sx={{ color: colors.textSecondary, mb: 1 }}>
            已选择 {files.length} 个文件
            {uploadingCount > 0 && ` · 上传中 ${uploadingCount}`}
            {okCount > 0 && ` · 成功 ${okCount}`}
            {failCount > 0 && ` · 失败 ${failCount}`}
          </Typography>
          {uploading && <LinearProgress sx={{ mb: 1 }} />}
          <Stack spacing={0.5}>
            {files.map((it) => (
              <Box key={it.key} sx={{ display: 'flex', alignItems: 'center', gap: 1, px: 1, py: 0.5, borderRadius: 1, bgcolor: it.status === 'failed' ? colors.errorBg : 'transparent' }}>
                <Typography variant="caption" sx={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', color: colors.textPrimary }}>
                  {it.file.name}（{Math.max(1, Math.round(it.file.size / 1024))} KB）
                </Typography>
                {it.status === 'waiting' && <Typography variant="caption" sx={{ color: colors.textSecondary }}>待上传</Typography>}
                {it.status === 'uploading' && <CircularProgress size={14} />}
                {it.status === 'success' && <Typography variant="caption" sx={{ color: colors.statusGreen, fontWeight: 700 }}>✓ 已上传</Typography>}
                {it.status === 'failed' && (
                  <>
                    <Typography variant="caption" sx={{ color: colors.error, maxWidth: 340, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {it.errMsg || '上传失败'}
                    </Typography>
                    <Button disabled={uploading} size="small" variant="outlined" onClick={() => retryItem(it.key)}>重试</Button>
                    {it.kind === 'certain' && <Button disabled={uploading} size="small" onClick={() => removeCertainFailure(it.key)}>移出本批</Button>}
                  </>
                )}
              </Box>
            ))}
          </Stack>
          <Button variant="contained" color="primary" onClick={handleUpload} disabled={uploading || files.filter((it) => it.status !== 'success').length === 0 || !workpointId}>
            {uploading ? '上传中…' : `上传 ${files.filter((it) => it.status !== 'success').length} 个文件`}
          </Button>
        </Box>
        )
      })()}
    </Paper>
  )
}

export default ImageUploader
