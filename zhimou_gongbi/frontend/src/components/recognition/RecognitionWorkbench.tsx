/**
 * RecognitionWorkbench — 三栏识别工作台
 * 左栏：影像列表 / 中栏：原始影像 / 右栏：结构化识别结果
 */
import React, { useState, useEffect, useCallback } from 'react'
import { Autocomplete, Box, Typography, Button, LinearProgress, Chip, Grid, List, ListItemButton, ListItemText, ListItemIcon, Paper, Snackbar, Alert, Tabs, Tab, useMediaQuery, TextField } from '@mui/material'
import ImageIcon from '@mui/icons-material/Image'
import ImageSearchIcon from '@mui/icons-material/ImageSearch'
import DescriptionIcon from '@mui/icons-material/Description'
import { useNavigate } from 'react-router-dom'
import { useProject } from '../../store/ProjectContext'
import { imagesApi } from '../../api/images'
import AuthImage from '../image/AuthImage'
import { recognitionApi } from '../../api/recognition'
import { dailyLogsApi } from '../../api/dailyLogs'
import { workpointsApi } from '../../api/workpoints'
import type { SiteImage, RecognitionResult, AIStatus, RecognitionJob, Workpoint } from '../../types'
import ScanAnimation from './ScanAnimation'
import ResultCard from './ResultCard'
import { RECOGNITION_STATUS_LABELS, RECOGNITION_STATUS_COLORS } from '../../utils/constants'

/** 是否为短视频/航拍视频文件（识别走抽帧聚合管线） */
const isVideoFile = (img: SiteImage | null): boolean => {
  const ft = (img?.file_type || '').toLowerCase()
  return ft === 'mp4' || ft === 'mov' || /\.(mp4|mov)$/i.test(img?.original_filename || '')
}

interface Props {
  /** 可选：外部预选分部分项（嵌入场景一般留空，由内部加载列表） */
  workpointId?: string
}

