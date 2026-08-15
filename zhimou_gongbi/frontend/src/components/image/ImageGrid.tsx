/** ImageGrid — 美化版缩略图网格：圆角卡片、阴影悬浮、状态角标、加载态、管理员删除 */
import React, { useState } from 'react'
import {
  Box,
  Grid,
  Card,
  CardMedia,
  CardActionArea,
  Chip,
  Typography,
  Pagination,
  Skeleton,
  Tooltip,
  IconButton,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogContentText,
  DialogActions,
  Button,
  Accordion,
  AccordionSummary,
  AccordionDetails,
  Checkbox,
} from '@mui/material'
import ImageOutlinedIcon from '@mui/icons-material/ImageOutlined'
import BrokenImageIcon from '@mui/icons-material/BrokenImage'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import CalendarTodayIcon from '@mui/icons-material/CalendarToday'
import PhotoLibraryIcon from '@mui/icons-material/PhotoLibrary'
import PlayArrowIcon from '@mui/icons-material/PlayArrow'
import type { SiteImage } from '../../types'
import { RECOGNITION_STATUS_LABELS, RECOGNITION_STATUS_COLORS } from '../../utils/constants'
import AuthImage from './AuthImage'

interface Props {
  images: SiteImage[]
  page: number
  total: number
  onPageChange: (page: number) => void
  onImageClick?: (image: SiteImage) => void
  /** 仅管理员可见删除按钮 */
  canDelete?: boolean
  /** 确认删除后回调（由父组件执行 API + 刷新） */
  onDelete?: (image: SiteImage) => void
  /** 多选：已选 id 集合 */
  selectedIds?: Set<string>
  /** 切换单张选中 */
  onToggleSelect?: (id: string) => void
  /** 切换整组（某日期）选中 */
  onToggleSelectGroup?: (ids: string[], checked: boolean) => void
  /** 点击卡片底部"上传人"信息筛选 */
  onUploaderClick?: (id: string) => void
}

/* ── 文件名截断 + 扩展名高亮 ── */
function FileName({ name }: { name: string }) {
  const truncated = name.length > 28 ? name.slice(0, 25) + '…' + name.slice(name.lastIndexOf('.')) : name
  return (
    <Tooltip title={name} arrow placement="bottom">
      <Typography
        variant="caption"
        sx={{
          color: '#5A6675',
          fontWeight: 500,
          letterSpacing: '-0.01em',
          overflow: 'hidden',
          textOverflow: 'ellipsis',
          whiteSpace: 'nowrap',
          lineHeight: 1.4,
        }}
      >
        {truncated}
      </Typography>
    </Tooltip>
  )
}

