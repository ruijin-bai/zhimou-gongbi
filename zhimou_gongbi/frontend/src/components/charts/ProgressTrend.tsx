/** ProgressTrend — 已入账实绩净产值，按分项、币种、来源分线。 */
import React, { useState } from 'react'
import { Box, MenuItem, TextField, Typography } from '@mui/material'
import ReactECharts from 'echarts-for-react'
import ChartEmpty from './ChartEmpty'
import { ledgerSourceLabel } from '../../utils/ledgerLabels'

interface Props {
  data: { date: string; progress: number; workpoint_name: string; workpoint_id?: string; currency?: string; source_kind?: string }[]
  height?: number
}

const ProgressTrend: React.FC<Props> = ({ data, height = 300 }) => {
  const [selectedCurrency, setSelectedCurrency] = useState('')
  if (!data.length) return <ChartEmpty height={height} />
  const currencies = [...new Set(data.map(d => d.currency || 'unknown'))]
  const currency = currencies.includes(selectedCurrency) ? selectedCurrency : currencies[0]
  const currencyData = data.filter(d => (d.currency || 'unknown') === currency)
  // 按分项分组
  const groups: Record<string, { label: string; total: boolean; points: { date: string; progress: number }[] }> = {}
  currencyData.forEach((item) => {
    const label = item.workpoint_name.replace(item.source_kind || '_', ledgerSourceLabel(item.source_kind))
    const key = JSON.stringify([item.workpoint_id || item.workpoint_name, item.source_kind || 'unknown'])
    if (!groups[key]) groups[key] = { label, total: !item.workpoint_id && item.workpoint_name.startsWith('项目合计'), points: [] }
    groups[key].points.push({ date: item.date, progress: item.progress })
  })
  const labelCounts = Object.values(groups).reduce<Record<string, number>>((counts, group) => {
    counts[group.label] = (counts[group.label] || 0) + 1; return counts
  }, {})
  const labelSerial: Record<string, number> = {}
  Object.keys(groups).sort().forEach(key => {
    const group = groups[key], label = group.label
    if (labelCounts[label] > 1) { labelSerial[label] = (labelSerial[label] || 0) + 1; group.label = `${label} · 同名部位${labelSerial[label]}` }
  })

  const dates = [...new Set(currencyData.map((d) => d.date))].sort()
  const colors = ['#1565A0', '#E07B39', '#2E7D5B', '#C0392B', '#3D83BD', '#8E44AD', '#1ABC9C']

  // 万元格式化
  const fmtWan = (v: number) => (v >= 10000 ? `${(v / 10000).toFixed(1)}万` : `${v}`)

  const series = Object.keys(groups).map((key, idx) => ({
    name: groups[key].label,
    type: 'line',
    smooth: false,
    symbol: groups[key].total ? 'circle' : 'none',
    symbolSize: groups[key].total ? 5 : 4,
    lineStyle: { width: groups[key].total ? 3 : 2, color: colors[idx % colors.length] },
    itemStyle: { color: colors[idx % colors.length] },
    emphasis: { focus: 'series' },
    data: dates.map((d) => {
      const item = groups[key].points.find((g) => g.date === d)
      return item ? item.progress : null
    }),
  }))

  const option = {
    tooltip: {
      trigger: 'axis',
      valueFormatter: (v: any) => (v == null ? '-' : fmtWan(Number(v)) + (currency === 'unknown' ? ' · 币种待核' : ` ${currency}`)),
    },
    legend: {
      data: Object.values(groups).map(group => group.label),
      textStyle: { color: '#5A6675' },
      bottom: 0,
      type: 'scroll',
    },
    grid: { left: 70, right: 20, top: 20, bottom: 55 },
    xAxis: {
      type: 'category',
      data: dates,
      axisLabel: { color: '#5A6675', fontSize: 11 },
    },
    yAxis: {
      name: currency === 'unknown' ? '币种待核' : currency,
      type: 'value',
      axisLabel: { color: '#5A6675', formatter: (v: number) => fmtWan(v) },
      splitLine: { lineStyle: { color: '#E2E8F0' } },
    },
    series,
  }

  return <Box><Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center', px: 1, flexWrap: 'wrap' }}>
    <TextField select size="small" label="币种" value={currency} onChange={e => setSelectedCurrency(e.target.value)} sx={{ minWidth: 120 }}>{currencies.map(c => <MenuItem key={c} value={c}>{c === 'unknown' ? '币种待核' : c}</MenuItem>)}</TextField>
    <Typography variant="caption" color="text.secondary">已入账净值按发生日期累计；不同来源分线，不换算币种。</Typography>
  </Box><ReactECharts option={option} notMerge style={{ height }} /></Box>
}

export default ProgressTrend
