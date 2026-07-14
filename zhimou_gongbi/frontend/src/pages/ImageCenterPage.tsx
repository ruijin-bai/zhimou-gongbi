/** ImageCenterPage — 影像中心 */
import React, { useState, useEffect, useCallback } from 'react'
import { Box, Grid, Snackbar, Alert } from '@mui/material'
import PageHeader from '../components/common/PageHeader'
import ImageFilterBar from '../components/image/ImageFilterBar'
import ImageGrid from '../components/image/ImageGrid'
import ImageUploader from '../components/image/ImageUploader'
import ImageDrawer from '../components/image/ImageDrawer'
import EmptyState from '../components/common/EmptyState'
import { imagesApi } from '../api/images'
import { workpointsApi } from '../api/workpoints'
import { recognitionApi } from '../api/recognition'
import { usersApi } from '../api/users'
import { useProject } from '../store/ProjectContext'
import { useAuthContext } from '../store/AuthContext'
import type { SiteImage, Workpoint, ImageDetail, User } from '../types'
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
  const [users, setUsers] = useState<User[]>([])
  const [filters, setFilters] = useState<any>({})
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [selectedImage, setSelectedImage] = useState<ImageDetail | null>(null)
  const [snackbar, setSnackbar] = useState<{ open: boolean; msg: string; severity: 'success' | 'error' }>({
    open: false,
    msg: '',
    severity: 'success',
  })

  const loadWorkpoints = useCallback(async () => {
    const res = await workpointsApi.list(undefined, currentProject?.id)
    setWorkpoints(res.data || [])
  }, [currentProject?.id])

  const loadUsers = useCallback(async () => {
    if (!currentProject?.id) return
    try {
      const res = await usersApi.list(1, 200, undefined, currentProject.id)
      setUsers(res.data?.items || [])
    } catch {
      // 非管理员或无权查看用户列表时忽略（上传人下拉仅显示"全部/我上传的"）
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
  useEffect(() => { loadUsers() }, [loadUsers])
  useEffect(() => { loadImages() }, [loadImages, projectKey])

  const handleImageClick = async (img: SiteImage) => {
    const res = await imagesApi.getDetail(img.id)
    setSelectedImage(res.data)
    setDrawerOpen(true)
  }

  const handleRecognize = async (imageId: string) => {
    await recognitionApi.recognize(imageId)
    const res = await imagesApi.getDetail(imageId)
    setSelectedImage(res.data)
    loadImages()
  }

  const handleGenerateLog = (imageId: string) => {
    navigate('/recognition')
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

  return (
    <Box>
      <PageHeader title="影像中心" subtitle={currentProject ? `${currentProject.name} — 现场施工影像采集与管理` : '现场施工影像采集与管理'} />
      <ImageUploader workpoints={workpoints} onUploaded={loadImages} />
      <Box sx={{ mt: 3 }}>
        <ImageFilterBar users={users} workpoints={workpoints} filters={filters} onFilterChange={(f) => { setFilters(f); setPage(1) }} onReset={() => { setFilters({}); setPage(1) }} />
        {images.length > 0 ? (
          <ImageGrid images={images} page={page} total={total} onPageChange={setPage} onImageClick={handleImageClick} canDelete={isAdmin} onDelete={handleDelete} />
        ) : (
          <EmptyState title="暂无影像" description="请上传施工影像或调整筛选条件" />
        )}
      </Box>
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