const RecognitionWorkbench: React.FC<Props> = ({ workpointId: initialWorkpointId }) => {
  const navigate = useNavigate()
  const { currentProject, projectKey } = useProject()
  const [workpoints, setWorkpoints] = useState<Workpoint[]>([])
  const [workpointId, setWorkpointId] = useState<string>(initialWorkpointId || '')
  const [images, setImages] = useState<SiteImage[]>([])
  const [selectedImage, setSelectedImage] = useState<SiteImage | null>(null)
  const [result, setResult] = useState<RecognitionResult | null>(null)
  const [latestJob, setLatestJob] = useState<RecognitionJob | null>(null)
  const [aiStatus, setAiStatus] = useState<AIStatus | null>(null)
  const [scanning, setScanning] = useState(false)
  const [progress, setProgress] = useState(0)
  const [recognizing, setRecognizing] = useState(false)
  const [reviewing, setReviewing] = useState(false)
  const [mobileStep, setMobileStep] = useState(0)
  const [snackbar, setSnackbar] = useState<{ open: boolean; msg: string; severity: 'success' | 'error' | 'warning' }>({ open: false, msg: '', severity: 'success' })
  const isMobile = useMediaQuery('(max-width:899.95px)')
  const parentIds = new Set(workpoints.map((item) => item.parent_id).filter(Boolean))
  const reportableWorkpoints = workpoints.filter((item) => !parentIds.has(item.id))
  const selectedWorkpoint = reportableWorkpoints.find((item) => item.id === workpointId) || null

  // 加载分部分项列表（仅用于识别工作台的筛选下拉）
  useEffect(() => {
    if (!currentProject?.id) return
    workpointsApi.list(undefined, currentProject.id).then((res) => {
      setWorkpoints(res.data || [])
    }).catch(() => setWorkpoints([]))
  }, [currentProject?.id, projectKey])

  // 加载影像列表（始终按项目过滤；仅在选定分部分项时过滤）
  const loadImages = useCallback(async () => {
    const params: Record<string, any> = {
      page_size: 50,
      project_id: currentProject?.id,
    }
    if (workpointId) params.workpoint_id = workpointId
    const res = await imagesApi.list(params)
    setImages(res.data?.items || [])
    if (res.data?.items?.length > 0 && !selectedImage) {
      setSelectedImage(res.data.items[0])
      loadResult(res.data.items[0].id)
      loadLatestJob(res.data.items[0].id)
    }
  }, [workpointId, currentProject?.id])

  // 加载 AI 状态
  const loadStatus = useCallback(async () => {
    const res = await recognitionApi.getStatus()
    setAiStatus(res.data)
  }, [])

  // 加载识别结果（人工复核状态来自服务器，前端不再维护本地“已确认”假状态）
  const loadResult = async (imageId: string) => {
    try {
      const res = await recognitionApi.getResult(imageId)
      setResult(res.data)
    } catch {
      setResult(null)
    }
  }

  const loadLatestJob = async (imageId: string) => {
    try {
      const res = await recognitionApi.getJobs(imageId)
      setLatestJob(res.data?.items?.[0] || null)
    } catch {
      setLatestJob(null)
    }
  }

  useEffect(() => { loadImages(); loadStatus() }, [loadImages, loadStatus])

  // 选中影像
  const handleSelectImage = (img: SiteImage) => {
    setSelectedImage(img)
    loadResult(img.id)
    loadLatestJob(img.id)
    if (isMobile) setMobileStep(1)
  }

  // 开始识别
  const handleRecognize = async () => {
    if (!selectedImage) return
    setRecognizing(true)
    setScanning(true)
    setProgress(0)

    // 模拟进度
    const timer = setInterval(() => {
      setProgress((p) => Math.min(p + 10, 90))
    }, 200)

    try {
      const res = await recognitionApi.recognize(selectedImage.id)
      setResult(res.data)
      await loadLatestJob(selectedImage.id)
      setProgress(100)
      setSnackbar({ open: true, msg: '识别完成，请人工核验后确认', severity: 'success' })
      if (isMobile) setMobileStep(2)
      // 刷新影像列表状态
      loadImages()
    } catch (err: any) {
      console.error('识别失败:', err)
      const msg = err?.response?.data?.message || err?.message || '识别失败，请检查 AI 模型配置'
      setSnackbar({ open: true, msg, severity: 'error' })
    } finally {
      clearInterval(timer)
      setScanning(false)
      setRecognizing(false)
      setTimeout(() => setProgress(0), 500)
    }
  }

  const handleRetry = async () => {
    if (!latestJob || !selectedImage) return
    setRecognizing(true)
    try {
      const res = await recognitionApi.retryJob(latestJob.id)
      setResult(res.data)
      await loadLatestJob(selectedImage.id)
      setSnackbar({ open: true, msg: '重试完成，新结果需重新人工确认', severity: 'success' })
      loadImages()
    } catch (err: any) {
      setSnackbar({ open: true, msg: err?.response?.data?.message || err?.message || '重试失败', severity: 'error' })
    } finally { setRecognizing(false) }
  }

  const handleSaveResult = async (data: Partial<RecognitionResult>) => {
    if (!result) return
    setReviewing(true)
    try {
      const res = await recognitionApi.updateResult(result.id, data)
      setResult(res.data)
      setSnackbar({ open: true, msg: '识别内容已保存，原确认状态已撤销，请重新人工确认', severity: 'warning' })
    } catch (err: any) {
      setSnackbar({ open: true, msg: err?.response?.data?.message || err?.message || '保存识别结果失败', severity: 'error' })
    } finally { setReviewing(false) }
  }

  const handleConfirmResult = async () => {
    if (!result) return
    setReviewing(true)
    try {
      const res = await recognitionApi.confirmResult(result.id)
      setResult(res.data)
      setSnackbar({ open: true, msg: '已写入服务器人工确认记录', severity: 'success' })
    } catch (err: any) {
      setSnackbar({ open: true, msg: err?.response?.data?.message || err?.message || '人工确认失败', severity: 'error' })
    } finally { setReviewing(false) }
  }

  const handleRejectResult = async () => {
    if (!result) return
    const reason = window.prompt('请输入驳回原因（将作为审计记录保留）')?.trim()
    if (!reason) return
    setReviewing(true)
    try {
      const res = await recognitionApi.rejectResult(result.id, reason)
      setResult(res.data)
      setSnackbar({ open: true, msg: '识别结果已驳回并留痕', severity: 'warning' })
    } catch (err: any) {
      setSnackbar({ open: true, msg: err?.response?.data?.message || err?.message || '驳回失败', severity: 'error' })
    } finally { setReviewing(false) }
  }

  // 生成日报草稿：允许先生成；后端会在正式提交/批准前强制检查人工确认状态。
  const handleGenerateLog = async () => {
    if (!selectedImage || !result) return
    if (!selectedImage.workpoint_id) {
      setSnackbar({ open: true, msg: '该影像未归属分部分项，请先在影像中心补充分部分项', severity: 'warning' })
      return
    }
    try {
      const evidenceDate = (selectedImage.capture_time || selectedImage.created_at || new Date().toISOString()).slice(0, 10)
      const wpId = selectedImage.workpoint_id
      const res = await dailyLogsApi.createFromRecognition([selectedImage.id], wpId, evidenceDate)
      if (res.data?.id) {
        navigate(`/daily-logs/${res.data.id}`)
      }
    } catch (err: any) {
      console.error('生成日报失败:', err)
      const msg = err?.message || '生成日报失败'
      setSnackbar({ open: true, msg, severity: 'error' })
    }
  }

  const imageListPanel = (
    <Paper sx={{ bgcolor: '#FFFFFF', height: { xs: 'auto', md: 'calc(100vh - 220px)' }, maxHeight: { xs: 'calc(100dvh - 330px)', md: 'none' }, overflow: 'auto' }}>
      <Typography variant="subtitle2" sx={{ p: 1.5, color: '#5A6675', borderBottom: '1px solid #E2E8F0' }}>
        影像列表 ({images.length})
      </Typography>
      <List dense>
        {images.map((img) => (
          <ListItemButton
            key={img.id}
            selected={selectedImage?.id === img.id}
            onClick={() => handleSelectImage(img)}
            sx={{
              '&.Mui-selected': { bgcolor: 'rgba(21,101,160,0.12)', borderLeft: '3px solid #1565A0' },
              borderBottom: '1px solid #E2E8F0',
            }}
          >
            <ListItemIcon sx={{ minWidth: 32 }}>
              <Box sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: RECOGNITION_STATUS_COLORS[img.recognition_status] }} />
            </ListItemIcon>
            <ListItemText
              primary={img.original_filename || '未命名'}
              secondary={RECOGNITION_STATUS_LABELS[img.recognition_status]}
              primaryTypographyProps={{ fontSize: 12, color: '#1F2933', noWrap: true }}
              secondaryTypographyProps={{ fontSize: 10, color: '#5A6675' }}
            />
          </ListItemButton>
        ))}
        {images.length === 0 && <Typography variant="body2" sx={{ px: 2, py: 4, color: '#5A6675', textAlign: 'center' }}>暂无可识别影像</Typography>}
      </List>
    </Paper>
  )

  const previewPanel = (
    <Paper sx={{ bgcolor: '#F4F6F9', height: { xs: 'min(62vh, 460px)', md: 'calc(100vh - 220px)' }, position: 'relative', overflow: 'hidden', borderRadius: 1 }}>
      {selectedImage ? (
        <>
          <AuthImage
            imageId={selectedImage.id}
            kind="file"
            media={isVideoFile(selectedImage) ? 'video' : 'image'}
            alt={selectedImage.original_filename || ''}
            style={{ width: '100%', height: '100%', objectFit: 'contain' }}
            onError={(e) => { (e.target as HTMLImageElement).style.display = 'none' }}
          />
          <ScanAnimation active={scanning} />
          {isVideoFile(selectedImage) && (
            <Box sx={{ position: 'absolute', top: 8, right: 8, zIndex: 2 }}>
              <Chip label="短视频 · 抽帧识别" size="small" sx={{ bgcolor: 'rgba(224,123,57,0.9)', color: '#FFFFFF', fontSize: 11, fontWeight: 600 }} />
            </Box>
          )}
          <Box sx={{ position: 'absolute', bottom: 0, left: 0, right: 0, p: 1, bgcolor: 'rgba(244,246,249,0.9)' }}>
            <Typography variant="caption" sx={{ color: '#5A6675' }}>
              {selectedImage.original_filename} | {RECOGNITION_STATUS_LABELS[selectedImage.recognition_status]}
            </Typography>
          </Box>
        </>
      ) : (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1, alignItems: 'center', justifyContent: 'center', height: '100%', color: '#5A6675' }}>
          <ImageIcon sx={{ fontSize: 64, color: '#CBD5E1' }} />
          <Typography variant="body2">先从影像列表选择一项</Typography>
        </Box>
      )}
    </Paper>
  )

  const resultPanel = (
    <Box sx={{ height: { xs: 'auto', md: 'calc(100vh - 220px)' }, minHeight: { xs: 360, md: 0 }, overflow: 'auto' }}>
      <ResultCard
        result={result}
        reviewing={reviewing}
        onConfirm={handleConfirmResult}
        onReject={handleRejectResult}
        onSave={handleSaveResult}
      />
    </Box>
  )

  return (
    <Box>
      {/* 顶部工具栏 */}
      <Paper sx={{ p: 2, mb: 2, bgcolor: '#FFFFFF' }}>
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1, gap: 2, flexWrap: 'wrap' }}>
          <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap' }}>
            <Autocomplete
              size="small"
              options={reportableWorkpoints}
              value={selectedWorkpoint}
              onChange={(_, value) => setWorkpointId(value?.id || '')}
              getOptionLabel={(wp) => `${wp.name}${wp.code ? `（${wp.code}）` : ''}`}
              isOptionEqualToValue={(option, value) => option.id === value.id}
              renderInput={(params) => <TextField {...params} label="识别分项" placeholder="全部或输入名称搜索" />}
              sx={{ minWidth: 300 }}
            />
            {aiStatus && (
              <>
                <Chip
                  label={`供应商: ${aiStatus.provider}`}
                  size="small"
                  sx={{ bgcolor: '#EEF2F6', color: '#3D83BD' }}
                />
                <Chip
                  label={`模式: ${aiStatus.mode === 'real' ? '真实调用' : '服务未配置'}`}
                  size="small"
                  sx={{ bgcolor: aiStatus.mode === 'real' ? 'rgba(46,125,91,0.12)' : 'rgba(224,123,57,0.12)', color: aiStatus.mode === 'real' ? '#2E7D5B' : '#E07B39' }}
                />
              </>
            )}
            {latestJob && (
              <Chip
                size="small"
                label={`最近任务：${latestJob.status === 'succeeded' ? '完成' : latestJob.status === 'failed' ? '失败' : '执行中'} · 第${latestJob.attempt || 1}次${latestJob.latency_ms ? ` · ${(latestJob.latency_ms / 1000).toFixed(1)}秒` : ''}`}
                title={[latestJob.provider, latestJob.model_name, latestJob.prompt_version].filter(Boolean).join(' · ') || undefined}
                sx={{
                  bgcolor: latestJob.status === 'succeeded' ? 'rgba(46,125,91,0.12)' : latestJob.status === 'failed' ? 'rgba(192,57,43,0.12)' : 'rgba(21,101,160,0.12)',
                  color: latestJob.status === 'succeeded' ? '#2E7D5B' : latestJob.status === 'failed' ? '#C0392B' : '#1565A0',
                }}
              />
            )}
          </Box>
          <Box sx={{ display: 'flex', gap: 1 }}>
            <Button variant="contained" color="primary" startIcon={<ImageSearchIcon />} onClick={handleRecognize} disabled={recognizing || !selectedImage}>
              {recognizing ? '识别中...' : '开始识别'}
            </Button>
            {latestJob?.status === 'failed' && <Button variant="outlined" color="warning" onClick={handleRetry} disabled={recognizing}>重试任务</Button>}
            <Button
              variant="outlined"
              color="secondary"
              startIcon={<DescriptionIcon />}
              onClick={handleGenerateLog}
              disabled={!result || !selectedImage?.workpoint_id}
              title={!selectedImage?.workpoint_id ? '该影像未归属分部分项，无法生成日报' : '可先生成草稿；正式提交/批准前后端会强制要求人工确认 AI 来源结果'}
            >
              生成日报草稿
            </Button>
          </Box>
        </Box>
        {progress > 0 && <LinearProgress variant="determinate" value={progress} sx={{ mt: 1 }} />}
      </Paper>

      {isMobile ? (
        <Box>
          <Tabs value={mobileStep} onChange={(_, step) => setMobileStep(step)} variant="fullWidth" sx={{ mb: 2, borderBottom: '1px solid #E2E8F0' }}>
            <Tab label={`1. 选影像${images.length ? ` (${images.length})` : ''}`} />
            <Tab label="2. 查看影像" disabled={!selectedImage} />
            <Tab label="3. 校对结果" disabled={!selectedImage} />
          </Tabs>
          {mobileStep === 0 && imageListPanel}
          {mobileStep === 1 && previewPanel}
          {mobileStep === 2 && resultPanel}
        </Box>
      ) : (
        <Grid container spacing={2}>
          <Grid item xs={12} md={2.5}>{imageListPanel}</Grid>
          <Grid item xs={12} md={5.5}>{previewPanel}</Grid>
          <Grid item xs={12} md={4}>{resultPanel}</Grid>
        </Grid>
      )}

      {/* 全局操作反馈（识别/人工复核/生成日报失败时明确提示，避免“点完没结果”） */}
      <Snackbar
        open={snackbar.open}
        autoHideDuration={4000}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}
        onClose={() => setSnackbar((s) => ({ ...s, open: false }))}
      >
        <Alert severity={snackbar.severity} variant="filled" sx={{ width: '100%' }} onClose={() => setSnackbar((s) => ({ ...s, open: false }))}>
          {snackbar.msg}
        </Alert>
      </Snackbar>
    </Box>
  )
}

export default RecognitionWorkbench