/* ── 单张图片卡片 ── */
function ImageCard({
  img,
  onClick,
  canDelete,
  onDeleteClick,
  selected,
  onToggleSelect,
  onUploaderClick,
}: {
  img: SiteImage
  onClick?: () => void
  canDelete?: boolean
  onDeleteClick?: (img: SiteImage) => void
  selected?: boolean
  onToggleSelect?: () => void
  onUploaderClick?: (id: string) => void
}) {
  const [loaded, setLoaded] = useState(false)
  const [error, setError] = useState(false)

  const status = img.recognition_status || 'pending'
  const statusLabel = RECOGNITION_STATUS_LABELS[status] || '待识别'
  const statusColor = RECOGNITION_STATUS_COLORS[status] || '#5A6675'

  /* 兼容 MIME type("image/jpeg") 和 纯扩展名("jpg"/"png") */
  const ft = (img.file_type || '').toLowerCase()
  const isImageType = ft.startsWith('image/') ||
                       ['jpg','jpeg','png','gif','webp','bmp','svg','heic','heif','avif'].includes(ft.replace('image/', '')) ||
                       /\.(jpe?g|png|gif|webp|bmp|svg|heic|avif)$/i.test(img.original_filename || '')
  const isVideoType = ft === 'mp4' || ft === 'mov' || /\.(mp4|mov)$/i.test(img.original_filename || '')

  return (
    <Card
      sx={{
        position: 'relative',
        borderRadius: '12px',
        overflow: 'hidden',
        border: selected ? '1px solid #1565A0' : '1px solid #E8ECF0',
        boxShadow: selected
          ? '0 0 0 2px rgba(26,115,232,0.35), 0 1px 3px rgba(0,0,0,0.06)'
          : '0 1px 3px rgba(0,0,0,0.06)',
        transition: 'all 0.25s cubic-bezier(0.4, 0, 0.2, 1)',
        '&:hover': {
          boxShadow: '0 8px 24px rgba(0,0,0,0.12)',
          transform: 'translateY(-2px)',
          borderColor: '#C9D1DB',
          '& .hover-overlay': { opacity: 1 },
          '& .delete-btn': { opacity: 1, pointerEvents: 'auto' },
        },
        cursor: 'pointer',
        bgcolor: '#fff',
      }}
      onClick={onClick}
    >
      <CardActionArea disableRipple sx={{ height: '100%' }}>
        {/* ── 图片区域 ── */}
        <Box
          sx={{
            position: 'relative',
            width: '100%',
            height: 160,
            bgcolor: '#F4F6F9',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            overflow: 'hidden',
          }}
        >
          {/* 加载骨架屏 */}
          {!loaded && !error && (
            <Skeleton
              variant="rectangular"
              sx={{ position: 'absolute', inset: 0, transform: 'scale(1)' }}
              animation="wave"
            />
          )}

          {/* 实际图片 / 视频首帧缩略图 */}
          {(isImageType || isVideoType) && (
            <AuthImage
              imageId={img.id}
              kind="thumbnail"
              alt={img.original_filename || ''}
              onLoad={() => setLoaded(true)}
              onError={() => { setError(true); setLoaded(true) }}
              style={{
                display: loaded ? 'block' : 'none',
                width: '100%',
                height: '100%',
                objectFit: 'cover',
              }}
            />
          )}

          {/* 视频播放角标 */}
          {isVideoType && (
            <Box
              sx={{
                position: 'absolute',
                top: '50%',
                left: '50%',
                transform: 'translate(-50%, -50%)',
                width: 44,
                height: 44,
                borderRadius: '50%',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                bgcolor: 'rgba(0,0,0,0.55)',
                backdropFilter: 'blur(4px)',
                border: '2px solid rgba(255,255,255,0.85)',
                color: '#fff',
                zIndex: 3,
                pointerEvents: 'none',
              }}
            >
              <PlayArrowIcon sx={{ fontSize: 26 }} />
            </Box>
          )}

          {/* 图片加载失败 / 非图片非视频类型 → 占位图标 */}
          {(error || (!isImageType && !isVideoType)) && (
            <Box
              sx={{
                display: (error || (!isImageType && !isVideoType)) && (loaded || (!isImageType && !isVideoType)) ? 'flex' : 'none',
                flexDirection: 'column',
                alignItems: 'center',
                gap: 0.8,
                color: '#B0BAC6',
              }}
            >
              {error ? (
                <BrokenImageIcon sx={{ fontSize: 36, opacity: 0.6 }} />
              ) : (
                <ImageOutlinedIcon sx={{ fontSize: 36, opacity: 0.5 }} />
              )}
              <Typography variant="caption" sx={{ color: '#9AA3B0', fontSize: '0.68rem' }}>
                {error ? '加载失败' : (ft.replace('image/', '').toUpperCase() || 'FILE')}
              </Typography>
            </Box>
          )}

          {/* hover 暗色遮罩（点击提示） */}
          <Box
            className="hover-overlay"
            sx={{
              position: 'absolute',
              inset: 0,
              bgcolor: 'rgba(0,0,0,0.04)',
              opacity: 0,
              transition: 'opacity 0.25s ease',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
            }}
          />

          {/* ── 右上角多选 checkbox ── */}
          {onToggleSelect && (
            <Checkbox
              checked={!!selected}
              onClick={(e) => e.stopPropagation()}
              onChange={() => onToggleSelect()}
              size="small"
              sx={{
                position: 'absolute',
                top: 6,
                right: 6,
                zIndex: 6,
                p: 0.3,
                color: '#fff',
                '&.Mui-checked': { color: '#fff' },
                bgcolor: selected ? 'rgba(26,115,232,0.95)' : 'rgba(0,0,0,0.4)',
                borderRadius: '6px',
                '&:hover': { bgcolor: selected ? '#1565A0' : 'rgba(0,0,0,0.55)' },
              }}
              icon={
                <Box
                  sx={{
                    width: 16,
                    height: 16,
                    borderRadius: '4px',
                    border: '2px solid #fff',
                    boxSizing: 'border-box',
                  }}
                />
              }
            />
          )}

          {/* ── 右下角状态角标 ── */}
          <Chip
            label={statusLabel}
            size="small"
            sx={{
              position: 'absolute',
              bottom: 8,
              right: 8,
              bgcolor: `${statusColor}14`,
              color: statusColor,
              fontWeight: 700,
              fontSize: '0.68rem',
              letterSpacing: '0.03em',
              border: `1px solid ${statusColor}30`,
              backdropFilter: 'blur(8px)',
              '.MuiChip-label': { px: 1 },
              zIndex: 2,
              textTransform: 'none',
            }}
          />

          {/* ── 左上角删除按钮（仅管理员，hover 显示） ── */}
          {canDelete && (
            <IconButton
              className="delete-btn"
              size="small"
              aria-label="删除影像"
              onClick={(e) => {
                e.stopPropagation()
                onDeleteClick?.(img)
              }}
              sx={{
                position: 'absolute',
                top: 8,
                left: 8,
                zIndex: 3,
                width: 30,
                height: 30,
                color: '#fff',
                bgcolor: 'rgba(211,47,47,0.92)',
                opacity: 0,
                pointerEvents: 'none',
                transition: 'all 0.2s ease',
                backdropFilter: 'blur(4px)',
                '&:hover': {
                  bgcolor: '#d32f2f',
                  transform: 'scale(1.08)',
                },
              }}
            >
              <DeleteOutlineIcon sx={{ fontSize: 17 }} />
            </IconButton>
          )}
        </Box>

        {/* ── 底部信息栏 ── */}
        <Box
          sx={{
            px: 1.5,
            py: 1.2,
            borderTop: '1px solid #F0F2F5',
            display: 'flex',
            alignItems: 'center',
            gap: 0.8,
            minHeight: 40,
          }}
        >
          {/* 小文件类型圆点 */}
          <Box
            sx={{
              width: 7,
              height: 7,
              borderRadius: '50%',
              bgcolor: isImageType ? '#3D83BD' : '#8E95A1',
              flexShrink: 0,
              mt: 0.15,
            }}
          />
          <FileName name={img.original_filename || '未命名'} />
          <Chip
            size="small"
            label={`上传：${img.uploader_name || '未知'}`}
            onClick={(e) => { e.stopPropagation(); onUploaderClick?.(img.uploaded_by) }}
            sx={{ ml: 0.5, height: 20, fontSize: '0.66rem', fontWeight: 600, color: '#3D83BD', bgcolor: '#EBF3FA', cursor: 'pointer', '&:hover': { bgcolor: '#DCEBF8' }, '.MuiChip-label': { px: 0.8 } }}
          />
        </Box>
      </CardActionArea>
    </Card>
  )
}

