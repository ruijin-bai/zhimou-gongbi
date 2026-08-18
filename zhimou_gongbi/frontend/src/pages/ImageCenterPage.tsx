/** ImageCenterPage — 影像中心 */
import React, { useState, useEffect, useCallback } from 'react'
import { Box, Grid, Snackbar, Alert, Checkbox, LinearProgress, CircularProgress, Button, Typography, Tabs, Tab } from '@mui/material'
import PageHeader from '../components/common/PageHeader'
import ImageFilterBar from '../components/image/ImageFilterBar'
import ImageGrid from '../components/image/ImageGrid'
import ImageUploader from '../components/image/ImageUploader'
import ImageDrawer from '../components/image/ImageDrawer'
import RecognitionWorkbench from '../components/recognition/RecognitionWorkbench'
import ImageSearchIcon from '@mui/icons-material/ImageSearch'
import CloudUploadIcon from '@mui/icons-material/CloudUpload'
import SearchIcon from '@mui/icons-material/Search'
import AutoAwesomeIcon from '@mui/icons-material/AutoAwesome'
import EmptyState from '../components/common/EmptyState'
import { imagesApi } from '../api/images'
import { workpointsApi } from '../api/workpoints'
import { recognitionApi } from '../api/recognition'
import { dailyLogsApi } from '../api/dailyLogs'
import { useProject } from '../store/ProjectContext'
import { useAuthContext } from '../store/AuthContext'
import type { SiteImage, Workpoint, ImageDetail, UploaderBrief } from '../types'
import { useNavigate } from 'react-router-dom'

