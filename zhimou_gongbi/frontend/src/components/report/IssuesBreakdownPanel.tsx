/** IssuesBreakdownPanel — 问题台账面板
 *
 * 项目经理看周报最关心的三件事之一就是「哪些问题还挂着」。
 * 只给「新增6/销项1/遗留4」没有行动价值——必须能追到具体哪一条、挂了多久、谁负责、到期没有。
 */
import React from 'react'
import { Box, Card, CardContent, Chip, Table, TableBody, TableCell, TableHead, TableRow, Typography } from '@mui/material'
import type { IssueStats } from '../../types'

interface Props {
  stats?: IssueStats | null
  periodLabel: string
}

const RISK_META: Record<string, { label: string; color: string }> = {
  critical: { label: '重大', color: '#B71C1C' },
  high: { label: '高', color: '#C62828' },
  medium: { label: '中', color: '#E07B39' },
  low: { label: '低', color: '#78909C' },
}

const IssuesBreakdownPanel: React.FC<Props> = ({ stats, periodLabel }) => {
  if (!stats) return null
  const items = stats.items || []
  const total = stats.new_count + stats.closed_count + stats.open_count
  if (total === 0 && items.length === 0) return null

  const metrics: Array<[string, number, string]> = [
    [`${periodLabel}新增`, stats.new_count, '#1565A0'],
    [`${periodLabel}销项`, stats.closed_count, '#2E7D32'],
    ['期末遗留', stats.open_count, stats.open_count > 0 ? '#C62828' : '#2E7D32'],
    ['其中逾期', stats.overdue_count, stats.overdue_count > 0 ? '#B71C1C' : '#5A6675'],
    ['挂账超 7 天', stats.ageing_count, stats.ageing_count > 0 ? '#E07B39' : '#5A6675'],
  ]

  return (
    <Card sx={{ bgcolor: '#FFFFFF', mb: 2, border: '1px solid #E3E8EF' }}>
      <CardContent>
        <Typography variant="subtitle1" sx={{ color: '#1F2933', fontWeight: 600, mb: 1.5 }}>
          问题台账
        </Typography>
        <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 3, mb: items.length ? 2 : 0 }}>
          {metrics.map(([label, value, color]) => (
            <Box key={label} sx={{ minWidth: 96 }}>
              <Typography variant="caption" sx={{ color: '#5A6675', display: 'block' }}>{label}</Typography>
              <Typography variant="h6" sx={{ color, fontWeight: 600, lineHeight: 1.2 }}>{value}</Typography>
            </Box>
          ))}
        </Box>

        {items.length > 0 && (
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell sx={{ color: '#5A6675', fontSize: 12, fontWeight: 600 }}>遗留问题</TableCell>
                <TableCell align="center" sx={{ color: '#5A6675', fontSize: 12, fontWeight: 600 }}>风险</TableCell>
                <TableCell sx={{ color: '#5A6675', fontSize: 12, fontWeight: 600 }}>责任人</TableCell>
                <TableCell align="center" sx={{ color: '#5A6675', fontSize: 12, fontWeight: 600 }}>状态</TableCell>
                <TableCell align="right" sx={{ color: '#5A6675', fontSize: 12, fontWeight: 600 }}>已挂天数</TableCell>
                <TableCell align="right" sx={{ color: '#5A6675', fontSize: 12, fontWeight: 600 }}>整改期限</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {items.map((it, idx) => {
                const risk = RISK_META[it.risk_level || ''] || { label: it.risk_level || '-', color: '#78909C' }
                return (
                  <TableRow key={`${it.title}-${idx}`} hover>
                    <TableCell sx={{ fontSize: 13, color: '#1F2933' }}>
                      {it.title}
                      {it.category ? (
                        <Typography variant="caption" sx={{ color: '#5A6675', display: 'block' }}>
                          类别：{it.category}
                        </Typography>
                      ) : null}
                    </TableCell>
                    <TableCell align="center">
                      <Chip size="small" label={risk.label} sx={{ bgcolor: risk.color, color: '#FFFFFF', height: 20, fontSize: 11 }} />
                    </TableCell>
                    <TableCell sx={{ fontSize: 13, color: '#5A6675' }}>{it.responsibility || '未指定'}</TableCell>
                    <TableCell align="center" sx={{ fontSize: 12, color: '#5A6675' }}>{it.status_label || '-'}</TableCell>
                    <TableCell align="right" sx={{ fontSize: 13, color: it.ageing ? '#C62828' : '#1F2933', fontWeight: it.ageing ? 600 : 400 }}>
                      {it.age_days === null || it.age_days === undefined ? '—' : `${it.age_days} 天`}
                    </TableCell>
                    <TableCell align="right" sx={{ fontSize: 13, color: it.overdue_days ? '#B71C1C' : '#5A6675', fontWeight: it.overdue_days ? 600 : 400 }}>
                      {it.deadline ? it.deadline.slice(5) : '—'}
                      {it.overdue_days ? `（逾期 ${it.overdue_days} 天）` : ''}
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  )
}

export default IssuesBreakdownPanel
