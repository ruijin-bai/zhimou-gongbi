/** WorkpointBreakdownPanel — 项目级报表的分项明细附表
 *
 * 项目级汇总如果不拆到分项，项目经理只看到一堆全项目合计，无法定位哪个分项拖后腿。
 * 这里给每个分项一行：日报天数 / 人天 / 台班 / 工程量 / 产值 / 形象进度 / 计划完成率 + 红黄绿灯，
 * 滞后与预警项排在最前。
 */
import React, { useState } from 'react'
import {
  Box, Card, CardContent, Chip, Collapse, Button, Table, TableBody, TableCell,
  TableHead, TableRow, Typography,
} from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import ExpandLessIcon from '@mui/icons-material/ExpandLess'
import type { WorkpointBreakdown } from '../../types'

interface Props {
  breakdown?: WorkpointBreakdown | null
  periodLabel: string
}

const STATUS_META: Record<string, { label: string; color: string }> = {
  on_track: { label: '达标', color: '#2E7D32' },
  at_risk: { label: '预警', color: '#E07B39' },
  behind: { label: '滞后', color: '#C62828' },
  no_data: { label: '无实际', color: '#78909C' },
  no_plan: { label: '无计划', color: '#9AA5B1' },
}

const num = (v: number | null | undefined, digits = 2) =>
  v === null || v === undefined
    ? '—'
    : Number(v).toLocaleString('zh-CN', { minimumFractionDigits: 0, maximumFractionDigits: digits })

const WorkpointBreakdownPanel: React.FC<Props> = ({ breakdown, periodLabel }) => {
  const [expanded, setExpanded] = useState(true)
  if (!breakdown || !(breakdown.items || []).length) return null

  const items = breakdown.items
  const behind = items.filter((i) => i.status === 'behind' || i.status === 'at_risk').length
  const noPlan = items.filter((i) => i.status === 'no_plan').length
  const visible = expanded ? items : items.slice(0, 6)

  return (
    <Card sx={{ bgcolor: '#FFFFFF', mb: 2, border: '1px solid #E3E8EF' }}>
      <CardContent>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1.5, flexWrap: 'wrap' }}>
          <Typography variant="subtitle1" sx={{ color: '#1F2933', fontWeight: 600 }}>
            分项明细
          </Typography>
          <Chip size="small" label={`${periodLabel} ${breakdown.active_workpoints} 个分项有施工`} sx={{ bgcolor: '#E8F1F8', color: '#1565A0', height: 22 }} />
          {behind > 0 && <Chip size="small" label={`${behind} 项滞后/预警`} sx={{ bgcolor: '#C62828', color: '#FFFFFF', height: 22 }} />}
          {noPlan > 0 && <Chip size="small" label={`${noPlan} 项未录计划`} sx={{ bgcolor: '#ECEFF1', color: '#5A6675', height: 22 }} />}
          <Box sx={{ flexGrow: 1 }} />
          <Button size="small" onClick={() => setExpanded((v) => !v)} endIcon={expanded ? <ExpandLessIcon /> : <ExpandMoreIcon />}>
            {expanded ? '收起' : `展开全部 ${items.length} 项`}
          </Button>
        </Box>

        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell sx={{ color: '#5A6675', fontSize: 12, fontWeight: 600 }}>分项</TableCell>
              <TableCell align="center" sx={{ color: '#5A6675', fontSize: 12, fontWeight: 600 }}>状态</TableCell>
              <TableCell align="right" sx={{ color: '#5A6675', fontSize: 12, fontWeight: 600 }}>日报</TableCell>
              <TableCell align="right" sx={{ color: '#5A6675', fontSize: 12, fontWeight: 600 }}>人天</TableCell>
              <TableCell align="right" sx={{ color: '#5A6675', fontSize: 12, fontWeight: 600 }}>台班</TableCell>
              <TableCell align="right" sx={{ color: '#5A6675', fontSize: 12, fontWeight: 600 }}>本期工程量</TableCell>
              <TableCell align="right" sx={{ color: '#5A6675', fontSize: 12, fontWeight: 600 }}>本期产值</TableCell>
              <TableCell align="right" sx={{ color: '#5A6675', fontSize: 12, fontWeight: 600 }}>形象进度</TableCell>
              <TableCell align="right" sx={{ color: '#5A6675', fontSize: 12, fontWeight: 600 }}>计划完成率</TableCell>
              <TableCell sx={{ color: '#5A6675', fontSize: 12, fontWeight: 600 }}>责任人</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {visible.map((it) => {
              const meta = STATUS_META[it.status] || STATUS_META.no_plan
              const rateBad = it.plan_rate !== null && it.plan_rate !== undefined && it.plan_rate < 100
              return (
                <TableRow key={it.workpoint_id || it.name} hover>
                  <TableCell sx={{ fontSize: 13, color: '#1F2933' }}>{it.name}</TableCell>
                  <TableCell align="center">
                    <Chip size="small" label={meta.label} sx={{ bgcolor: meta.color, color: '#FFFFFF', height: 20, fontSize: 11 }} />
                  </TableCell>
                  <TableCell align="right" sx={{ fontSize: 13 }}>{it.log_days} 天</TableCell>
                  <TableCell align="right" sx={{ fontSize: 13 }}>{num(it.person_days, 0)}</TableCell>
                  <TableCell align="right" sx={{ fontSize: 13 }}>{num(it.machinery_shifts, 0)}</TableCell>
                  <TableCell align="right" sx={{ fontSize: 13 }}>
                    {it.quantity === null || it.quantity === undefined ? '—' : `${num(it.quantity)} ${(it.unit || '').trim()}`.trim()}
                  </TableCell>
                  <TableCell align="right" sx={{ fontSize: 13, color: '#1565A0' }}>{it.output_value == null ? '未知' : `${num(it.output_value)}（币种未提供）`}</TableCell>
                  <TableCell align="right" sx={{ fontSize: 13 }}>{it.completion_percent === null || it.completion_percent === undefined ? '—' : `${it.completion_percent}%`}</TableCell>
                  <TableCell align="right" sx={{ fontSize: 13, color: rateBad ? '#C62828' : '#1F2933', fontWeight: rateBad ? 600 : 400 }}>
                    {it.plan_rate === null || it.plan_rate === undefined ? '—' : `${num(it.plan_rate, 1)}%`}
                  </TableCell>
                  <TableCell sx={{ fontSize: 13, color: '#5A6675' }}>{it.owner_name || '—'}</TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
        {!expanded && items.length > 6 && (
          <Collapse in={false}><Box /></Collapse>
        )}
      </CardContent>
    </Card>
  )
}

export default WorkpointBreakdownPanel
