/** InputBarChart — 投入柱状图 */
import React from 'react'
import ReactECharts from 'echarts-for-react'
import type { InputSummaryItem } from '../../types'
import ChartEmpty from './ChartEmpty'

interface Props {
  data: InputSummaryItem[]
  height?: number
}

const InputBarChart: React.FC<Props> = ({ data, height = 300 }) => {
  if (!data.length) return <ChartEmpty height={height} />
  const option = {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    legend: {
      data: ['人员', '机械'],
      textStyle: { color: '#5A6675' },
      bottom: 0,
    },
    grid: { left: 50, right: 20, top: 20, bottom: 50 },
    xAxis: {
      type: 'category',
      data: data.map((d) => d.workpoint_name),
      axisLabel: { color: '#5A6675', fontSize: 11, rotate: 15 },
    },
    yAxis: {
      type: 'value',
      axisLabel: { color: '#5A6675' },
      splitLine: { lineStyle: { color: '#E2E8F0' } },
    },
    series: [
      {
        name: '人员',
        type: 'bar',
        data: data.map((d) => d.personnel),
        itemStyle: { color: '#1565A0', borderRadius: [4, 4, 0, 0] },
        barWidth: '30%',
      },
      {
        name: '机械',
        type: 'bar',
        data: data.map((d) => d.machinery),
        itemStyle: { color: '#E07B39', borderRadius: [4, 4, 0, 0] },
        barWidth: '30%',
      },
    ],
  }

  return <ReactECharts option={option} style={{ height }} />
}

export default InputBarChart
