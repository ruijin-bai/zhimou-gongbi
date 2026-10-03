/** DataCompletenessAlert — 数据完整性预警
 *
 * 最危险的行为是「7 天只有 2 天日报却静默生成报表」：报表看起来完整，
 * 其实是拿残缺数据算出来的工程量和产值。缺报必须显眼，并可直接作为催办清单。
 */
import React from 'react'
import { Alert, AlertTitle, Box, Chip, Typography } from '@mui/material'

interface Props {
  periodLabel: string
  expectedDays?: number | null
  reportedDays?: number | null
  missingDates?: string[] | null
}

const DataCompletenessAlert: React.FC<Props> = ({ periodLabel, expectedDays, reportedDays, missingDates }) => {
  if (!expectedDays) return null

  const missing = missingDates || []
  const reported = reportedDays || 0

  if (missing.length === 0) {
    return (
      <Alert severity="success" sx={{ mb: 2, fontSize: 13 }}>
        {periodLabel}应报 {expectedDays} 天 / 实报 {reported} 天，日报数据完整。
      </Alert>
    )
  }

  return (
    <Alert severity="warning" sx={{ mb: 2, fontSize: 13 }}>
      <AlertTitle sx={{ fontWeight: 700, fontSize: 14 }}>
        {periodLabel}应报 {expectedDays} 天 / 实报 {reported} 天，缺报 {missing.length} 天
      </AlertTitle>
      <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5, mb: 1 }}>
        {missing.map((d) => (
          <Chip key={d} size="small" label={d.slice(5)} sx={{ bgcolor: '#FFF3E0', color: '#B26500', height: 20, fontSize: 11 }} />
        ))}
      </Box>
      <Typography variant="caption" sx={{ color: '#7A4B00', display: 'block' }}>
        缺报日期无日报，据此汇总的工程量、产值与完成度均不完整。请先催办补报，再据本报表上报或计量。
      </Typography>
    </Alert>
  )
}

export default DataCompletenessAlert
