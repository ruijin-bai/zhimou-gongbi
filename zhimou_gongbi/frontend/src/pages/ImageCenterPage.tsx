/** ImageCenterPage — 影像中心 */
import ReturnToContext from '../components/common/ReturnToContext'
import React, { useState, useEffect, useCallback, useRef } from 'react'
import { Box, Alert, Checkbox, LinearProgress, CircularProgress, Button, Typography, Tabs, Tab, Chip, TextField, Paper, Stack } from '@mui/material'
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
import { useUIContext } from '../store/UIContext'
import { workpointsApi } from '../api/workpoints'
import { recognitionApi } from '../api/recognition'
import { useProject } from '../store/ProjectContext'
import { useAuth } from '../hooks/useAuth'
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import type { SiteImage, Workpoint, ImageDetail, UploaderBrief } from '../types'

const ImageCenterPage: React.FC = () => {
  const { currentProject, projectKey } = useProject()
  const { showSnackbar, requestNavigation } = useUIContext()
  const { user, canCreateRecords } = useAuth()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const location = useLocation()
  const requestId = useRef(0)
  const detailRequestId = useRef(0)
  const [imageLoading, setImageLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [batch, setBatch] = useState<{ ids: string[]; date: string; dates: string[]; unknownDateCount: number; workpointId: string } | null>(null)
  const [images, setImages] = useState<SiteImage[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [workpoints, setWorkpoints] = useState<Workpoint[]>([])
  const [uploaders, setUploaders] = useState<UploaderBrief[]>([])
  const [filters, setFilters] = useState<any>({ workpoint_id: params.get('workpoint_id') || undefined,  })
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [selectedImage, setSelectedImage] = useState<ImageDetail | null>(null)
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
  const [batchLoading, setBatchLoading] = useState(false)
  const [pendingMode, setPendingMode] = useState<'all' | 'unassigned' | 'failed'>(params.get('unassigned') === 'true' ? 'unassigned' : 'all')
  const [tab, setTab] = useState<number>(canCreateRecords && params.get('view') === 'upload' ? 0 : 1) // 默认查询；现场采集入口直接进入上传
  const [workflowWorkpointId, setWorkflowWorkpointId] = useState<string>('')

  const loadWorkpoints = useCallback(async () => {
    try { const res = await workpointsApi.list(undefined, currentProject?.id); setWorkpoints(res.data || []) }
    catch { setWorkpoints([]) }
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
    if (pendingMode === 'unassigned') eff.unassigned = true
    if (pendingMode === 'failed') eff.recognition_status = 'failed'
    if (eff.uploader_id === 'me' && user?.id) eff.uploader_id = user.id
    const id = ++requestId.current
    setLoadError('')
    setImageLoading(true)
    try {
      const res = await imagesApi.list({ ...eff, project_id: currentProject?.id, page, page_size: 20 })
      if (id === requestId.current) { setImages(res.data?.items || []); setTotal(res.data?.total || 0) }
    } catch { if (id === requestId.current) setLoadError('影像查询失败，请重试') }
    finally { if (id === requestId.current) setImageLoading(false) }
  }, [filters, page, currentProject?.id, user?.id, pendingMode])

  useEffect(() => { loadWorkpoints() }, [loadWorkpoints])
  useEffect(() => { loadUploaders() }, [loadUploaders])
  useEffect(() => { loadImages() }, [loadImages, projectKey])

  useEffect(() => {
    const focus = params.get('focus') || params.get('image_id')
    if (!focus) return
    let alive = true
    const token = ++detailRequestId.current
    setTab(1); setSelectedImage(null)
    imagesApi.getDetail(focus).then(res => { if (alive && token === detailRequestId.current) { setSelectedImage(res.data); setDrawerOpen(true) } }).catch(() => { if (alive && token === detailRequestId.current) setLoadError('指定影像不存在或当前账号无权查看') })
    return () => { alive = false }
  }, [params, currentProject?.id])

  useEffect(() => () => { requestId.current += 1; detailRequestId.current += 1 }, [])

  const handleImageClick = async (img: SiteImage) => {
    const token = ++detailRequestId.current
    setSelectedImage(null); setDrawerOpen(false)
    try { const res = await imagesApi.getDetail(img.id); if (token === detailRequestId.current) { setSelectedImage(res.data); setDrawerOpen(true) } }
    catch { if (token === detailRequestId.current) showSnackbar('影像详情加载失败，请重试', 'error') }
  }


  const handleUploaderClick = (id: string) => {
    setFilters((f: any) => ({ ...f, uploader_id: id }))
    setPage(1)
    setSelectedIds(new Set())
  }

  const handleDelete = async (img: SiteImage) => {
    try {
      await imagesApi.delete(img.id)
      showSnackbar(`已删除「${img.original_filename}」`, 'success')
      loadImages()
    } catch (e) {
      const msg = (e as any)?.response?.data?.message || (e as any)?.message || '删除失败'
      showSnackbar(msg, 'error')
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
      showSnackbar(
        `批量识别完成：成功 ${ok} 张，失败 ${fail} 张${reasonText ? `。${reasonText}` : ''}`,
        fail > 0 ? 'warning' : 'success',
      )
      setSelectedIds(new Set())
      loadImages()
    } catch (e: any) {
      const msg = e?.response?.data?.message || e?.message || '批量识别失败'
      showSnackbar(msg, 'error')
    } finally {
      setBatchLoading(false)
    }
  }

  const handlePageChange = (p: number) => {
    setPage(p)
    setSelectedIds(new Set())
  }

  const handleWorkflowUploaded = (workpointId: string, ids: string[], date: string, dates: string[], unknownDateCount: number) => {
    setBatch({ workpointId, ids, date, dates, unknownDateCount })
    setWorkflowWorkpointId(workpointId)
    loadImages()
    setTab(1)
    showSnackbar('本批影像已归档，可填写日报或选用 AI 辅助', 'success')
  }

  return (
    <Box>
      <ReturnToContext />
      <PageHeader title="影像证据" subtitle={tab === 0 ? '明确工程归属，上传现场影像，再交接到施工日报' : '按工程分项查找原始影像，核对它在施工日报中的使用情况'}
        action={canCreateRecords && tab !== 0 ? <Button variant="contained" startIcon={<CloudUploadIcon />} onClick={() => setTab(0)}>现场上传</Button> : undefined} />
      {loadError && <Alert severity="error" action={<Button onClick={loadImages}>重试查询</Button>} sx={{ mb: 2 }}>{loadError}</Alert>}
      {batch && <Paper variant="outlined" sx={{ mb: 2, p: 2, borderLeft: '3px solid #1565A0' }}>
        <Stack direction={{ xs: 'column', md: 'row' }} spacing={2} alignItems={{ md: 'center' }}>
          <Box sx={{ flex: 1, minWidth: 0 }}>
            <Typography variant="subtitle2" sx={{ fontWeight: 700 }}>本批影像上传完成 · {batch.ids.length} 张</Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>{batch.unknownDateCount ? `${batch.unknownDateCount} 张拍摄日期未知，请核对本次日报日期。` : batch.dates.length > 1 ? '照片跨多个拍摄日，请核对本次日报日期。' : '已读取拍摄日期，请核对后填写日报。'}</Typography>
          </Box>
          <TextField size="small" type="date" label="本次日报日期" InputLabelProps={{ shrink: true }} value={batch.date} onChange={e => setBatch(value => value ? { ...value, date: e.target.value } : value)} sx={{ width: { xs: '100%', md: 180 } }} />
          <Box><Button variant="contained" disabled={!batch.date} onClick={() => navigate(`/daily-logs/new?workpoint=${batch.workpointId}&date=${batch.date}&images=${batch.ids.join(',')}&project_id=${currentProject?.id || ''}`)}>填写本批日报</Button><Button size="small" disabled={!batch.date} onClick={() => setTab(2)} sx={{ display: 'block', mt: 0.5 }}>选用 AI 辅助</Button></Box>
        </Stack>
      </Paper>}
      {tab === 0 ? <>
        <Button size="small" onClick={() => requestNavigation(() => setTab(1))} sx={{ mb: 1.5 }}>← 返回证据查询</Button>
        <ImageUploader workpoints={workpoints} onUploaded={handleWorkflowUploaded} onError={message => showSnackbar(message, 'error')} />
      </> : <>
        <Tabs value={tab} onChange={(_, value) => setTab(value as number)} sx={{ mb: 2, minHeight: 42, borderBottom: '1px solid #E2E8F0' }}>
          <Tab value={1} icon={<SearchIcon />} iconPosition="start" label="证据查询" />
          {canCreateRecords && <Tab value={2} icon={<AutoAwesomeIcon />} iconPosition="start" label="AI 辅助识别" />}
        </Tabs>
        {tab === 1 && <Paper variant="outlined" sx={{ p: { xs: 1.5, md: 2 } }}>
          <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} justifyContent="space-between" alignItems={{ sm: 'center' }} sx={{ mb: 2 }}>
            <Stack direction="row" spacing={0.75} sx={{ flexWrap: 'wrap', rowGap: 0.75 }}>{[['all', '全部影像'], ['unassigned', '未指定分项'], ['failed', '识别失败']].map(([value, label]) => <Chip key={value} size="small" label={label} variant={pendingMode === value ? 'filled' : 'outlined'} color={pendingMode === value ? 'primary' : 'default'} onClick={() => { setPendingMode(value as typeof pendingMode); setFilters((previous: any) => ({ ...previous, recognition_status: undefined })); setPage(1); setSelectedIds(new Set()) }} />)}</Stack>
            <Typography variant="caption" color="text.secondary">共 {total} 张{imageLoading ? ' · 查询中' : ''}</Typography>
          </Stack>
          <ImageFilterBar uploaders={uploaders} workpoints={workpoints} filters={filters} onFilterChange={value => { if (value.recognition_status !== filters.recognition_status || (value.workpoint_id && value.workpoint_id !== filters.workpoint_id)) setPendingMode('all'); setFilters(value); setPage(1); setSelectedIds(new Set()) }} onReset={() => { setFilters({}); setPendingMode('all'); setPage(1); setSelectedIds(new Set()) }} />
          {selectedIds.size > 0 && <Box sx={{ position: 'sticky', top: 0, zIndex: 2, display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', mb: 2, px: 1.5, py: 1, bgcolor: '#EEF5FB', border: '1px solid #D3E2EF' }}>
            <Checkbox aria-label="选择本页全部影像" checked={images.length > 0 && images.every(image => selectedIds.has(image.id))} indeterminate={images.some(image => selectedIds.has(image.id)) && !images.every(image => selectedIds.has(image.id))} onChange={e => setSelectedIds(e.target.checked ? new Set(images.map(image => image.id)) : new Set())} size="small" />
            <Typography variant="body2" sx={{ fontWeight: 600, flex: 1 }}>已选 {selectedIds.size} 张</Typography>
            <Button size="small" disabled={batchLoading} onClick={() => setSelectedIds(new Set())}>取消选择</Button>
            <Button variant="contained" size="small" disabled={batchLoading} onClick={handleBatchRecognize} startIcon={batchLoading ? <CircularProgress size={14} color="inherit" /> : <ImageSearchIcon />}>{batchLoading ? '识别中…' : '批量识别'}</Button>
            {batchLoading && <LinearProgress sx={{ position: 'absolute', left: 0, right: 0, bottom: 0 }} />}
          </Box>}
          {imageLoading && <LinearProgress sx={{ mb: 1.5 }} />}
          {images.length > 0 ? <ImageGrid images={images} page={page} total={total} onPageChange={handlePageChange} onImageClick={handleImageClick} canDelete={image => canCreateRecords && (user?.role === 'admin' || image.uploaded_by === user?.id)} onDelete={handleDelete} selectedIds={selectedIds} onToggleSelect={canCreateRecords ? toggleSelect : undefined} onToggleSelectGroup={canCreateRecords ? toggleSelectGroup : undefined} onUploaderClick={handleUploaderClick} />
            : !imageLoading && <EmptyState title="暂无匹配影像" description="调整筛选条件，或上传该分项的现场影像" />}
        </Paper>}
        {canCreateRecords && tab === 2 && <RecognitionWorkbench key={batch?.ids.join(',') || workflowWorkpointId} workpointId={workflowWorkpointId || undefined} imageIds={batch?.ids} captureDate={batch?.date} />}
      </>}
      <ImageDrawer open={drawerOpen} image={selectedImage} returnTo={`${location.pathname}${location.search}`} onClose={() => { detailRequestId.current += 1; setDrawerOpen(false) }} />
    </Box>
  )
}

export default ImageCenterPage
