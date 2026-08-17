/** ProgressTrend — 累计产值趋势折线图（从日报产值真实汇集，按分部分项 + 项目合计） */
import React from 'react'
import ReactECharts from 'echarts-for-react'
import ChartEmpty from './ChartEmpty'

interface Props {
  data: { date: string; progress: number; workpoint_name: string }[]
  height?: number
}

const ProgressTrend: React.FC<Props> = ({ data, height = 300 }) => {
  if (!data.length) return <ChartEmpty height={height} />
  // 按分部分项分组
  const groups: Record<string, { date: string; progress: number }[]> = {}
  data.forEach((item) => {
    if (!groups[item.workpoint_name]) groups[item.workpoint_name] = []
    groups[item.workpoint_name].push({ date: item.date, progress: item.progress })
  })

  const dates = [...new Set(data.map((d) => d.date))].sort()
  const colors = ['#1565A0', '#E07B39', '#2E7D5B', '#C0392B', '#3D83BD', '#8E44AD', '#1ABC9C']

  // 万元格式化
  const fmtWan = (v: number) => (v >= 10000 ? `${(v / 10000).toFixed(1)}万` : `${v}`)

  const series = Object.keys(groups).map((wpName, idx) => ({
    name: wpName,
    type: 'line',
    smooth: true,
    symbol: wpName === '项目合计' ? 'circle' : 'none',
    symbolSize: wpName === '项目合计' ? 5 : 4,
    lineStyle: { width: wpName === '项目合计' ? 3 : 2, color: colors[idx % colors.length] },
    itemStyle: { color: colors[idx % colors.length] },
    emphasis: { focus: 'series' },
    data: dates.map((d) => {
      const item = groups[wpName].find((g) => g.date === d)
      return item ? item.progress : null
    }),
  }))

  const option = {
    tooltip: {
      trigger: 'axis',
      valueFormatter: (v: any) => (v == null ? '-' : fmtWan(Number(v)) + ' 元'),
    },
    legend: {
      data: Object.keys(groups),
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
      type: 'value',
      axisLabel: { color: '#5A6675', formatter: (v: number) => fmtWan(v) },
      splitLine: { lineStyle: { color: '#E2E8F0' } },
    },
    series,
  }

  return <ReactECharts option={option} style={{ height }} />
}

export default ProgressTrend