const ImageCenterPage: React.FC = () => {
  const navigate = useNavigate()
  const { currentProject, projectKey } = useProject()
  const { user } = useAuthContext()
  const isAdmin = user?.role === 'admin'
  const [images, setImages] = useState<SiteImage[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [workpoints, setWorkpoints] = useState<Workpoint[]>([])
  const [uploaders, setUploaders] = useState<UploaderBrief[]>([])
  const [filters, setFilters] = useState<any>({})
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [selectedImage, setSelectedImage] = useState<ImageDetail | null>(null)
  const [snackbar, setSnackbar] = useState<{ open: boolean; msg: string; severity: 'success' | 'error' | 'warning' }>({
    open: false,
    msg: '',
    severity: 'success',
  })
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
  const [batchLoading, setBatchLoading] = useState(false)
  const [tab, setTab] = useState<number>(0) // 默认进入「影像上传」（技术员主操作）
  const [workflowWorkpointId, setWorkflowWorkpointId] = useState<string>('')

  const loadWorkpoints = useCallback(async () => {
    const res = await workpointsApi.list(undefined, currentProject?.id)
    setWorkpoints(res.data || [])
  }, [currentProject?.id])

  const loadUploaders = useCallback(async () => {
    if (!currentProject?.id) return
    try {
      const res = await imagesApi.listUploaders(currentProject.id)
      setUploaders(res.data || [])
    } catch {
      // 忽略（上传人下拉仅显示"全部/我上传的"）
    }
  }, [currentProject?.id])

  const loadImages = useCallback(async () => {
    const eff = { ...filters }
    if (eff.uploader_id === 'me' && user?.id) eff.uploader_id = user.id
    const res = await imagesApi.list({ ...eff, project_id: currentProject?.id, page, page_size: 20 })
    setImages(res.data?.items || [])
    setTotal(res.data?.total || 0)
  }, [filters, page, currentProject?.id, user?.id])

  useEffect(() => { loadWorkpoints() }, [loadWorkpoints])
  useEffect(() => { loadUploaders() }, [loadUploaders])
  useEffect(() => { loadImages() }, [loadImages, projectKey])

  const handleImageClick = async (img: SiteImage) => {
    const res = await imagesApi.getDetail(img.id)
    setSelectedImage(res.data)
    setDrawerOpen(true)
  }

  const handleUploaderClick = (id: string) => {
    setFilters((f: any) => ({ ...f, uploader_id: id }))
    setPage(1)
    setSelectedIds(new Set())
  }

  const handleRecognize = async (imageId: string) => {
    try {
      await recognitionApi.recognize(imageId)
      const res = await imagesApi.getDetail(imageId)
      setSelectedImage(res.data)
      loadImages()
      setSnackbar({ open: true, msg: '识别完成', severity: 'success' })
    } catch (e: any) {
      const msg = e?.response?.data?.message || e?.message || '识别失败'
      setSnackbar({ open: true, msg, severity: 'error' })
    }
  }

  const handleGenerateLog = async (imageId: string) => {
    try {
      const img = images.find((i) => i.id === imageId) || selectedImage
      const today = new Date().toISOString().slice(0, 10)
      const wpId = img?.workpoint_id || undefined
      const res = await dailyLogsApi.createFromRecognition([imageId], wpId, today)
      if (res.data?.id) {
        navigate(`/daily-logs/${res.data.id}`)
      } else {
        setSnackbar({ open: true, msg: '日报已生成', severity: 'success' })
      }
    } catch (e: any) {
      const msg = e?.response?.data?.message || e?.message || '生成日报失败'
      setSnackbar({ open: true, msg, severity: 'error' })
    }
  }

  const handleDelete = async (img: SiteImage) => {
    try {
      await imagesApi.delete(img.id)
      setSnackbar({ open: true, msg: `已删除「${img.original_filename}」`, severity: 'success' })
      loadImages()
    } catch (e) {
      const msg = (e as any)?.response?.data?.message || (e as any)?.message || '删除失败'
      setSnackbar({ open: true, msg, severity: 'error' })
    }
  }

  /* ── 批量选择 + 排队识别 ── */
  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => {
      const n = new Set(prev)
      if (n.has(id)) n.delete(id); else n.add(id)
      return n
    })
  }

  const toggleSelectGroup = (ids: string[], checked: boolean) => {
    setSelectedIds((prev) => {
      const n = new Set(prev)
      if (checked) ids.forEach((i) => n.add(i)); else ids.forEach((i) => n.delete(i))
      return n
    })
  }

  const handleBatchRecognize = async () => {
    if (selectedIds.size === 0) return
    setBatchLoading(true)
    try {
      const ids = [...selectedIds]
      const res = await recognitionApi.recognizeBatch(ids)
      const results = (res.data as any[]) || []
      const ok = results.filter((r) => !r.error).length
      const fail = results.length - ok
      const reasons = results
        .filter((r) => r.error && r.message)
        .map((r) => r.message as string)
      const reasonText = [...new Set(reasons)].slice(0, 2).join('；')
      setSnackbar({
        open: true,
        msg: `批量识别完成：成功 ${ok} 张，失败 ${fail} 张${reasonText ? `。${reasonText}` : ''}`,
        severity: fail > 0 ? 'warning' : 'success',
      })
      setSelectedIds(new Set())
      loadImages()
    } catch (e: any) {
      const msg = e?.response?.data?.message || e?.message || '批量识别失败'
      setSnackbar({ open: true, msg, severity: 'error' })
    } finally {
      setBatchLoading(false)
    }
  }

  const handlePageChange = (p: number) => {
    setPage(p)
    setSelectedIds(new Set())
  }

  const handleWorkflowUploaded = (workpointId: string) => {
    setWorkflowWorkpointId(workpointId)
    loadImages()
    setTab(2)
    setSnackbar({ open: true, msg: '影像已归档，下一步请核对识别结果并生成日报草稿', severity: 'success' })
  }

  return (
    <Box>
      <PageHeader title="影像中心" subtitle={currentProject ? `${currentProject.name} — 现场施工影像采集与管理` : '现场施工影像采集与管理'} />
      <Alert severity="info" sx={{ mb: 1 }}>
        今日闭环：① 选择填报分项并上传影像　② 核对 AI 识别结果　③ 生成日报草稿并补齐统计数据　④ 提交复核
      </Alert>
      <Tabs
        value={tab}
        onChange={(_, v) => setTab(v as number)}
        sx={{
          mb: 1, minHeight: 42, borderBottom: '1px solid #E2E8F0',
          '& .MuiTab-root': { textTransform: 'none', fontWeight: 600, fontSize: '0.9rem', minHeight: 42, color: '#5A6675' },
          '& .Mui-selected': { color: '#1565A0' },
          '& .MuiTabs-indicator': { bgcolor: '#1565A0', height: 3 },
        }}
      >
        <Tab icon={<CloudUploadIcon />} iconPosition="start" label="影像上传" />
        <Tab icon={<SearchIcon />} iconPosition="start" label="影像检索" />
        <Tab icon={<AutoAwesomeIcon />} iconPosition="start" label="影像识别" />
      </Tabs>

      {tab === 0 && (
        <Box sx={{ mt: 3 }}>
          <ImageUploader workpoints={workpoints} onUploaded={handleWorkflowUploaded} onError={(msg) => setSnackbar({ open: true, msg, severity: 'error' })} />
        </Box>
      )}

      {tab === 1 && (
        <Box sx={{ mt: 3 }}>
          <ImageFilterBar uploaders={uploaders} workpoints={workpoints} filters={filters} onFilterChange={(f) => { setFilters(f); setPage(1); setSelectedIds(new Set()) }} onReset={() => { setFilters({}); setPage(1); setSelectedIds(new Set()) }} />
          {selectedIds.size > 0 && (
            <Box sx={{ position: 'relative', display: 'flex', alignItems: 'center', gap: 1.5, mb: 2, px: 2, py: 1.2, bgcolor: '#EAF1FE', border: '1px solid #C6DBFB', borderRadius: '12px' }}>
              <Checkbox
                checked={images.length > 0 && images.every((i) => selectedIds.has(i.id))}
                indeterminate={images.some((i) => selectedIds.has(i.id)) && !images.every((i) => selectedIds.has(i.id))}
                onChange={(e) => setSelectedIds(e.target.checked ? new Set(images.map((i) => i.id)) : new Set())}
                sx={{ p: 0.3, color: '#1565A0', '&.Mui-checked': { color: '#1565A0' } }}
              />
              <Typography sx={{ fontWeight: 700, color: '#1565A0', fontSize: '0.85rem', whiteSpace: 'nowrap' }}>
                已选 {selectedIds.size} 张
              </Typography>
              <Box sx={{ flexGrow: 1 }} />
              <Button size="small" onClick={() => setSelectedIds(new Set(images.map((i) => i.id)))} sx={{ textTransform: 'none', fontWeight: 600, color: '#1565A0', borderRadius: '8px' }}>
                本页全选
              </Button>
              <Button size="small" onClick={() => setSelectedIds(new Set())} sx={{ textTransform: 'none', fontWeight: 600, color: '#5A6675', borderRadius: '8px' }}>
                取消选择
              </Button>
              <Button
                variant="contained"
                size="small"
                disabled={batchLoading}
                onClick={handleBatchRecognize}
                startIcon={batchLoading ? <CircularProgress size={16} color="inherit" /> : <ImageSearchIcon />}
                sx={{ borderRadius: '8px', textTransform: 'none', fontWeight: 700, boxShadow: '0 2px 8px rgba(26,115,232,0.35)' }}
              >
                {batchLoading ? '识别中…' : '批量识别'}
              </Button>
              {batchLoading && (
                <LinearProgress sx={{ position: 'absolute', left: 0, right: 0, bottom: 0, borderBottomLeftRadius: '12px', borderBottomRightRadius: '12px' }} />
              )}
            </Box>
          )}
          {images.length > 0 ? (
            <ImageGrid images={images} page={page} total={total} onPageChange={handlePageChange} onImageClick={handleImageClick} canDelete={true} onDelete={handleDelete} selectedIds={selectedIds} onToggleSelect={toggleSelect} onToggleSelectGroup={toggleSelectGroup} onUploaderClick={handleUploaderClick} />
          ) : (
            <EmptyState title="暂无影像" description="请上传施工影像或调整筛选条件" />
          )}
        </Box>
      )}

      {tab === 2 && (
        <Box sx={{ mt: 2 }}>
          <RecognitionWorkbench workpointId={workflowWorkpointId || undefined} />
        </Box>
      )}
      <ImageDrawer open={drawerOpen} image={selectedImage} onClose={() => setDrawerOpen(false)} onRecognize={handleRecognize} onGenerateLog={handleGenerateLog} />
      <Snackbar
        open={snackbar.open}
        autoHideDuration={3000}
        onClose={() => setSnackbar((s) => ({ ...s, open: false }))}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}
      >
        <Alert
          severity={snackbar.severity}
          variant="filled"
          onClose={() => setSnackbar((s) => ({ ...s, open: false }))}
          sx={{ borderRadius: '10px', fontWeight: 600 }}
        >
          {snackbar.msg}
        </Alert>
      </Snackbar>
    </Box>
  )
}

export default ImageCenterPage
