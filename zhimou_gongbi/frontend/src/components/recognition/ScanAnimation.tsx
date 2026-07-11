/** ScanAnimation — 识别扫描指示（克制、专业，无发光 / 无粒子 / 无渐变） */
import React from 'react'
import { Box } from '@mui/material'
import { motion } from 'framer-motion'

interface Props {
  active: boolean
  height?: number
}

const ScanAnimation: React.FC<Props> = ({ active, height = 400 }) => {
  if (!active) return null

  return (
    <Box sx={{ position: 'absolute', inset: 0, overflow: 'hidden', pointerEvents: 'none', borderRadius: 1 }}>
      {/* 扫描带：实色钢蓝，无发光、无渐变 */}
      <motion.div
        style={{
          position: 'absolute',
          left: 0,
          right: 0,
          height: 28,
          background: 'rgba(21, 101, 160, 0.10)',
          borderTop: '1px solid rgba(21, 101, 160, 0.35)',
          borderBottom: '1px solid rgba(21, 101, 160, 0.35)',
        }}
        animate={{ top: ['0%', '100%', '0%'] }}
        transition={{ duration: 2.4, repeat: Infinity, ease: 'linear' }}
      />
    </Box>
  )
}

export default ScanAnimation
