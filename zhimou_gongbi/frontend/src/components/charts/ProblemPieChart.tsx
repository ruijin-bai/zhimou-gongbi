/** ProblemPieChart — 问题分布饼图 */
import React from 'react'
import ReactECharts from 'echarts-for-react'
import type { IssueItem } from '../../types'
import ChartEmpty from './ChartEmpty'

interface Props {
  data: IssueItem[]
  height?: number
}

const ProblemPieChart: React.FC<Props> = ({ data, height = 300 }) => {
  if (!data.length) return <ChartEmpty height={height} />
  const colors = ['#1565A0', '#E07B39', '#2E7D5B', '#C0392B', '#E0A100', '#3D83BD']

  const option = {
    tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
    legend: {
      orient: 'vertical',
      right: 10,
      top: 'center',
      textStyle: { color: '#5A6675', fontSize: 12 },
    },
    series: [
      {
        type: 'pie',
        radius: ['40%', '70%'],
        center: ['40%', '50%'],
        avoidLabelOverlap: false,
        itemStyle: { borderRadius: 6, borderColor: '#FFFFFF', borderWidth: 2 },
        label: { show: false },
        emphasis: {
          label: { show: true, fontSize: 14, fontWeight: 'bold', color: '#1F2933' },
        },
        data: data.map((item, idx) => ({
          name: item.category,
          value: item.count,
          itemStyle: { color: colors[idx % colors.length] },
        })),
      },
    ],
  }

  return <ReactECharts option={option} style={{ height }} />
}

export default ProblemPieChart
