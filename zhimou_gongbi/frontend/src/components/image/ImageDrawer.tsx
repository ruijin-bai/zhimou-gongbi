/** ImageDrawer — 大图抽屉 */
import React from 'react'
import { Drawer, Box, Typography, Chip, Button, Divider, IconButton, List, ListItem, ListItemText } from '@mui/material'
import CloseIcon from '@mui/icons-material/Close'
import VisibilityIcon from '@mui/icons-material/Visibility'
import ImageSearchIcon from '@mui/icons-material/ImageSearch'
import DescriptionIcon from '@mui/icons-material/Description'
import type { ImageDetail } from '../../types'
import { getImageApiUrl, getImageObjectUrl } from '../../api/images'
import AuthImage from './AuthImage'
import { RECOGNITION_STATUS_LABELS, RECOGNITION_STATUS_COLORS, CAPTURE_METHOD_LABELS, RECOGNITION_SOURCE_LABELS } from '../../utils/constants'
import { formatDateTime } from '../../utils/dateUtils'

interface Props {
  open: boolean
  image: ImageDetail | null
  onClose: () => void
  onRecognize?: (imageId: string) => void | Promise<void>
  onGenerateLog?: (imageId: string) => void
}

const ImageDrawer: React.FC<Props> = ({ open, image, onClose, onRecognize, onGenerateLog }) => {
  const [recognizing, setRecognizing] = React.useState(false)
  const handleRecognize = async () => {
    if (!image || !onRecognize) return
    setRecognizing(true)
    try {
      await onRecognize(image.id)
    } finally {
      setRecognizing(false)
    }
  }

  // 查看原图：同样走 fetch + Authorization（Blob），不把 token 暴露到 URL 日志
  const handleViewOriginal = async () => {
    if (!image) return
    try {
      const url = await getImageObjectUrl(getImageApiUrl(image.id, 'file'))
      const w = window.open(url, '_blank')
      if (w) {
        // Blob URL 在新标签中可用；延迟回收以免立即失效（权衡：极端情况下新标签未加载完被回收）
        setTimeout(() => URL.revokeObjectURL(url), 60000)
      } else {
        URL.revokeObjectURL(url)
      }
    } catch {
      // 忽略：原图打开失败时静默，不影响抽屉其余功能
    }
  }

  if (!image) return null

  return (
    <Drawer anchor="right" open={open} onClose={onClose} sx={{ '& .MuiDrawer-paper': { width: { xs: '100%', sm: 480 }, bgcolor: '#FFFFFF' } }}>
      <Box sx={{ p: 2, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <Typography variant="h6" sx={{ color: '#1F2933' }}>影像详情</Typography>
        <IconButton onClick={onClose} sx={{ color: '#5A6675' }}><CloseIcon /></IconButton>
      </Box>
      <Divider sx={{ borderColor: '#E2E8F0' }} />
      <Box sx={{ p: 2 }}>
        {/* 大图 */}
        <Box sx={{ width: '100%', height: 300, bgcolor: '#F4F6F9', borderRadius: 1, overflow: 'hidden', mb: 2 }}>
          <AuthImage imageId={image.id} kind="file" alt={image.original_filename || ''} style={{ width: '100%', height: '100%', objectFit: 'contain' }} />
        </Box>

        {/* 状态 */}
        <Box sx={{ display: 'flex', gap: 1, mb: 2 }}>
          <Chip label={RECOGNITION_STATUS_LABELS[image.recognition_status]} size="small"
            sx={{ bgcolor: `${RECOGNITION_STATUS_COLORS[image.recognition_status]}20`, color: RECOGNITION_STATUS_COLORS[image.recognition_status] }} />
          {image.recognition_result && (
            <Chip label={RECOGNITION_SOURCE_LABELS[image.recognition_result.source]} size="small"
              sx={{ bgcolor: '#EEF2F6', color: '#3D83BD' }} />
          )}
        </Box>

        {/* 元数据 */}
        <Typography variant="subtitle2" sx={{ color: '#5A6675', mb: 1 }}>元数据</Typography>
        <List dense>
          <ListItem><ListItemText primary="文件名" secondary={image.original_filename || '-'} secondaryTypographyProps={{ color: '#5A6675' }} /></ListItem>
          <ListItem><ListItemText primary="文件大小" secondary={image.file_size || '-'} secondaryTypographyProps={{ color: '#5A6675' }} /></ListItem>
          <ListItem><ListItemText primary="采集方式" secondary={CAPTURE_METHOD_LABELS[image.capture_method] || image.capture_method} secondaryTypographyProps={{ color: '#5A6675' }} /></ListItem>
          <ListItem><ListItemText primary="拍摄时间" secondary={formatDateTime(image.capture_time)} secondaryTypographyProps={{ color: '#5A6675' }} /></ListItem>
          <ListItem><ListItemText primary="上传时间" secondary={formatDateTime(image.created_at)} secondaryTypographyProps={{ color: '#5A6675' }} /></ListItem>
        </List>

        {/* 识别摘要 */}
        {image.recognition_result && (
          <>
            <Divider sx={{ my: 2, borderColor: '#E2E8F0' }} />
            <Typography variant="subtitle2" sx={{ color: '#5A6675', mb: 1 }}>识别摘要</Typography>
            <List dense>
              <ListItem><ListItemText primary="施工部位" secondary={image.recognition_result.construction_part || '-'} secondaryTypographyProps={{ color: '#1F2933' }} /></ListItem>
              <ListItem><ListItemText primary="工序内容" secondary={image.recognition_result.process || '-'} secondaryTypographyProps={{ color: '#1F2933' }} /></ListItem>
              <ListItem><ListItemText primary="置信度" secondary={`${(image.recognition_result.confidence * 100).toFixed(0)}%`} secondaryTypographyProps={{ color: '#2E7D5B' }} /></ListItem>
            </List>
          </>
        )}

        {/* 操作按钮 */}
        <Divider sx={{ my: 2, borderColor: '#E2E8F0' }} />
        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
          <Button
            variant="contained"
            color="primary"
            startIcon={<ImageSearchIcon />}
            disabled={recognizing}
            onClick={handleRecognize}
          >
            {image.recognition_status === 'recognized' ? '重新识别' : '开始识别'}
          </Button>
          {image.recognition_result && (
            <Button variant="outlined" color="secondary" startIcon={<DescriptionIcon />} onClick={() => onGenerateLog?.(image.id)}>
              生成日报
            </Button>
          )}
          <Button variant="outlined" startIcon={<VisibilityIcon />} onClick={handleViewOriginal}>
            查看原图
          </Button>
        </Box>
      </Box>
    </Drawer>
  )
}

export default ImageDrawer