/* ── 按日期分组 ── */
function groupByDate(images: SiteImage[]): Map<string, SiteImage[]> {
  const map = new Map<string, SiteImage[]>()
  for (const img of images) {
    const d = (img.created_at || '').slice(0, 10) // YYYY-MM-DD
    if (!map.has(d)) map.set(d, [])
    map.get(d)!.push(img)
  }
  return map
}

/** 格式化日期显示：2026-07-14 → "7月14日 周二" */
function formatDateLabel(dateStr: string): string {
  try {
    const d = new Date(dateStr + 'T00:00:00')
    const weekdays = ['周日','周一','周二','周三','周四','周五','周六']
    return `${d.getMonth() + 1}月${d.getDate()}日 ${weekdays[d.getDay()]}`
  } catch { return dateStr }
}

/* ── 网格主体（按上传日期折叠分组） ── */
const ImageGrid: React.FC<Props> = ({
  images,
  page,
  total,
  onPageChange,
  onImageClick,
  canDelete,
  onDelete,
  selectedIds,
  onToggleSelect,
  onToggleSelectGroup,
  onUploaderClick,
}) => {
  const [confirmTarget, setConfirmTarget] = useState<SiteImage | null>(null)
  const totalPages = Math.ceil(total / 20)
  const groups = groupByDate(images)

  /* 按日期倒序排列（最新的在最上面） */
  const sortedDates = [...groups.keys()].sort().reverse()

  const handleConfirmDelete = () => {
    if (confirmTarget && onDelete) onDelete(confirmTarget)
    setConfirmTarget(null)
  }

  return (
    <Box>
      {/* 空状态 */}
      {images.length === 0 && (
        <Box sx={{ textAlign: 'center', py: 6, color: '#9AA3B0' }}>
          <PhotoLibraryIcon sx={{ fontSize: 48, opacity: 0.3, mb: 1 }} />
          <Typography variant="body2">暂无影像</Typography>
        </Box>
      )}

      {/* 按日期折叠分组 */}
      {sortedDates.map((dateStr) => {
        const items = groups.get(dateStr)!
        return (
          <Accordion
            key={dateStr}
            defaultExpanded={sortedDates.length <= 1} /* 仅单组时默认展开 */
            disableGutters
            sx={{
              mb: 1.5,
              border: '1px solid #E8ECF0',
              borderRadius: '12px !important',
              boxShadow: '0 1px 3px rgba(0,0,0,0.04)',
              overflow: 'hidden',
              '&::before': { display: 'none' }, /* MUI 默认分割线 */
              '&.Mui-expanded': { margin: '0 0 12px 0' },
            }}
          >
            <AccordionSummary
              expandIcon={<ExpandMoreIcon sx={{ color: '#7A869A' }} />}
              sx={{
                bgcolor: '#F7F9FB',
                px: 2,
                py: 1,
                minHeight: 44,
                '& .MuiAccordionSummary-content': { my: 0.5, gap: 1 },
                transition: 'bgcolor 0.2s',
                '&:hover': { bgcolor: '#EEF2F6' },
              }}
            >
              {onToggleSelectGroup && (
                <Checkbox
                  checked={items.every((i) => selectedIds?.has(i.id))}
                  indeterminate={items.some((i) => selectedIds?.has(i.id)) && !items.every((i) => selectedIds?.has(i.id))}
                  onClick={(e) => e.stopPropagation()}
                  onChange={() => onToggleSelectGroup(items.map((i) => i.id), !items.every((i) => selectedIds?.has(i.id)))}
                  size="small"
                  sx={{ p: 0.3, mr: 0.3, color: '#3D83BD', '&.Mui-checked': { color: '#1565A0' } }}
                />
              )}
              <CalendarTodayIcon sx={{ fontSize: 18, color: '#3D83BD', mr: 0.5 }} />
              <Typography
                sx={{ fontWeight: 700, color: '#1F2933', fontSize: '0.88rem', letterSpacing: '0.02em' }}
              >
                {formatDateLabel(dateStr)}
              </Typography>
              <Chip
                label={`${items.length} 张`}
                size="small"
                sx={{
                  ml: 1,
                  height: 22,
                  fontSize: '0.72rem',
                  fontWeight: 700,
                  color: '#3D83BD',
                  bgcolor: '#EBF3FA',
                  '.MuiChip-label': { px: 1 },
                }}
              />
            </AccordionSummary>

            <AccordionDetails sx={{ px: 2, pb: 2, pt: 1.5 }}>
              <Grid container spacing={2}>
                {items.map((img) => (
                  <Grid item xs={6} sm={4} md={3} lg={2.4} key={img.id}>
                    <ImageCard
                      img={img}
                      onClick={() => onImageClick?.(img)}
                      canDelete={canDelete}
                      onDeleteClick={setConfirmTarget}
                      selected={selectedIds?.has(img.id)}
                      onToggleSelect={onToggleSelect ? () => onToggleSelect(img.id) : undefined}
                      onUploaderClick={onUploaderClick}
                    />
                  </Grid>
                ))}
              </Grid>
            </AccordionDetails>
          </Accordion>
        )
      })}

      {/* 删除确认弹窗 */}
      <Dialog
        open={!!confirmTarget}
        onClose={() => setConfirmTarget(null)}
        PaperProps={{ sx: { borderRadius: '14px', maxWidth: 420 } }}
      >
        <DialogTitle sx={{ fontWeight: 700, fontSize: '1.05rem', pr: 4 }}>
          确认删除影像？
        </DialogTitle>
        <DialogContent>
          <DialogContentText sx={{ color: '#5A6675', lineHeight: 1.7 }}>
            将永久删除影像
            <Box component="span" sx={{ fontWeight: 700, color: '#1F2937', mx: 0.5 }}>
              {confirmTarget?.original_filename || '未命名'}
            </Box>
            ，同时删除磁盘上的原图与缩略图文件，此操作<span style={{ color: '#d32f2f', fontWeight: 700 }}>不可恢复</span>。
          </DialogContentText>
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2.5 }}>
          <Button onClick={() => setConfirmTarget(null)} sx={{ borderRadius: '8px', textTransform: 'none', fontWeight: 600 }}>
            取消
          </Button>
          <Button
            onClick={handleConfirmDelete}
            color="error"
            variant="contained"
            sx={{ borderRadius: '8px', textTransform: 'none', fontWeight: 700, boxShadow: '0 2px 8px rgba(211,47,47,0.35)' }}
          >
            确认删除
          </Button>
        </DialogActions>
      </Dialog>

      {/* 分页器 */}
      {totalPages > 1 && (
        <Box sx={{ display: 'flex', justifyContent: 'center', mt: 4, mb: 1 }}>
          <Pagination
            count={totalPages}
            page={page}
            onChange={(_, p) => onPageChange(p)}
            shape="rounded"
            size="medium"
            showFirstButton
            showLastButton
            sx={{
              '.MuiPaginationItem-root': {
                borderRadius: '8px',
                fontWeight: 600,
                fontSize: '0.85rem',
                '&.Mui-selected': {
                  bgcolor: '#1565A0',
                  color: '#fff',
                  boxShadow: '0 2px 8px rgba(26,115,232,0.35)',
                  '&:hover': { bgcolor: '#0F4E7A' },
                },
                '&:hover': { bgcolor: '#E8F0FE', textDecoration: 'none' },
              },
            }}
          />
        </Box>
      )}
    </Box>
  )
}

export default ImageGrid
