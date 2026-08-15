/**
 * RecognitionWorkbench — 三栏工作台（核心演示页）
 * 左栏：影像列表 / 中栏：大图+标注 / 右栏：识别结果卡片
 */
import React, { useState, useEffect, useCallback } from 'react'
import { Box, Typography, Button, LinearProgress, Chip, Grid, List, ListItemButton, ListItemText, ListItemIcon, Paper, FormControl, InputLabel, Select, MenuItem, Snackbar, Alert } from '@mui/material'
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
import type { SiteImage, RecognitionResult, AIStatus, Workpoint } from '../../types'
import ScanAnimation from './ScanAnimation'
import DetectionOverlay, { type DetectionBox } from './DetectionOverlay'
import ResultCard from './ResultCard'
import { RECOGNITION_STATUS_LABELS, RECOGNITION_STATUS_COLORS, RECOGNITION_ELEMENTS } from '../../utils/constants'

/** 是否为短视频/航拍视频文件（识别走抽帧聚合管线） */
const isVideoFile = (img: SiteImage | null): boolean => {
  const ft = (img?.file_type || '').toLowerCase()
  return ft === 'mp4' || ft === 'mov' || /\.(mp4|mov)$/i.test(img?.original_filename || '')
}

/**
 * 将识别结果的 7 类要素映射为照片上的标注框（示意布局，非目标检测 bbox）。
 * 位置为固定交错排布，标签使用模型实际抽取的内容 —— 用于可视化"AI 从照片中抽取了哪些要素"。
 */
const DETECT_COLORS = ['#1565A0', '#E07B39', '#2E7D5B', '#8E44AD', '#C0392B', '#E0A100', '#1ABC9C']
function buildDetectionBoxes(result: RecognitionResult | null): DetectionBox[] {
  if (!result) return []
  const boxes: DetectionBox[] = []
  let idx = 0
  for (const el of RECOGNITION_ELEMENTS) {
    const key = el.key as keyof RecognitionResult
    const value = result[key]
    if (!value || typeof value !== 'string' || !value.trim()) continue
    const col = idx % 2
    const row = Math.floor(idx / 2)
    boxes.push({
      x: col === 0 ? 0.03 : 0.52,
      y: 0.06 + row * 0.26,
      width: 0.45,
      height: 0.2,
      label: `${el.label}·${value.slice(0, 10)}${value.length > 10 ? '…' : ''}`,
      color: DETECT_COLORS[idx % DETECT_COLORS.length],
    })
    idx += 1
  }
  return boxes
}

interface Props {
  /** 可选：外部预选工点（嵌入场景一般留空，由内部加载工点列表） */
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
  const [aiStatus, setAiStatus] = useState<AIStatus | null>(null)
  const [scanning, setScanning] = useState(false)
  const [progress, setProgress] = useState(0)
  const [recognizing, setRecognizing] = useState(false)
  const [snackbar, setSnackbar] = useState<{ open: boolean; msg: string; severity: 'success' | 'error' | 'warning' }>({ open: false, msg: '', severity: 'success' })

  // 加载工点列表（仅用于识别工作台的工点筛选下拉）
  useEffect(() => {
    if (!currentProject?.id) return
    workpointsApi.list(undefined, currentProject.id).then((res) => {
      setWorkpoints(res.data || [])
    }).catch(() => setWorkpoints([]))
  }, [currentProject?.id, projectKey])

