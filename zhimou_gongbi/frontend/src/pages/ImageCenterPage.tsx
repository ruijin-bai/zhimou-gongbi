/** ImageCenterPage — 影像中心 */
import ReturnToContext from '../components/common/ReturnToContext'
import PerceptionDemoWorkbench from '../components/image/PerceptionDemoWorkbench'
import React, { useState, useEffect, useCallback, useRef } from 'react'
import { Box, Alert, Checkbox, LinearProgress, CircularProgress, Button, Typography, Tabs, Tab, TextField, Paper, Stack } from '@mui/material'
import './ImageCenterPage.css'
import ImageFilterBar from '../components/image/ImageFilterBar'
import ImageGrid from '../components/image/ImageGrid'
import ImageUploader from '../components/image/ImageUploader'
import ImageDrawer from '../components/image/ImageDrawer'
import RecognitionWorkbench from '../components/recognition/RecognitionWorkbench'
import ImageSearchIcon from '@mui/icons-material/ImageSearch'
import CloudUploadIcon from '@mui/icons-material/CloudUpload'
import AutoAwesomeIcon from '@mui/icons-material/AutoAwesome'
import PhotoLibraryOutlinedIcon from '@mui/icons-material/PhotoLibraryOutlined'
import FolderOffOutlinedIcon from '@mui/icons-material/FolderOffOutlined'
import ErrorOutlineIcon from '@mui/icons-material/ErrorOutline'
import RefreshIcon from '@mui/icons-material/Refresh'
import FactCheckOutlinedIcon from '@mui/icons-material/FactCheckOutlined'
import EmptyState from '../components/common/EmptyState'
import { imagesApi } from '../api/images'
import { useUIContext } from '../store/UIContext'
import { workpointsApi } from '../api/workpoints'
import { recognitionApi } from '../api/recognition'
import { useProject } from '../store/ProjectContext'
import { useAuth } from '../hooks/useAuth'
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import type { SiteImage, Workpoint, ImageDetail, UploaderBrief } from '../types'

