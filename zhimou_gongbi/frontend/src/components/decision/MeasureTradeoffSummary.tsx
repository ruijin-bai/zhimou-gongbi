import { useState } from 'react'
import { Alert, Box, Chip, MenuItem, Stack, TextField, Typography } from '@mui/material'
import { explainMeasureTradeoffs, tradeoffCost, tradeoffDays, type TradeoffOption } from '../../utils/measureTradeoffs'

export default function MeasureTradeoffSummary({ contextKey, options, frozen = false }: { contextKey: string; options: TradeoffOption[]; frozen?: boolean }) {
  const [choice, setChoice] = useState({ contextKey, id: options[0]?.id || '' })
  const id = choice.contextKey === contextKey ? choice.id : options[0]?.id || ''
  const summary = explainMeasureTradeoffs(options, id)
  return <Box data-testid="measure-tradeoff-summary" sx={{ p: 1.5, border: '1px solid #D7E2ED', bgcolor: '#F7FAFC', borderRadius: 1, minWidth: 0 }}>
    <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5} justifyContent="space-between" alignItems={{ sm: 'center' }}>
      <Box><Typography variant="subtitle2">方案权衡 · {frozen ? '已保存输入推演' : '输入预览'}</Typography><Typography variant="caption" color="text.secondary">作业日包含准备与生产；比较相同任务输入范围，不代表已实现收益。</Typography></Box>
      <TextField select size="small" label="对照基准" value={summary.baseline?.id || ''} sx={{ minWidth: { sm: 160 } }} SelectProps={{ SelectDisplayProps: { 'aria-label': '对照基准', 'aria-labelledby': undefined } }} onChange={event => setChoice({ contextKey, id: event.target.value })}>
        {options.map(option => <MenuItem key={option.id} value={option.id}>{option.name}</MenuItem>)}
      </TextField>
    </Stack>
    {!summary.baselineValid && <Alert severity="info" sx={{ mt: 1 }}>基准方案缺少有效依据，差值未核定；请先补齐或明确选择其他基准。</Alert>}
    {summary.mixedCurrencies && <Alert severity="info" sx={{ mt: 1 }}>费用币种不同，未合并比较最低费用项。</Alert>}
    <Stack spacing={1} sx={{ mt: 1.5 }}>
      {options.map(option => { const difference = summary.differences.find(row => row.id === option.id)!; return <Box key={option.id} data-testid="measure-tradeoff-row" sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: 'minmax(120px, 1fr) 2fr' }, gap: .5, pb: 1, borderBottom: '1px solid #E2E8F0', overflowWrap: 'anywhere' }}>
        <Stack direction="row" gap={.5} flexWrap="wrap" alignItems="center"><Typography variant="body2" fontWeight={600}>{option.name}</Typography>{option.id === summary.baseline?.id && <Chip size="small" label="基准" variant="outlined" />}</Stack>
        <Box><Typography variant="body2">较基准：{tradeoffDays(difference.days)} · {tradeoffCost(difference.cost, difference.currency)}</Typography>
          {summary.validCount >= 2 && <Stack direction="row" gap={.5} flexWrap="wrap" sx={{ mt: .5 }}>{summary.fastestIds.includes(option.id) && <Chip size="small" variant="outlined" label="输入条件下用时最短" />}{summary.cheapestIds.includes(option.id) && <Chip size="small" variant="outlined" label="已知同币种费用最低" />}</Stack>}
        </Box>
      </Box> })}
    </Stack>
    <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>{summary.unknownCostCount ? `${summary.unknownCostCount} 个有效方案的费用无法比较，不能据此认定全体最低费用方案。` : '仅对同币种、已知增量费用作比较；未纳入的间接费用和资源约束需另核对。'}{frozen && '切换基准只改变此处解释，不修改原假设、选择理由或办理状态。'}</Typography>
  </Box>
}
