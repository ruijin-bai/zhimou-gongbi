/** PlanComparisonPanel — 计划 vs 实际对照
 *
 * 报表的核心价值区：没有计划参照系，周报就只是日报流水账。
 * 无计划数据时明确提示「无法评估」，绝不把「没录入」包装成「正常」。
 */
import React from 'react'
import { Box, Card, CardContent, Typography, Chip, Alert, Table, TableBody, TableCell, TableHead, TableRow } from '@mui/material'
import type { PlanComparisonItem } from '../../types'

interface Props {
  status?: string | null
  items?: PlanComparisonItem[] | null
  targetQuantity?: number | null
  targetOutputValue?: number | null
  quantityRate?: number | null
  outputRate?: number | null
  periodLabel: string
}

const STATUS_META: Record<string, { label: string; color: string }> = {
  on_track: { label: '达标', color: '#2E7D32' },
  at_risk: { label: '预警', color: '#E07B39' },
  behind: { label: '滞后', color: '#C62828' },
  no_data: { label: '无实际数据', color: '#78909C' },
  no_plan: { label: '未录入计划', color: '#78909C' },
}

const fmt = (v: number | null | undefined, digits = 1) =>
  v === null || v === undefined ? '—' : Number(v).toFixed(digits)

const PlanComparisonPanel: React.FC<Props> = ({
  status, items, targetQuantity, targetOutputValue, quantityRate, outputRate, periodLabel,
}) => {
  const list = items || []
  const meta = STATUS_META[status || ''] || STATUS_META.no_plan

  return (
    <Card sx={{ bgcolor: '#FFFFFF', mb: 2, border: '1px solid #E3E8EF' }}>
      <CardContent>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1.5 }}>
          <Typography variant="subtitle1" sx={{ color: '#1F2933', fontWeight: 600 }}>
            计划兑现
          </Typography>
          <Chip
            size="small"
            label={meta.label}
            sx={{ bgcolor: meta.color, color: '#FFFFFF', fontWeight: 500, height: 22 }}
          />
        </Box>

        {status === 'no_plan' ? (
          <Alert severity="warning" sx={{ fontSize: 13 }}>
            未录入{periodLabel}计划，无法评估完成情况。请先在「数据资产 → 计划兑现」录入计划工程量与计划产值，
            否则本报表只能反映实际完成量，无法判断进度是否滞后。
          </Alert>
        ) : (
          <>
            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 3, mb: 2 }}>
              <Box>
                <Typography variant="caption" sx={{ color: '#5A6675' }}>工程量计划完成率</Typography>
                <Typography variant="h6" sx={{ color: quantityRate !== null && quantityRate !== undefined && quantityRate < 100 ? '#C62828' : '#2E7D32', fontWeight: 600 }}>
                  {quantityRate === null || quantityRate === undefined ? '—' : `${fmt(quantityRate)}%`}
                </Typography>
              </Box>
              <Box>
                <Typography variant="caption" sx={{ color: '#5A6675' }}>产值计划完成率</Typography>
                <Typography variant="h6" sx={{ color: outputRate !== null && outputRate !== undefined && outputRate < 100 ? '#C62828' : '#2E7D32', fontWeight: 600 }}>
                  {outputRate === null || outputRate === undefined ? '—' : `${fmt(outputRate)}%`}
                </Typography>
              </Box>
              <Box>
                <Typography variant="caption" sx={{ color: '#5A6675' }}>计划工程量</Typography>
                <Typography variant="body1" sx={{ color: '#1F2933', fontWeight: 500 }}>{fmt(targetQuantity, 2)}</Typography>
              </Box>
              <Box>
                <Typography variant="caption" sx={{ color: '#5A6675' }}>计划产值</Typography>
                <Typography variant="body1" sx={{ color: '#1F2933', fontWeight: 500 }}>{targetOutputValue == null ? '未知' : `${fmt(targetOutputValue, 2)}（币种未提供）`}</Typography>
              </Box>
            </Box>

            {list.length > 0 && (
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell sx={{ color: '#5A6675', fontSize: 12, fontWeight: 600 }}>工序 / 分项</TableCell>
                    <TableCell align="right" sx={{ color: '#5A6675', fontSize: 12, fontWeight: 600 }}>计划量</TableCell>
                    <TableCell align="right" sx={{ color: '#5A6675', fontSize: 12, fontWeight: 600 }}>实际量</TableCell>
                    <TableCell align="right" sx={{ color: '#5A6675', fontSize: 12, fontWeight: 600 }}>完成率</TableCell>
                    <TableCell align="right" sx={{ color: '#5A6675', fontSize: 12, fontWeight: 600 }}>偏差</TableCell>
                    <TableCell sx={{ color: '#5A6675', fontSize: 12, fontWeight: 600 }}>责任人</TableCell>
                    <TableCell align="center" sx={{ color: '#5A6675', fontSize: 12, fontWeight: 600 }}>状态</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {list.map((item, idx) => {
                    const im = STATUS_META[item.status] || STATUS_META.no_data
                    return (
                      <TableRow key={`${item.task_name}-${idx}`} hover>
                        <TableCell sx={{ fontSize: 13, color: '#1F2933' }}>
                          {item.task_name}
                          <Typography variant="caption" sx={{ color: '#5A6675', display: 'block' }}>
                            {item.workpoint_name} · 单位 {item.unit || '—'}
                          </Typography>
                        </TableCell>
                        <TableCell align="right" sx={{ fontSize: 13 }}>{fmt(item.planned_quantity, 2)}</TableCell>
                        <TableCell align="right" sx={{ fontSize: 13 }}>{item.actual_quantity === null ? '—' : fmt(item.actual_quantity, 2)}</TableCell>
                        <TableCell align="right" sx={{ fontSize: 13, color: item.completion_rate !== null && item.completion_rate < 100 ? '#C62828' : '#2E7D32', fontWeight: 500 }}>
                          {item.completion_rate === null ? '—' : `${fmt(item.completion_rate)}%`}
                        </TableCell>
                        <TableCell align="right" sx={{ fontSize: 13, color: (item.variance_quantity ?? 0) < 0 ? '#C62828' : '#1F2933' }}>
                          {item.variance_quantity === null ? '—' : (item.variance_quantity > 0 ? '+' : '') + fmt(item.variance_quantity, 2)}
                        </TableCell>
                        <TableCell sx={{ fontSize: 13, color: '#5A6675' }}>{item.owner_name || '—'}</TableCell>
                        <TableCell align="center">
                          <Chip size="small" label={im.label} sx={{ bgcolor: im.color, color: '#FFFFFF', height: 20, fontSize: 11 }} />
                        </TableCell>
                      </TableRow>
                    )
                  })}
                </TableBody>
              </Table>
            )}
          </>
        )}
      </CardContent>
    </Card>
  )
}

export default PlanComparisonPanel
