import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { Alert, Box, Button, Chip, Grid, Stack, Tab, Tabs, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField, Typography, useMediaQuery, useTheme } from '@mui/material'
import { compareMeasures, inputNumber, type ComparisonInput } from '../../utils/measuresComparison'
import type { DecisionComparison } from '../../api/measureDecisions'
import MeasureTradeoffSummary from './MeasureTradeoffSummary'
import { previewMeasureCost } from '../../utils/measureTradeoffs'

export interface ComparisonSelection { comparison: DecisionComparison; selectedOptionId: string; quantityBasis: 'frozen_task' | 'manual_assumption' }

interface Props {
  contextKey: string
  quantityUnit?: string | null
  remainingQuantity?: string | number | null
  workTaskName?: string
  canRegister: boolean
  canSelect?: boolean
  onSelect: (selection: ComparisonSelection) => void
  beforeFields?: ReactNode
  disabled?: boolean
}
type Draft = { id: string; name: string; productivity: string; preparation: string; mobilization: string; daily: string; basis: string }
const newDrafts = (): Draft[] => ['当前组织', '资源增配', '作业面调整'].map((name, index) => ({ id: String(index), name, productivity: '', preparation: '', mobilization: '', daily: '', basis: '' }))
const numberText = (value: string | number | null | undefined) => value != null && Number.isFinite(Number(value)) ? String(value) : ''
const decimalText = (value: string) => value.trim() || null
const showNumber = (value: number | null, suffix = '') => value === null ? '待补依据' : `${value.toLocaleString('zh-CN', { maximumFractionDigits: 2 })}${suffix}`

