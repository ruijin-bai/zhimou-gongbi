/** BoundImages — 绑定影像缩略图列表 */
import React from 'react'
import { Box, Grid, Card, CardMedia, IconButton, Typography } from '@mui/material'
import CloseIcon from '@mui/icons-material/Close'
import type { BoundImage } from '../../types'
import { imagesApi } from '../../api/images'
import { RECOGNITION_STATUS_COLORS } from '../../utils/constants'

interface Props {
  images: BoundImage[]
  onRemove?: (imageId: string) => void
  onClick?: (imageId: string) => void
  readOnly?: boolean
}

const BoundImages: React.FC<Props> = ({ images, onRemove, onClick, readOnly = false }) => {
  if (images.length === 0) {
    return <Typography variant="body2" sx={{ color: '#5A6675', py: 2, textAlign: 'center' }}>暂无绑定影像</Typography>
  }

  return (
    <Grid container spacing={1}>
      {images.map((img) => (
        <Grid item xs={6} sm={4} key={img.id}>
          <Card sx={{ position: 'relative', cursor: onClick ? 'pointer' : 'default' }} onClick={() => onClick?.(img.id)}>
            <CardMedia
              component="img"
              height="100"
              image={imagesApi.getThumbnailUrl(img.id)}
              alt={img.original_filename || ''}
              sx={{ objectFit: 'cover' }}
              onError={(e) => { (e.target as HTMLImageElement).style.opacity = '0.3' }}
            />
            <Box sx={{ position: 'absolute', top: 4, left: 4, width: 8, height: 8, borderRadius: '50%', bgcolor: RECOGNITION_STATUS_COLORS[img.recognition_status] }} />
            {!readOnly && onRemove && (
              <IconButton
                size="small"
                onClick={(e) => { e.stopPropagation(); onRemove(img.id) }}
                sx={{ position: 'absolute', top: 2, right: 2, bgcolor: 'rgba(0,0,0,0.5)', color: '#C0392B' }}
              >
                <CloseIcon fontSize="small" />
              </IconButton>
            )}
          </Card>
        </Grid>
      ))}
    </Grid>
  )
}

export default BoundImages
