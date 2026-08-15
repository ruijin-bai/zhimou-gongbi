/** SubmissionHeatmap — 提交状态热力图 */
import React from 'react'
import ReactECharts from 'echarts-for-react'
import type { SubmissionHeatmapData } from '../../types'
import ChartEmpty from './ChartEmpty'

interface Props {
  data: SubmissionHeatmapData | null
  height?: number
}

const SubmissionHeatmap: React.FC<Props> = ({ data, height = 300 }) => {
  if (!data || data.items.length === 0) return <ChartEmpty height={height} />

  const statusColors: Record<string, string> = {
    submitted: '#2E7D5B',
    pending: '#E0A100',
    missing: '#E2E8F0',
  }

  const heatmapData: [number, number, number][] = []
  data.items.forEach((item) => {
    const x = data.dates.indexOf(item.date)
    const y = data.workpoints.indexOf(item.workpoint_name)
    const val = item.status === 'submitted' ? 3 : item.status === 'pending' ? 2 : 1
    if (x >= 0 && y >= 0) heatmapData.push([x, y, val])
  })

  const option = {
    tooltip: {
      formatter: (params: any) => {
        const item = data.items[params.dataIndex]
        if (!item) return ''
        const labels: Record<string, string> = { submitted: '已提交', pending: '待提交', missing: '未提交' }
        return `${item.workpoint_name}<br/>${item.date}<br/>状态: ${labels[item.status] || item.status}`
      },
    },
    grid: { left: 120, right: 20, top: 30, bottom: 60 },
    xAxis: {
      type: 'category',
      data: data.dates,
      splitArea: { show: true },
      axisLabel: { color: '#5A6675', fontSize: 11 },
    },
    yAxis: {
      type: 'category',
      data: data.workpoints,
      splitArea: { show: true },
      axisLabel: { color: '#5A6675', fontSize: 11 },
    },
    visualMap: {
      min: 1,
      max: 3,
      show: false,
      inRange: { color: ['#E2E8F0', '#E0A100', '#2E7D5B'] },
    },
    series: [
      {
        type: 'heatmap',
        data: heatmapData,
        label: { show: false },
        emphasis: { itemStyle: { shadowBlur: 10, shadowColor: 'rgba(0,0,0,0.5)' } },
      },
    ],
  }

  return <ReactECharts option={option} style={{ height }} />
}

export default SubmissionHeatmap