export default function MeasuresComparisonPanel({ contextKey, quantityUnit, remainingQuantity, workTaskName, canRegister, canSelect = true, onSelect, beforeFields, disabled = false }: Props) {
  const compact = useMediaQuery(useTheme().breakpoints.down('sm'))
  const [quantity, setQuantity] = useState(numberText(remainingQuantity))
  const [unit, setUnit] = useState(quantityUnit || '')
  const [manualQuantity, setManualQuantity] = useState(false)
  const [window, setWindow] = useState('')
  const [currency, setCurrency] = useState('')
  const [drafts, setDrafts] = useState(newDrafts)
  const [opened, setOpened] = useState(false)
  const [editing, setEditing] = useState('0')
  useEffect(() => {
    setWindow(''); setCurrency(''); setDrafts(newDrafts()); setEditing('0')
  }, [contextKey])
  useEffect(() => { setQuantity(numberText(remainingQuantity)); setUnit(quantityUnit || ''); setManualQuantity(false) }, [contextKey, quantityUnit, remainingQuantity])
  const input: ComparisonInput = useMemo(() => ({
    remainingQuantity: inputNumber(quantity), unit, availableShifts: inputNumber(window), currency,
    measures: drafts.map(d => ({ id: d.id, name: d.name.trim() || '未命名方案', productivity: inputNumber(d.productivity), preparationShifts: inputNumber(d.preparation), mobilizationCost: inputNumber(d.mobilization), incrementalCostPerShift: inputNumber(d.daily), basis: d.basis })),
  }), [quantity, unit, window, currency, drafts])
  const results = useMemo(() => compareMeasures(input), [input])
  const quantityBasis = !manualQuantity && remainingQuantity != null ? '所选施工任务在固定截点下的目标量减已批准净量' : '人工假设；保存时须说明数量依据'
  const structured: DecisionComparison = { remainingQuantity: decimalText(quantity), unit: unit.trim() || null, availableShifts: decimalText(window), currency: currency.trim() || null,
    measures: drafts.map(d => ({ id: d.id, name: d.name.trim() || '未命名方案', productivity: decimalText(d.productivity), preparationShifts: decimalText(d.preparation), mobilizationCost: decimalText(d.mobilization), incrementalCostPerShift: decimalText(d.daily), basis: d.basis.trim() })) }
  const validCount = results.filter(result => result.errors.length === 0).length
  const update = (id: string, field: keyof Draft, value: string) => setDrafts(rows => rows.map(row => row.id === id ? { ...row, [field]: value } : row))
  const windowResult = (result: (typeof results)[number]) => result.windowGap === null ? '窗口未判定' : result.windowGap > 0 ? <Chip size="small" color="warning" label={`超出 ${result.windowGap} 作业日`} /> : <Chip size="small" color="success" label="满足输入窗口" />
  const selectResult = (result: (typeof results)[number]) => <Button size="small" disabled={disabled || !canRegister || !canSelect || validCount < 2 || result.errors.length > 0} onClick={() => onSelect({ comparison: structured, selectedOptionId: result.assumption.id, quantityBasis: !manualQuantity && remainingQuantity != null ? 'frozen_task' : 'manual_assumption' })}>采用为处置草案</Button>
  return <Box sx={{ mt: 2, borderTop: '1px solid', borderColor: 'divider', pt: 2, minWidth: 0 }}>
    <Stack direction="row" justifyContent="space-between" alignItems="center" spacing={1}>
      <Box><Typography variant="subtitle1" fontWeight={700}>处置方案比较</Typography><Typography variant="body2" color="text.secondary">比较增配资源、调整作业面的时间与增量费用，再落实责任。</Typography></Box>
      <Button size="small" onClick={() => setOpened(value => !value)} aria-expanded={opened}>{opened ? '收起推演' : '开始比较'}</Button>
    </Stack>
    {opened && <Stack spacing={2} sx={{ mt: 2, minWidth: 0 }} component="fieldset" disabled={disabled} style={{ border: 0, padding: 0, marginInline: 0 }}>
      {beforeFields}
      <Alert severity="info">{workTaskName ? `${workTaskName}：` : ''}按你输入的有效生产率推演单项任务。作业日由现场确定，结果需结合P6日历与资源约束复核。</Alert>
      <Grid container spacing={1.5}>
        <Grid item xs={12} sm={4}><TextField fullWidth size="small" label="待完成数量" value={quantity} onChange={e => { setQuantity(e.target.value); setManualQuantity(true) }} inputProps={{ inputMode: 'decimal' }} helperText={quantityBasis} /></Grid>
        <Grid item xs={6} sm={2}><TextField fullWidth size="small" label="工程量单位" value={unit} onChange={e => { setUnit(e.target.value); setManualQuantity(true) }} /></Grid>
        <Grid item xs={6} sm={3}><TextField fullWidth size="small" label="可用作业日" value={window} onChange={e => setWindow(e.target.value)} inputProps={{ inputMode: 'numeric' }} helperText="留空则不判断时间窗口" /></Grid>
        <Grid item xs={12} sm={3}><TextField fullWidth size="small" label="费用币种" value={currency} onChange={e => setCurrency(e.target.value.toUpperCase())} inputProps={{ maxLength: 3 }} helperText="如 NGN、CNY；留空不算费用" /></Grid>
      </Grid>
      <MeasureTradeoffSummary contextKey={contextKey} options={results.map((result, index) => ({ id: result.assumption.id, name: result.assumption.name, days: result.totalShifts, cost: result.incrementalCost === null ? null : previewMeasureCost(drafts[index].mobilization, drafts[index].daily, result.productionShifts), currency: currency.trim() || null, valid: result.errors.length === 0 }))} />
      <Tabs value={editing} onChange={(_, value: string) => setEditing(value)} variant="scrollable" scrollButtons="auto" aria-label="编辑处置方案假设">{drafts.map(d => <Tab key={d.id} value={d.id} label={d.name || '未命名方案'} />)}</Tabs>
      {drafts.filter(d => d.id === editing).map(d => <Box key={d.id} sx={{ p: 1.5, border: '1px solid', borderColor: 'divider', borderRadius: 1 }}>
        <Grid container spacing={1.2}>
          <Grid item xs={12} sm={4}><TextField fullWidth size="small" label="方案名称" value={d.name} onChange={e => update(d.id, 'name', e.target.value)} inputProps={{ maxLength: 80 }} /></Grid>
          <Grid item xs={6} sm={4}><TextField fullWidth size="small" label={`有效生产率（${unit || '单位'}/作业日）`} value={d.productivity} onChange={e => update(d.id, 'productivity', e.target.value)} inputProps={{ inputMode: 'decimal' }} /></Grid>
          <Grid item xs={6} sm={4}><TextField fullWidth size="small" label="准备/调配作业日" value={d.preparation} onChange={e => update(d.id, 'preparation', e.target.value)} inputProps={{ inputMode: 'numeric' }} helperText="无准备时间时明确填0" /></Grid>
          <Grid item xs={6}><TextField fullWidth size="small" label="单次增量成本" value={d.mobilization} onChange={e => update(d.id, 'mobilization', e.target.value)} inputProps={{ inputMode: 'decimal' }} /></Grid>
          <Grid item xs={6}><TextField fullWidth size="small" label="每生产作业日增量成本" value={d.daily} onChange={e => update(d.id, 'daily', e.target.value)} inputProps={{ inputMode: 'decimal' }} /></Grid>
          <Grid item xs={12}><TextField fullWidth size="small" label="生产率、准备时间与资源可用性的依据" value={d.basis} onChange={e => update(d.id, 'basis', e.target.value)} inputProps={{ maxLength: 500 }} helperText="可填近期同工序实绩、班组承诺或待核假设；增配人数不自动等于生产率同比增加" /></Grid>
        </Grid>
      </Box>)}
      {compact ? <Stack spacing={1} role="region" aria-label="处置方案比较结果">{results.map(result => <Box key={result.assumption.id} data-testid={`measure-result-${result.assumption.id}`} sx={{ border: '1px solid', borderColor: 'divider', p: 1.25, minWidth: 0, overflowWrap: 'anywhere' }}>
        <Typography variant="subtitle2">{result.assumption.name}</Typography>
        {result.errors.length > 0 && <Typography variant="caption" color="text.secondary">{result.errors[0]}</Typography>}
        <Stack direction="row" gap={1} flexWrap="wrap" alignItems="center" sx={{ my: .75 }}><Typography variant="body2">任务需要 {showNumber(result.totalShifts, ' 作业日')}</Typography>{windowResult(result)}</Stack>
        <Stack direction="row" gap={1} flexWrap="wrap" justifyContent="space-between" alignItems="center"><Typography variant="body2">增量费用 {showNumber(result.incrementalCost, ` ${currency}`)}</Typography>{selectResult(result)}</Stack>
      </Box>)}</Stack> : <TableContainer sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 1 }}><Table size="small" aria-label="处置方案比较结果" sx={{ minWidth: 580 }}>
        <TableHead><TableRow><TableCell>方案</TableCell><TableCell>任务需要</TableCell><TableCell>与窗口比较</TableCell><TableCell>增量费用</TableCell><TableCell>决定</TableCell></TableRow></TableHead>
        <TableBody>{results.map(result => <TableRow key={result.assumption.id}>
          <TableCell><Typography variant="body2" fontWeight={600}>{result.assumption.name}</Typography>{result.errors.length > 0 && <Typography variant="caption" color="text.secondary">{result.errors[0]}</Typography>}</TableCell>
          <TableCell>{showNumber(result.totalShifts, ' 作业日')}</TableCell>
          <TableCell>{windowResult(result)}</TableCell>
          <TableCell>{showNumber(result.incrementalCost, ` ${currency}`)}</TableCell>
          <TableCell>{selectResult(result)}</TableCell>
        </TableRow>)}</TableBody>
      </Table></TableContainer>}
      {!canRegister && <Typography variant="body2" color="text.secondary">当前角色可比较方案；登记与派发由有权限的人员完成。</Typography>}
      {validCount < 2 && <Typography variant="caption" color="text.secondary">至少补齐两个有效方案后，再明确选择；未填写费用保留为未知。</Typography>}
      <Typography variant="caption" color="text.secondary">此表为输入预览；正式结果在保存后按原值重新核算并留存。</Typography>
      <Typography variant="caption" color="text.secondary">费用按单次增量＋每生产作业日增量×生产作业日计算，未包含其他间接费用。留空为未知；准备日不重复计入生产日费用。草案不会改写P6、批准实绩或审批结论。</Typography>
    </Stack>}
  </Box>
}
