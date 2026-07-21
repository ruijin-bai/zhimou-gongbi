/** OutputValuePage — 产值统计独立聚合页（按项目聚合工点 output_value） */
import React, { useState, useEffect, useCallback } from 'react'
import {
  Box,
  Card,
  CardContent,
  CircularProgress,
  Typography,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Paper,
} from '@mui/material'
import PageHeader from '../components/common/PageHeader'
import { workpointsApi } from '../api/workpoints'
import { useProject } from '../store/ProjectContext'
import type { OutputValueSummary, NodeType } from '../types'
import { NODE_TYPE_LABELS } from '../types'

/** 千分位 + 两位小数格式化（元） */
const formatYuan = (value: number): string =>
  value.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

const OutputValuePage: React.FC = () => {
  const { currentProject, projectKey } = useProject()
  const [data, setData] = useState<OutputValueSummary | null>(null)
  const [loading, setLoading] = useState(false)

  const projectId = currentProject?.id

  const load = useCallback(async () => {
    if (!projectId) {
      setData(null)
      return
    }
    setLoading(true)
    try {
      const res = await workpointsApi.getOutputValueSummary(projectId)
      setData(res.data || null)
    } catch {
      setData(null)
    } finally {
      setLoading(false)
    }
  }, [projectId])

  // 切项目（projectKey 变化）自动重载
  useEffect(() => {
    load()
  }, [load, projectKey])

  const total = data ? data.total_output_value ?? 0 : 0

  return (
    <Box>
      <PageHeader
        title="产值统计"
        subtitle={
          currentProject
            ? `${currentProject.name} — 工点进度产值聚合（最小可用）`
            : '工点进度产值聚合（最小可用）'
        }
      />

      {loading ? (
        <Box sx={{ display: 'flex', justifyContent: 'center', py: 6 }}>
          <CircularProgress />
        </Box>
      ) : (
        <Box>
          {/* 大数字：项目累计产值 */}
          <Card sx={{ mb: 3, bgcolor: '#1565A0', color: '#fff' }}>
            <CardContent>
              <Typography variant="body2" sx={{ opacity: 0.85 }}>
                项目累计产值（元）
              </Typography>
              <Typography variant="h3" sx={{ fontWeight: 700, mt: 1 }}>
                {formatYuan(total)}
              </Typography>
              <Typography variant="caption" sx={{ opacity: 0.8 }}>
                工点数量：{data ? data.workpoint_count : 0}
              </Typography>
            </CardContent>
          </Card>

          {/* 工点明细表 */}
          <TableContainer component={Paper} sx={{ borderRadius: 2 }}>
            <Table>
              <TableHead>
                <TableRow sx={{ bgcolor: '#F4F6F9' }}>
                  <TableCell sx={{ fontWeight: 600 }}>名称</TableCell>
                  <TableCell sx={{ fontWeight: 600 }}>类型</TableCell>
                  <TableCell sx={{ fontWeight: 600 }} align="right">进度%</TableCell>
                  <TableCell sx={{ fontWeight: 600 }} align="right">产值（元）</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {data && data.items.length > 0 ? (
                  data.items.map((item) => (
                    <TableRow key={item.id} hover>
                      <TableCell>{item.name}</TableCell>
                      <TableCell>
                        {NODE_TYPE_LABELS[item.node_type as NodeType] ?? item.node_type}
                      </TableCell>
                      <TableCell align="right">{item.progress_percent ?? '-'}</TableCell>
                      <TableCell align="right">{formatYuan(item.output_value ?? 0)}</TableCell>
                    </TableRow>
                  ))
                ) : (
                  <TableRow>
                    <TableCell colSpan={4} align="center" sx={{ color: '#90A0B0', py: 4 }}>
                      暂无工点产值数据
                    </TableCell>
                  </TableRow>
                )}
              </TableBody>
            </Table>
          </TableContainer>
        </Box>
      )}
    </Box>
  )
}

export default OutputValuePage
