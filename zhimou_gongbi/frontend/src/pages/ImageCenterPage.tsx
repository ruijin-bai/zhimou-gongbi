/** ImageCenterPage — 影像中心 */
import React, { useState, useEffect, useCallback } from 'react'
import { Box, Grid } from '@mui/material'
import PageHeader from '../components/common/PageHeader'
import ImageFilterBar from '../components/image/ImageFilterBar'
import ImageGrid from '../components/image/ImageGrid'
import ImageUploader from '../components/image/ImageUploader'
import ImageDrawer from '../components/image/ImageDrawer'
import EmptyState from '../components/common/EmptyState'
import { imagesApi } from '../api/images'
import { workpointsApi } from '../api/workpoints'
import { recognitionApi } from '../api/recognition'
import { useProject } from '../store/ProjectContext'
import type { SiteImage, Workpoint, ImageDetail } from '../types'
import { useNavigate } from 'react-router-dom'

const ImageCenterPage: React.FC = () => {
  const navigate = useNavigate()
  const { currentProject, projectKey } = useProject()
  const [images, setImages] = useState<SiteImage[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [workpoints, setWorkpoints] = useState<Workpoint[]>([])
  const [filters, setFilters] = useState<any>({})
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [selectedImage, setSelectedImage] = useState<ImageDetail | null>(null)

  const loadWorkpoints = useCallback(async () => {
    const res = await workpointsApi.list(undefined, currentProject?.id)
    setWorkpoints(res.data || [])
  }, [currentProject?.id])

  const loadImages = useCallback(async () => {
    const res = await imagesApi.list({ ...filters, project_id: currentProject?.id, page, page_size: 20 })
    setImages(res.data?.items || [])
    setTotal(res.data?.total || 0)
  }, [filters, page, currentProject?.id])

  useEffect(() => { loadWorkpoints() }, [loadWorkpoints])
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

  return (
    <Box>
      <PageHeader title="影像中心" subtitle={currentProject ? `${currentProject.name} — 现场施工影像采集与管理` : '现场施工影像采集与管理'} />
      <ImageUploader workpoints={workpoints} onUploaded={loadImages} />
      <Box sx={{ mt: 3 }}>
        <ImageFilterBar workpoints={workpoints} filters={filters} onFilterChange={(f) => { setFilters(f); setPage(1) }} onReset={() => { setFilters({}); setPage(1) }} />
        {images.length > 0 ? (
          <ImageGrid images={images} page={page} total={total} onPageChange={setPage} onImageClick={handleImageClick} />
        ) : (
          <EmptyState title="暂无影像" description="请上传施工影像或调整筛选条件" />
        )}
      </Box>
      <ImageDrawer open={drawerOpen} image={selectedImage} onClose={() => setDrawerOpen(false)} onRecognize={handleRecognize} onGenerateLog={handleGenerateLog} />
    </Box>
  )
}

export default ImageCenterPage
