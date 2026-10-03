/** ChartEmpty — 图表空态占位 */
import React from 'react'
import { Box, Typography } from '@mui/material'
import QueryStatsIcon from '@mui/icons-material/QueryStats'

const ChartEmpty: React.FC<{ height?: number }> = ({ height = 300 }) => (
  <Box
    sx={{
      height,
      display: 'flex',
      flexDirection: 'column',
      alignItems: 'center',
      justifyContent: 'center',
      gap: 1,
      color: '#90A0B0',
      border: '1px dashed #DCE3EC',
      borderRadius: 2,
    }}
  >
    <QueryStatsIcon sx={{ fontSize: 40, opacity: 0.5 }} />
    <Typography variant="body2">暂无数据，上传影像并生成日报后自动呈现</Typography>
  </Box>
)

export default ChartEmpty
