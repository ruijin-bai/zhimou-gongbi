import { useState, type ReactNode } from 'react'
import { Box, Button, Chip, FormControlLabel, MenuItem, Pagination, Paper, Stack, Switch, TextField, Typography } from '@mui/material'
import type { EffectMeasurement, EffectStudy } from '../../api/effects'
import { effectQueueCounts, selectEffectRecords, type EffectQueueSelection } from '../../utils/effectRecordQueue'

const filters = { all: '全部记录', pending: '待独立复核', follow_up: '需补充或修订', accepted: '已独立通过', unsuccessful: '失败、拒答或未执行' } as const
interface Props { study: EffectStudy; records: EffectMeasurement[]; busy: boolean; participantName: (id: string) => string; renderRecord: (row: EffectMeasurement) => ReactNode }
export default function EffectRecordsQueue({ study, records, busy, participantName, renderRecord }: Props) {
  const [selection, setSelection] = useState<EffectQueueSelection>({ history: true, filter: 'all', pair: '', query: '' })
  const [page, setPage] = useState(1)
  const counts = effectQueueCounts(records, study), rows = selectEffectRecords(records, study, selection, participantName)
  const pages = Math.max(1, Math.ceil(rows.length / 5)), currentPage = Math.min(page, pages)
  const change = (next: Partial<EffectQueueSelection>) => { setSelection(old => ({ ...old, ...next })); setPage(1) }
  const pairs = [...new Set(records.map(row => row.pair_id))]
  return <Stack data-testid="effect-record-queue" spacing={1.5}>
    <Paper variant="outlined" sx={{ p: { xs: 1.5, sm: 2 }, minWidth: 0 }}><Stack spacing={1.5}>
      <Typography variant="subtitle2">实际尝试与精确复核</Typography>
      <Stack direction="row" gap={1} flexWrap="wrap" data-testid="effect-queue-counts">
        <Chip size="small" label={`当前尝试 ${counts.current}`} variant="outlined" />
        <Chip size="small" label={`待独立复核 ${counts.pending}`} variant="outlined" />
        <Chip size="small" label={`需补充或修订 ${counts.follow_up}`} variant="outlined" />
        <Chip size="small" label={`已独立通过 ${counts.accepted}`} variant="outlined" />
        <Chip size="small" label={`失败/拒答/未执行 ${counts.unsuccessful}`} variant="outlined" />
      </Stack>
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: 'minmax(180px, 1fr) minmax(180px, 1fr) 1.5fr' }, gap: 1 }}>
        <TextField id="effect-record-filter" select size="small" label="记录筛选" value={selection.filter} SelectProps={{ SelectDisplayProps: { 'aria-label': '记录筛选', 'aria-labelledby': undefined } }} disabled={busy} onChange={e => change({ filter: e.target.value as EffectQueueSelection['filter'] })}>{Object.entries(filters).map(([value, label]) => <MenuItem key={value} value={value}>{label}</MenuItem>)}</TextField>
        <TextField id="effect-pair-filter" select size="small" label="配对组" value={selection.pair} SelectProps={{ SelectDisplayProps: { 'aria-label': '配对组', 'aria-labelledby': undefined } }} disabled={busy} onChange={e => change({ pair: e.target.value })}><MenuItem value="">全部配对</MenuItem>{pairs.map(pair => <MenuItem key={pair} value={pair} sx={{ whiteSpace: 'normal', overflowWrap: 'anywhere' }}>{pair}</MenuItem>)}</TextField>
        <TextField size="small" label="查找配对或操作人" value={selection.query} disabled={busy} onChange={e => change({ query: e.target.value })} inputProps={{ maxLength: 200 }} />
      </Box>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} alignItems={{ sm: 'center' }} justifyContent="space-between">
        <FormControlLabel sx={{ mr: 0 }} control={<Switch size="small" checked={selection.history} disabled={busy} onChange={e => change({ history: e.target.checked })} />} label="显示历史修订" />
        <Button size="small" disabled={busy} onClick={() => change({ filter: 'all', pair: '', query: '' })}>清除筛选</Button>
      </Stack>
      <Typography variant="caption" color="text.secondary">状态概览统计当前版本；失败项可同时待复核。筛选不改变上方完整统计、采集分母或完整导出，历史修订保留 {counts.historical} 条。</Typography>
      <Typography variant="body2" data-testid="effect-queue-position">匹配 {rows.length} 条 · 显示 {rows.length ? (currentPage - 1) * 5 + 1 : 0}–{Math.min(currentPage * 5, rows.length)} 条</Typography>
    </Stack></Paper>
    {!records.length ? <Typography variant="body2" color="text.secondary">尚无尝试记录。{study.status === 'draft' ? '先完善并冻结协议。' : study.status === 'closed' ? '研究已结束，保留空队列。' : '参与人可记录人工或系统尝试，包括失败、拒答和未执行。'}</Typography>
      : !rows.length && <Typography variant="body2" color="text.secondary">没有匹配的记录，可清除筛选查看完整队列。</Typography>}
    {rows.slice((currentPage - 1) * 5, currentPage * 5).map(row => <Box key={row.id} data-testid="effect-record-card">{renderRecord(row)}</Box>)}
    {pages > 1 && <Pagination aria-label="尝试记录分页" count={pages} page={currentPage} disabled={busy} onChange={(_, value) => setPage(value)} size="small" sx={{ '& .MuiPagination-ul': { flexWrap: 'wrap' } }} />}
  </Stack>
}
