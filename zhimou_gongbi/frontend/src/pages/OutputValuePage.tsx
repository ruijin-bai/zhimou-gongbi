/** OutputValuePage — 产值统计独立聚合页（合同产值 vs 已完成产值，从日报汇集） */
import React, { useState, useEffect, useCallback, useMemo } from 'react'
import {
  Alert, Box, Button, Card, CardContent, CircularProgress, Typography, TextField,
  Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Paper, Tooltip, TablePagination,
} from '@mui/material'
import PageHeader from '../components/common/PageHeader'
import { workpointsApi } from '../api/workpoints'
import { useProject } from '../store/ProjectContext'
import { formatYuan } from '../utils/formatMoney'
import type { OutputValueSummary, NodeType } from '../types'
import { NODE_TYPE_LABELS } from '../types'

const OutputValuePage: React.FC<{ embedded?: boolean }> = ({ embedded = false }) => {
  const { currentProject, projectKey } = useProject()
  const [data, setData] = useState<OutputValueSummary | null>(null)
  const [loading, setLoading] = useState(false)
  const [includeEmpty, setIncludeEmpty] = useState(false)
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(0)
  const rowsPerPage = 25

  const projectId = currentProject?.id

  const load = useCallback(async () => {
    if (!projectId) {
      setData(null)
      return
    }
    setLoading(true)
    try {
      const res = await workpointsApi.getOutputValueSummary(projectId, includeEmpty)
      setData(res.data || null)
      setPage(0)
    } catch {
      setData(null)
    } finally {
      setLoading(false)
    }
  }, [projectId, includeEmpty])

  // 切项目（projectKey 变化）自动重载
  useEffect(() => {
    load()
  }, [load, projectKey])

  const completed = data?.total_completed_value ?? 0
  const contract = data?.total_output_value ?? 0
  const progress = data?.overall_progress
  const filteredItems = useMemo(() => (data?.items || []).filter((item) =>
    !query.trim() || item.name.toLowerCase().includes(query.trim().toLowerCase())
  ), [data?.items, query])
  const pageItems = filteredItems.slice(page * rowsPerPage, (page + 1) * rowsPerPage)

  return (
    <Box>
      {!embedded && <PageHeader
        title="产值统计"
        subtitle={
          currentProject ? `${currentProject.name} — 已完成产值从日报结构化数据汇集` : '已完成产值从日报结构化数据汇集'
        }
      />}

      {loading ? (
        <Box sx={{ display: 'flex', justifyContent: 'center', py: 6 }}>
          <CircularProgress />
        </Box>
      ) : (
        <Box>
          {/* 大数字：已完成产值（头条，真实数据） */}
          <Card sx={{ mb: 2, bgcolor: '#1565A0', color: '#fff' }}>
            <CardContent sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 2 }}>
              <Box>
                <Typography variant="body2" sx={{ opacity: 0.85 }}>已完成产值（日报汇集，元）</Typography>
                <Typography variant="h3" sx={{ fontWeight: 700, mt: 1 }}>
                  {formatYuan(completed)}
                </Typography>
              </Box>
              <Box sx={{ textAlign: 'right' }}>
                <Typography variant="body2" sx={{ opacity: 0.85 }}>合同产值</Typography>
                <Typography variant="h5" sx={{ fontWeight: 600, mt: 0.5 }}>{formatYuan(contract)}</Typography>
                <Typography variant="caption" sx={{ opacity: 0.85 }}>
                  {progress !== null ? `整体完成率 ${progress}%` : '未配置合同产值，完成率以分部分项形象进度展示'}
                </Typography>
              </Box>
            </CardContent>
          </Card>

          <Paper sx={{ p: 1.5, mb: 1.5, display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
            <TextField size="small" label="搜索分部分项" value={query} onChange={(event) => { setQuery(event.target.value); setPage(0) }} sx={{ minWidth: 280 }} />
            <Button variant="outlined" onClick={() => setIncludeEmpty((value) => !value)}>
              {includeEmpty ? '隐藏空节点' : '显示全部节点'}
            </Button>
            <Typography variant="caption" color="text.secondary">当前显示 {filteredItems.length} 项</Typography>
          </Paper>
          {!includeEmpty && Boolean(data?.hidden_empty_count) && <Alert severity="info" sx={{ mb: 1.5 }}>
            已隐藏 {data?.hidden_empty_count} 个尚无合同值、日报实绩和进度的空节点，避免清单导入后形成无效长表。
          </Alert>}

          {/* 分部分项明细表 */}
          <TableContainer component={Paper} sx={{ borderRadius: 2 }}>
            <Table>
              <TableHead>
                <TableRow sx={{ bgcolor: '#F4F6F9' }}>
                  <TableCell sx={{ fontWeight: 600 }}>名称</TableCell>
                  <TableCell sx={{ fontWeight: 600 }}>类型</TableCell>
                  <TableCell sx={{ fontWeight: 600 }} align="right">已完成产值（元）</TableCell>
                  <TableCell sx={{ fontWeight: 600 }} align="right">合同产值（元）</TableCell>
                  <TableCell sx={{ fontWeight: 600 }} align="right">完成度</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {pageItems.length > 0 ? (
                    pageItems.map((item) => (
                    <TableRow key={item.id} hover>
                      <TableCell sx={{ fontWeight: 500 }}>{item.name}</TableCell>
                      <TableCell>{NODE_TYPE_LABELS[item.node_type as NodeType] ?? item.node_type}</TableCell>
                      <TableCell align="right" sx={{ color: '#1565A0', fontWeight: 600 }}>
                        {formatYuan(item.completed_value ?? 0)}
                      </TableCell>
                      <TableCell align="right" sx={{ color: '#5A6675' }}>
                        {item.contract_value != null ? formatYuan(item.contract_value) : '-'}
                      </TableCell>
                      <TableCell align="right">
                        {item.progress_percent != null ? `${item.progress_percent}%` : '-'}
                        {item.progress_source === 'completed/contract' && (
                          <Tooltip title="完成度 = 已完成产值 / 合同产值">
                            <Typography component="span" variant="caption" sx={{ color: '#9AA3B0', ml: 0.5 }}>产值口径</Typography>
                          </Tooltip>
                        )}
                      </TableCell>
                    </TableRow>
                  ))
                ) : (
                  <TableRow>
                    <TableCell colSpan={5} align="center" sx={{ color: '#90A0B0', py: 4 }}>
                      暂无产值数据，填写日报的结构化产值后自动汇集
                    </TableCell>
                  </TableRow>
                )}
              </TableBody>
            </Table>
          </TableContainer>
          <TablePagination
            component="div"
            count={filteredItems.length}
            page={page}
            onPageChange={(_, next) => setPage(next)}
            rowsPerPage={rowsPerPage}
            rowsPerPageOptions={[rowsPerPage]}
            labelDisplayedRows={({ from, to, count }) => `${from}-${to} / ${count}`}
          />
        </Box>
      )}
    </Box>
  )
}

export default OutputValuePage
