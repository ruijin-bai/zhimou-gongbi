/** DetectionOverlay — 检测框标注叠加 */
import React from 'react'
import { Box } from '@mui/material'

interface DetectionBox {
  x: number  // 0-1 相对坐标
  y: number
  width: number
  height: number
  label: string
  color?: string
}

interface Props {
  boxes: DetectionBox[]
  visible: boolean
}

const DetectionOverlay: React.FC<Props> = ({ boxes, visible }) => {
  if (!visible || boxes.length === 0) return null

  return (
    <Box sx={{ position: 'absolute', inset: 0, pointerEvents: 'none' }}>
      {boxes.map((box, idx) => {
        const color = box.color || '#1565A0'
        return (
          <Box
            key={idx}
            sx={{
              position: 'absolute',
              left: `${box.x * 100}%`,
              top: `${box.y * 100}%`,
              width: `${box.width * 100}%`,
              height: `${box.height * 100}%`,
              border: `2px solid ${color}`,
              borderRadius: 1,
              boxShadow: 'none',
            }}
          >
            <Box
              sx={{
                position: 'absolute',
                top: -22,
                left: -2,
                bgcolor: color,
                color: '#FFFFFF',
                fontSize: 11,
                fontWeight: 600,
                px: 1,
                py: 0.25,
                borderRadius: '4px 4px 0 0',
                whiteSpace: 'nowrap',
              }}
            >
              {box.label}
            </Box>
          </Box>
        )
      })}
    </Box>
  )
}

export default DetectionOverlay
export type { DetectionBox }