  // 加载影像列表（始终按项目过滤；仅在选定工点时按工点过滤）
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
    }
  }, [workpointId, currentProject?.id])

  // 加载 AI 状态
  const loadStatus = useCallback(async () => {
    const res = await recognitionApi.getStatus()
    setAiStatus(res.data)
  }, [])

  // 加载识别结果
  const loadResult = async (imageId: string) => {
    try {
      const res = await recognitionApi.getResult(imageId)
      setResult(res.data)
    } catch {
      setResult(null)
    }
  }

  useEffect(() => { loadImages(); loadStatus() }, [loadImages, loadStatus])

  // 选中影像
  const handleSelectImage = (img: SiteImage) => {
    setSelectedImage(img)
    loadResult(img.id)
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
      setProgress(100)
      setSnackbar({ open: true, msg: '识别完成', severity: 'success' })
      // 刷新影像列表状态
      loadImages()
    } catch (err: any) {
      console.error('识别失败:', err)
      const msg = err?.message || '识别失败，请检查 AI 模型配置'
      setSnackbar({ open: true, msg, severity: 'error' })
    } finally {
      clearInterval(timer)
      setScanning(false)
      setRecognizing(false)
      setTimeout(() => setProgress(0), 500)
    }
  }

  // 生成日报
  const handleGenerateLog = async () => {
    if (!selectedImage || !result) return
    if (!selectedImage.workpoint_id) {
      setSnackbar({ open: true, msg: '该影像未归属工点，请先在影像中心给影像选择工点', severity: 'warning' })
      return
    }
    try {
      const today = new Date().toISOString().slice(0, 10)
      const wpId = selectedImage.workpoint_id
      const res = await dailyLogsApi.createFromRecognition([selectedImage.id], wpId, today)
      if (res.data?.id) {
        navigate(`/daily-logs/${res.data.id}`)
      }
    } catch (err: any) {
      console.error('生成日报失败:', err)
      const msg = err?.message || '生成日报失败'
      setSnackbar({ open: true, msg, severity: 'error' })
    }
  }

  return (
    <Box>
      {/* 顶部工具栏 */}
      <Paper sx={{ p: 2, mb: 2, bgcolor: '#FFFFFF' }}>
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1, gap: 2, flexWrap: 'wrap' }}>
          <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap' }}>
            <FormControl size="small" sx={{ minWidth: 180 }}>
              <InputLabel>识别工点</InputLabel>
              <Select
                value={workpointId}
                onChange={(e) => setWorkpointId(e.target.value)}
                label="识别工点"
              >
                <MenuItem value="">全部工点</MenuItem>
                {workpoints.map((wp) => (
                  <MenuItem key={wp.id} value={wp.id}>{wp.name}</MenuItem>
                ))}
              </Select>
            </FormControl>
            {aiStatus && (
              <>
                <Chip
                  label={`供应商: ${aiStatus.provider}`}
                  size="small"
                  sx={{ bgcolor: '#EEF2F6', color: '#3D83BD' }}
                />
                <Chip
                  label={`模式: ${aiStatus.mode === 'real' ? '真实调用' : '规则引擎降级'}`}
                  size="small"
                  sx={{ bgcolor: aiStatus.mode === 'real' ? 'rgba(46,125,91,0.12)' : 'rgba(224,123,57,0.12)', color: aiStatus.mode === 'real' ? '#2E7D5B' : '#E07B39' }}
                />
              </>
            )}
          </Box>
          <Box sx={{ display: 'flex', gap: 1 }}>
            <Button variant="contained" color="primary" startIcon={<ImageSearchIcon />} onClick={handleRecognize} disabled={recognizing || !selectedImage}>
              {recognizing ? '识别中...' : '开始识别'}
            </Button>
            <Button variant="outlined" color="secondary" startIcon={<DescriptionIcon />} onClick={handleGenerateLog} disabled={!result || !selectedImage?.workpoint_id} title={!selectedImage?.workpoint_id ? '该影像未归属工点，无法生成日报' : undefined}>
              生成日报草稿
            </Button>
          </Box>
        </Box>
        {progress > 0 && <LinearProgress variant="determinate" value={progress} sx={{ mt: 1 }} />}
      </Paper>

      {/* 三栏布局 */}
      <Grid container spacing={2}>
        {/* 左栏：影像列表 */}
        <Grid item xs={2.5}>
          <Paper sx={{ bgcolor: '#FFFFFF', height: 'calc(100vh - 220px)', overflow: 'auto' }}>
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
            </List>
          </Paper>
        </Grid>

        {/* 中栏：大图 */}
        <Grid item xs={5.5}>
          <Paper sx={{ bgcolor: '#F4F6F9', height: 'calc(100vh - 220px)', position: 'relative', overflow: 'hidden', borderRadius: 1 }}>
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
                {/* AI 要素识别标注：识别完成后在画面/照片上标出抽取到的要素 */}
                <DetectionOverlay boxes={buildDetectionBoxes(result)} visible={!!result && !scanning && !isVideoFile(selectedImage)} />
                <Box sx={{ position: 'absolute', top: 8, right: 8, display: 'flex', gap: 1, zIndex: 2 }}>
                  {isVideoFile(selectedImage) && (
                    <Chip
                      label="短视频 · 抽帧识别"
                      size="small"
                      sx={{ bgcolor: 'rgba(224,123,57,0.9)', color: '#FFFFFF', fontSize: 11, fontWeight: 600 }}
                    />
                  )}
                  {result && !scanning && (
                    <Chip
                      label={`AI 识别要素标注 · ${(result.original_elements as any)?.is_demo ? '演示' : '模型'}`}
                      size="small"
                      sx={{ bgcolor: 'rgba(21,101,160,0.9)', color: '#FFFFFF', fontSize: 11, fontWeight: 600 }}
                    />
                  )}
                </Box>
                <Box sx={{ position: 'absolute', bottom: 0, left: 0, right: 0, p: 1, bgcolor: 'rgba(244,246,249,0.85)' }}>
                  <Typography variant="caption" sx={{ color: '#5A6675' }}>
                    {selectedImage.original_filename} | {RECOGNITION_STATUS_LABELS[selectedImage.recognition_status]}
                  </Typography>
                </Box>
              </>
            ) : (
              <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%' }}>
                <ImageIcon sx={{ fontSize: 64, color: '#CBD5E1' }} />
              </Box>
            )}
          </Paper>
        </Grid>

        {/* 右栏：识别结果 */}
        <Grid item xs={4}>
          <Box sx={{ height: 'calc(100vh - 220px)', overflow: 'auto' }}>
            <ResultCard result={result} onSave={(data) => {
              if (result) {
                recognitionApi.updateResult(result.id, data).then(() => loadResult(selectedImage!.id))
              }
            }} />
          </Box>
        </Grid>
      </Grid>

      {/* 全局操作反馈（识别/生成日报失败时明确提示，避免"点完没结果"） */}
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
