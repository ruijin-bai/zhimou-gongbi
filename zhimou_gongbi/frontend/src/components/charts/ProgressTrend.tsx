/** ProgressTrend — 进度趋势折线图 */
import React from 'react'
import ReactECharts from 'echarts-for-react'

interface Props {
  data: { date: string; progress: number; workpoint_name: string }[]
  height?: number
}

const ProgressTrend: React.FC<Props> = ({ data, height = 300 }) => {
  // 按工点分组
  const groups: Record<string, { date: string; progress: number }[]> = {}
  data.forEach((item) => {
    if (!groups[item.workpoint_name]) groups[item.workpoint_name] = []
    groups[item.workpoint_name].push({ date: item.date, progress: item.progress })
  })

  const dates = [...new Set(data.map((d) => d.date))].sort()
  const colors = ['#1565A0', '#E07B39', '#2E7D5B', '#C0392B', '#3D83BD']

  const series = Object.keys(groups).map((wpName, idx) => ({
    name: wpName,
    type: 'line',
    smooth: true,
    symbol: 'circle',
    symbolSize: 6,
    lineStyle: { width: 2, color: colors[idx % colors.length] },
    itemStyle: { color: colors[idx % colors.length] },
    data: dates.map((d) => {
      const item = groups[wpName].find((g) => g.date === d)
      return item ? item.progress : null
    }),
  }))

  const option = {
    tooltip: { trigger: 'axis' },
    legend: {
      data: Object.keys(groups),
      textStyle: { color: '#5A6675' },
      bottom: 0,
    },
    grid: { left: 50, right: 20, top: 20, bottom: 50 },
    xAxis: {
      type: 'category',
      data: dates,
      axisLabel: { color: '#5A6675', fontSize: 11 },
    },
    yAxis: {
      type: 'value',
      max: 100,
      axisLabel: { color: '#5A6675', formatter: '{value}%' },
      splitLine: { lineStyle: { color: '#E2E8F0' } },
    },
    series,
  }

  return <ReactECharts option={option} style={{ height }} />
}

export default ProgressTrend