const RealImageCenterPage: React.FC = () => {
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
  const [pendingMode, setPendingMode] = useState<'all' | 'unassigned' | 'failed' | 'pending' | 'recognized'>(params.get('unassigned') === 'true' ? 'unassigned' : 'all')
  const [tab, setTab] = useState<number>(canCreateRecords && params.get('view') === 'upload' ? 0 : 1) // 默认查询；现场采集入口直接进入上传
  const [workflowWorkpointId, setWorkflowWorkpointId] = useState<string>('')
  const [observationImage, setObservationImage] = useState<SiteImage | null>(null)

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
    if (pendingMode === 'pending' || pendingMode === 'recognized') eff.recognition_status = pendingMode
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
    detailRequestId.current += 1
    setSelectedIds(new Set()); setSelectedImage(null); setDrawerOpen(false)
    setBatch(null); setObservationImage(null); setWorkflowWorkpointId(''); setPage(1)
  }, [currentProject?.id])
  useEffect(() => {
    const refresh = () => { if (document.visibilityState === 'visible') void loadImages() }
    window.addEventListener('focus', refresh)
    document.addEventListener('visibilitychange', refresh)
    return () => { window.removeEventListener('focus', refresh); document.removeEventListener('visibilitychange', refresh) }
  }, [loadImages])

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
      const failedIds = new Set<string>(results.filter(r => r.error && ids.includes(r.image_id)).map(r => r.image_id))
      setSelectedIds(fail ? failedIds.size ? failedIds : new Set(ids) : new Set())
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
    setObservationImage(null)
    loadImages()
    setTab(1)
    showSnackbar('本批影像已归档，可填写日报或选用 AI 辅助', 'success')
  }

  return (
    <Box className="site-perception">
      <ReturnToContext />
      <header className="sp-heading">
        <div><h1>现场感知</h1><p>汇集现场采集资料，核对施工事实，为施工日报提供可追溯依据。</p></div>
        {canCreateRecords && tab !== 0 && <Button variant="contained" startIcon={<CloudUploadIcon />} onClick={() => setTab(0)}>上传现场影像</Button>}
      </header>
      <nav className="sp-navigation" aria-label="现场资料工作区">
        <Tabs value={tab} onChange={(_, value) => requestNavigation(() => setTab(value as number))}>
          <Tab value={1} icon={<PhotoLibraryOutlinedIcon />} iconPosition="start" label="现场影像" />
          {canCreateRecords && <Tab value={0} icon={<CloudUploadIcon />} iconPosition="start" label="采集上传" />}
          {canCreateRecords && <Tab value={2} icon={<AutoAwesomeIcon />} iconPosition="start" label="AI 观察" />}
        </Tabs>
        <span className="sp-project">{currentProject?.name || '未选择项目'}</span>
      </nav>
      <div className="sp-role-guide"><span>{canCreateRecords ? '从这里开始：上传影像 → 核对分项与事实 → 交接施工日报。AI 观察可按需使用。' : '从这里开始：查找影像 → 查看采集来源 → 回查日报引用。当前账号为只读浏览。'}</span><details><summary>手机资料到哪里？</summary><p>手机端上传成功的照片、视频会进入对应项目的影像库。离线待传文件仍在手机队列中；重新打开本页可刷新查看。语音、文字、图纸与报验文件按各自业务入口管理。</p></details></div>
      <div className="sp-workflow" aria-label="资料处理流程">
        <div><CloudUploadIcon/><span><strong>采集与归档</strong><small>保留原图，明确施工分项</small></span></div>
        <div><ImageSearchIcon/><span><strong>AI 辅助观察</strong><small>提取影像线索，保留来源</small></span></div>
        <div><FactCheckOutlinedIcon/><span><strong>人工核对成稿</strong><small>核对事实后，填写施工日报</small></span></div>
      </div>
      {loadError && <Alert severity="error" action={<Button onClick={loadImages}>重试查询</Button>} sx={{ mb: 2 }}>{loadError}</Alert>}
      {batch && <Paper variant="outlined" sx={{ mb: 2, p: 2, bgcolor: '#eff9f7' }}>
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
        {tab === 1 && <div className="sp-workspace">
          <aside className="sp-rail" aria-label="影像处理筛选">
            <h2>资料视图</h2>
            {([
              ['all', '全部影像', '浏览当前项目现场资料', <PhotoLibraryOutlinedIcon/>],
              ['unassigned', '未指定分项', '先明确影像的工程归属', <FolderOffOutlinedIcon/>],
              ['failed', '识别失败', '查看失败记录与原始影像', <ErrorOutlineIcon/>],
              ['pending', '待识别', '按需选择影像，辅助提取线索', <ImageSearchIcon/>],
              ['recognized', '已识别', '打开观察，核对字段与引用', <FactCheckOutlinedIcon/>],
            ] as const).map(([value, label, description, icon]) => <button type="button" key={value} aria-pressed={pendingMode === value} className={pendingMode === value ? 'sp-view is-active' : 'sp-view'} onClick={() => { setPendingMode(value); setFilters((previous: any) => ({ ...previous, recognition_status: undefined })); setPage(1); setSelectedIds(new Set()) }}>{icon}<span><strong>{label}</strong><small>{description}</small></span></button>)}
            <div className="sp-note"><FactCheckOutlinedIcon/><h3>影像是依据，观察待核对</h3><p>AI 识别结果需要人工确认。工程量、人员与机械投入，以核对后的施工记录为准。</p></div>
          </aside>
          <Paper className="sp-library" variant="outlined">
          <div className="sp-library-heading"><div><h2>{pendingMode === 'unassigned' ? '待归属影像' : pendingMode === 'failed' ? '识别失败影像' : pendingMode === 'pending' ? '待识别影像' : pendingMode === 'recognized' ? '已识别影像' : '现场影像库'}</h2><p>{pendingMode === 'unassigned' ? '打开影像，核对工程归属后交接日报' : pendingMode === 'failed' ? '查看失败原因，按需重新识别或直接人工记录' : pendingMode === 'recognized' ? '识别成功不代表人工确认；请打开详情核对观察字段' : '按上传日期整理 · 点击影像查看原件与日报引用'}</p></div><Button size="small" startIcon={<RefreshIcon/>} disabled={imageLoading} onClick={loadImages}>刷新</Button></div>
          <div className="sp-filters">
          <ImageFilterBar uploaders={uploaders} workpoints={workpoints} filters={filters} onFilterChange={value => { if (value.recognition_status !== filters.recognition_status || (value.workpoint_id && value.workpoint_id !== filters.workpoint_id)) setPendingMode('all'); setFilters(value); setPage(1); setSelectedIds(new Set()) }} onReset={() => { setFilters({}); setPendingMode('all'); setPage(1); setSelectedIds(new Set()) }} />
          </div>
          <div className="sp-result-line" role="status"><span>{imageLoading ? '正在查询影像…' : loadError ? '查询未完成' : `筛选结果 ${total} 张`}</span><span>{canCreateRecords ? '勾选影像可批量识别' : '当前为只读浏览'}</span></div>
          <div className="sp-gallery">
          {selectedIds.size > 0 && <Box sx={{ position: 'sticky', top: 0, zIndex: 2, display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', mb: 2, px: 1.5, py: 1, bgcolor: '#EEF5FB', border: '1px solid #D3E2EF' }}>
            <Checkbox aria-label="选择本页全部影像" checked={images.length > 0 && images.every(image => selectedIds.has(image.id))} indeterminate={images.some(image => selectedIds.has(image.id)) && !images.every(image => selectedIds.has(image.id))} onChange={e => setSelectedIds(e.target.checked ? new Set(images.map(image => image.id)) : new Set())} size="small" />
            <Typography variant="body2" sx={{ fontWeight: 600, flex: 1 }}>已选 {selectedIds.size} 张<Typography component="span" variant="caption" sx={{ display: 'block', fontWeight: 400 }}>仅当前页；识别后仍需人工核对，失败项保留选择</Typography></Typography>
            <Button size="small" disabled={batchLoading} onClick={() => setSelectedIds(new Set())}>取消选择</Button>
            <Button variant="contained" size="small" disabled={batchLoading} onClick={handleBatchRecognize} startIcon={batchLoading ? <CircularProgress size={14} color="inherit" /> : <ImageSearchIcon />}>{batchLoading ? '识别中…' : '批量识别'}</Button>
            {batchLoading && <LinearProgress sx={{ position: 'absolute', left: 0, right: 0, bottom: 0 }} />}
          </Box>}
          {imageLoading && <LinearProgress sx={{ mb: 1.5 }} />}
          {images.length > 0 ? <ImageGrid images={images} page={page} total={total} onPageChange={handlePageChange} onImageClick={handleImageClick} canDelete={image => canCreateRecords && (user?.role === 'admin' || image.uploaded_by === user?.id)} onDelete={handleDelete} selectedIds={selectedIds} onToggleSelect={canCreateRecords ? toggleSelect : undefined} onToggleSelectGroup={canCreateRecords ? toggleSelectGroup : undefined} onUploaderClick={handleUploaderClick} />
            : !imageLoading && !loadError && <div className="sp-empty"><EmptyState title="暂无匹配影像" description="调整筛选条件，或上传该分项的现场影像" />{canCreateRecords && <Button variant="outlined" startIcon={<CloudUploadIcon/>} onClick={() => setTab(0)}>上传现场影像</Button>}</div>}
          </div>
        </Paper></div>}
        {canCreateRecords && tab === 2 && <RecognitionWorkbench key={observationImage?.id || batch?.ids.join(',') || workflowWorkpointId} workpointId={observationImage?.workpoint_id || workflowWorkpointId || undefined} imageIds={observationImage ? [observationImage.id] : batch?.ids} captureDate={observationImage ? observationImage.capture_time?.slice(0, 10) : batch?.date} />}
      </>}
      <ImageDrawer open={drawerOpen} image={selectedImage} returnTo={`${location.pathname}${location.search}`} onObserve={canCreateRecords ? () => { setObservationImage(selectedImage); setDrawerOpen(false); setTab(2) } : undefined} previousImage={images[images.findIndex(image => image.id === selectedImage?.id) - 1]} nextImage={selectedImage && images.some(image => image.id === selectedImage.id) ? images[images.findIndex(image => image.id === selectedImage.id) + 1] : undefined} onNavigateImage={handleImageClick} onClose={() => { detailRequestId.current += 1; setDrawerOpen(false) }} />
    </Box>
  )
}

const ImageCenterPage: React.FC = () => {
  const { currentProject } = useProject()
  const [params, setParams] = useSearchParams()
  const { requestNavigation } = useUIContext()
  const real = params.get('mode') === 'real' || ['focus', 'image_id', 'workpoint_id', 'unassigned', 'source_entry_id'].some(key => params.has(key)) || params.get('view') === 'upload'
  return real ? <><Button size="small" sx={{ mb: 1 }} onClick={() => requestNavigation(() => setParams({ mode: 'demo' }))}>返回模拟展示</Button><RealImageCenterPage /></> : <PerceptionDemoWorkbench key={currentProject?.id || 'preview'} onOpenReal={() => requestNavigation(() => setParams({ mode: 'real' }))} />
}
export default ImageCenterPage
