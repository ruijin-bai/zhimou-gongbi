/** ImageGrid — 缩略图网格 + 识别状态角标 */
import React from 'react'
import { Box, Grid, Card, CardMedia, CardActionArea, Chip, Typography, Pagination } from '@mui/material'
import type { SiteImage } from '../../types'
import { RECOGNITION_STATUS_LABELS, RECOGNITION_STATUS_COLORS } from '../../utils/constants'
import { imagesApi } from '../../api/images'

interface Props {
  images: SiteImage[]
  page: number
  total: number
  onPageChange: (page: number) => void
  onImageClick?: (image: SiteImage) => void
}

const ImageGrid: React.FC<Props> = ({ images, page, total, onPageChange, onImageClick }) => {
  const totalPages = Math.ceil(total / 20)

  return (
    <Box>
      <Grid container spacing={2}>
        {images.map((img) => (
          <Grid item xs={6} sm={4} md={3} lg={2.4} key={img.id}>
            <Card sx={{ position: 'relative', cursor: 'pointer' }} onClick={() => onImageClick?.(img)}>
              <CardActionArea>
                <CardMedia
                  component="img"
                  height="140"
                  image={imagesApi.getThumbnailUrl(img.id)}
                  alt={img.original_filename || ''}
                  sx={{ objectFit: 'cover', bgcolor: '#F4F6F9' }}
                  onError={(e) => {
                    const el = e.target as HTMLImageElement
                    el.style.background = '#EEF2F6'
                  }}
                />
                <Chip
                  label={RECOGNITION_STATUS_LABELS[img.recognition_status]}
                  size="small"
                  sx={{
                    position: 'absolute',
                    top: 8,
                    right: 8,
                    bgcolor: `${RECOGNITION_STATUS_COLORS[img.recognition_status]}20`,
                    color: RECOGNITION_STATUS_COLORS[img.recognition_status],
                    fontWeight: 600,
                    border: `1px solid ${RECOGNITION_STATUS_COLORS[img.recognition_status]}40`,
                  }}
                />
                <Box sx={{ p: 1 }}>
                  <Typography variant="caption" sx={{ color: '#5A6675', display: 'block', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {img.original_filename || '未命名'}
                  </Typography>
                </Box>
              </CardActionArea>
            </Card>
          </Grid>
        ))}
      </Grid>
      {totalPages > 1 && (
        <Box sx={{ display: 'flex', justifyContent: 'center', mt: 3 }}>
          <Pagination
            count={totalPages}
            page={page}
            onChange={(_, p) => onPageChange(p)}
            color="primary"
          />
        </Box>
      )}
    </Box>
  )
}

export default ImageGrid
