/** MultiProjectCompare — 跨项目对比卡片（提交率进度条 + 产值/分部分项/影像小指标） */
import React from 'react'
import { Box, Card, CardContent, Typography, LinearProgress, Divider } from '@mui/material'
import type { ProjectCompareItem } from '../../types'
import { formatYuan } from '../../utils/formatMoney'

const MultiProjectCompare: React.FC<{ projects: ProjectCompareItem[] }> = ({ projects }) => {
  const maxOutput = Math.max(...projects.map((p) => p.total_output_value), 1)

  return (
    <Card>
      <CardContent>
        <Typography variant="h6" sx={{ color: '#1F2933', mb: 2 }}>跨项目对比</Typography>
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
          {projects.map((p) => (
            <Box key={p.project_id} sx={{ p: 1.5, borderRadius: 2, bgcolor: '#F7F9FC', border: '1px solid #E8ECF1' }}>
              <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 0.8, flexWrap: 'wrap', gap: 1 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                  <Typography variant="subtitle2" sx={{ color: '#1F2933', fontWeight: 700 }}>{p.name}</Typography>
                  <Typography variant="caption" sx={{ color: '#9AA3B0' }}>{p.code}</Typography>
                </Box>
                <Typography variant="subtitle2" sx={{ color: p.submission_rate >= 90 ? '#2E7D5B' : '#E0A100', fontWeight: 700 }}>
                  提交率 {p.submission_rate}%
                </Typography>
              </Box>
              <LinearProgress
                variant="determinate"
                value={Math.min(p.submission_rate, 100)}
                sx={{ height: 6, borderRadius: 3, mb: 1.2, bgcolor: '#E2E8F0', '& .MuiLinearProgress-bar': { bgcolor: p.submission_rate >= 90 ? '#2E7D5B' : '#E0A100' } }}
              />
              <Box sx={{ display: 'flex', gap: 3, flexWrap: 'wrap' }}>
                <Metric label="日报" value={`${p.total_daily_logs}`} />
                <Metric label="已提交" value={`${p.submitted_daily_logs}`} />
                <Metric label="累计产值" value={formatYuan(p.total_output_value)} />
                <Metric label="在建分部分项" value={`${p.active_workpoints}`} />
                <Metric label="影像" value={`${p.total_images}`} />
              </Box>
              {/* 产值占比条 */}
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mt: 1 }}>
                <Box sx={{ flex: 1, height: 4, borderRadius: 2, bgcolor: '#E2E8F0', overflow: 'hidden' }}>
                  <Box sx={{ width: `${(p.total_output_value / maxOutput) * 100}%`, height: '100%', bgcolor: '#1565A0' }} />
                </Box>
                <Typography variant="caption" sx={{ color: '#9AA3B0' }}>产值占比 {Math.round((p.total_output_value / maxOutput) * 100)}%</Typography>
              </Box>
            </Box>
          ))}
          {projects.length === 0 && (
            <Typography variant="body2" sx={{ color: '#5A6675', py: 3, textAlign: 'center' }}>
              暂无项目数据
            </Typography>
          )}
        </Box>
      </CardContent>
    </Card>
  )
}

const Metric: React.FC<{ label: string; value: string }> = ({ label, value }) => (
  <Box>
    <Typography variant="caption" sx={{ color: '#9AA3B0', display: 'block' }}>{label}</Typography>
    <Typography variant="body2" sx={{ color: '#1F2933', fontWeight: 600 }}>{value}</Typography>
  </Box>
)

export default MultiProjectCompare
