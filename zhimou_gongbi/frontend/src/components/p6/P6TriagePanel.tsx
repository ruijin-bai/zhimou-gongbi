import { useState } from 'react'
import { Alert, Box, Button, Chip, MenuItem, Stack, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField, Typography } from '@mui/material'
import type { TriageRow } from '../../utils/p6Triage'

const filters = { needed: '需核查作业', overdue: '逾期未完成', missing: '实绩依据不足', watch: '计划关注', all: '全部作业' }
export default function P6TriagePanel({ rows, warning, selectedId, disabled, onSelect }: { rows: TriageRow[]; warning: string; selectedId?: string; disabled: boolean; onSelect: (id: string) => void }) {
  const [query, setQuery] = useState(''), [filter, setFilter] = useState<keyof typeof filters>('needed'), [page, setPage] = useState(0)
  const filtered = rows.filter(row => (filter === 'all' || filter === 'needed' ? filter === 'all' || ['overdue', 'missing', 'watch'].includes(row.category) : row.category === filter) && `${row.task.task_code} ${row.task.task_name} ${row.task.wbs_path}`.toLowerCase().includes(query.trim().toLowerCase()))
  const last = Math.max(0, Math.ceil(filtered.length / 5) - 1), current = Math.min(page, last)
  return <Box aria-label="优先核查清单" sx={{ border: '1px solid', borderColor: 'divider', p: 1.25, mb: 2, minWidth: 0 }}>
    <Typography variant="subtitle2">优先核查清单</Typography>
    <Typography variant="caption" color="text.secondary">按当前截点的逾期状态与P6导出标记排序；不是延误概率或正式关键路径重算。点击作业进入同版本研判。</Typography>
    {warning && <Alert severity="warning" sx={{ mt: 1 }}>{warning}</Alert>}
    <Stack direction="row" gap={.75} flexWrap="wrap" sx={{ my: 1 }}>
      <Chip size="small" variant="outlined" label={warning ? '逾期未核定' : `逾期 ${rows.filter(r => r.category === 'overdue').length}`} />
      <Chip size="small" variant="outlined" label={`${warning ? '待核作业' : '待补依据'} ${rows.filter(r => r.category === 'missing').length}`} />
      <Chip size="small" variant="outlined" label={warning ? '关键性未核定' : `计划关注 ${rows.filter(r => r.category === 'watch').length}`} />
    </Stack>
    <Stack direction={{ xs: 'column', sm: 'row' }} gap={1}>
      <TextField fullWidth size="small" label="查找核查作业" value={query} disabled={disabled} onChange={e => { setQuery(e.target.value); setPage(0) }} />
      <TextField select size="small" label="核查分类" value={filter} disabled={disabled} SelectProps={{ inputProps: { 'aria-label': '核查分类' } }} sx={{ minWidth: 160 }} onChange={e => { setFilter(e.target.value as keyof typeof filters); setPage(0) }}>{Object.entries(filters).map(([id,label]) => <MenuItem key={id} value={id}>{label}</MenuItem>)}</TextField>
    </Stack>
    <TableContainer sx={{ mt: 1 }}><Table size="small" aria-label="优先核查作业" sx={{ tableLayout: 'fixed' }}>
      <TableHead><TableRow><TableCell sx={{ width: '45%' }}>作业</TableCell><TableCell>核查重点</TableCell></TableRow></TableHead>
      <TableBody>{filtered.slice(current * 5, current * 5 + 5).map(row => <TableRow key={row.task.id} selected={selectedId === row.task.id}>
        <TableCell sx={{ verticalAlign: 'top', overflowWrap: 'anywhere', px: 1 }}><Button size="small" disabled={disabled} aria-label={`核查 ${row.task.task_code} · ${row.task.task_name || '作业名称待核'}`} onClick={() => onSelect(row.task.id)} sx={{ textAlign: 'left', justifyContent: 'flex-start', minWidth: 0, p: 0, overflowWrap: 'anywhere' }}>{row.task.task_code} · {row.task.task_name || '作业名称待核'}</Button><Typography variant="caption" color="text.secondary" display="block">计划完成 {row.task.planned_end || '未取得'}</Typography></TableCell>
        <TableCell sx={{ verticalAlign: 'top', overflowWrap: 'anywhere', px: 1 }}><Typography variant="body2">{row.label}</Typography><Typography variant="caption" color="text.secondary" display="block">{row.marker}</Typography></TableCell>
      </TableRow>)}</TableBody>
    </Table></TableContainer>
    {!filtered.length && <Typography variant="body2" color="text.secondary" sx={{ py: 1 }}>{query.trim() ? '未找到匹配作业，请调整搜索或分类。' : '当前分类没有作业；可查看全部作业，不据此认定没有风险。'}</Typography>}
    <Stack direction="row" gap={1} alignItems="center" justifyContent="flex-end" flexWrap="wrap" sx={{ mt: 1 }}><Typography variant="caption">{filtered.length} 项 · 第 {current + 1}/{last + 1} 页</Typography><Button size="small" disabled={disabled || current === 0} onClick={() => setPage(current - 1)}>上一页核查</Button><Button size="small" disabled={disabled || current === last} onClick={() => setPage(current + 1)}>下一页核查</Button></Stack>
    {selectedId && !filtered.some(row => row.task.id === selectedId) && <Typography variant="caption" color="text.secondary">当前研判作业不在此筛选中；筛选不会改换已打开的作业。</Typography>}
  </Box>
}
