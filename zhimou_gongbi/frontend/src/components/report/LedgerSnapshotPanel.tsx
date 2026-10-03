import React from 'react'
import { Alert, Box, Chip, Paper, Stack, Table, TableBody, TableCell, TableHead, TableRow, Typography } from '@mui/material'
import type { ReportLedgerSnapshot, ReportLedgerStatistics } from '../../types'

const value = (number: number | string | null | undefined) => {
  if (number == null || number === '' || !Number.isFinite(Number(number))) return '未知'
  return Number(number).toLocaleString('zh-CN', { maximumFractionDigits: 6 })
}
const SOURCE_LABELS: Record<string, string> = { historical: '历史实绩', demo: '演示', synthetic: '合成测试', legacy_unknown: '来源未知' }
const source = (kind: string) => SOURCE_LABELS[kind] || kind

const Period: React.FC<{ label: string; stats: ReportLedgerStatistics }> = ({ label, stats }) => <Paper variant="outlined" sx={{ p: 1.5, mb: 1.5 }}>
  <Stack direction="row" alignItems="center" gap={1} flexWrap="wrap" sx={{ mb: 1 }}><Typography fontWeight={700}>{label}</Typography><Chip size="small" variant="outlined" label={`${stats.entry_count} 笔实绩`} /></Stack>
  {!stats.entry_count && <Alert severity="info">无已发布实绩；数量和金额未知。</Alert>}
  {!!stats.actuals.length && <Box sx={{ overflowX: 'auto' }}><Table size="small" aria-label={`${label}工程量分组`}>
    <TableHead><TableRow><TableCell>施工任务 / 计量项</TableCell><TableCell>来源类别</TableCell><TableCell align="right">净工程量</TableCell><TableCell>单位</TableCell></TableRow></TableHead>
    <TableBody>{stats.actuals.map(row => <TableRow key={`${row.work_task_id}:${row.metric_code}:${row.unit}:${row.source_kind}`}>
      <TableCell><Typography variant="body2">{row.work_task_name || row.work_task_id}</Typography><Typography variant="caption" color="text.secondary">{row.metric_code} · {row.work_task_id}</Typography></TableCell>
      <TableCell>{source(row.source_kind)}</TableCell><TableCell align="right">{value(row.net_quantity)}</TableCell><TableCell>{row.unit || '未知'}</TableCell>
    </TableRow>)}</TableBody>
  </Table></Box>}
  <Stack spacing={0.5} sx={{ mt: 1 }}>
    <Typography variant="body2" fontWeight={600}>金额按币种与来源分组</Typography>
    {stats.amounts.length ? stats.amounts.map(row => <Typography variant="body2" key={`${row.currency}:${row.source_kind}`}>{value(row.amount)} {row.currency || '币种未知'} · {source(row.source_kind)}</Typography>) : <Typography variant="body2" color="text.secondary">金额未知</Typography>}
    {!!stats.entries_without_price && <Alert severity="warning">{stats.entries_without_price} 笔实绩缺少单价或币种；有价部分单列，完整金额未知。</Alert>}
    {!!stats.approved_logs_without_ledger?.length && <Box component="details"><Typography component="summary" variant="body2" color="text.secondary" sx={{ cursor: 'pointer' }}>旧批准未入账：{stats.approved_logs_without_ledger.length} 份，未并入工程量和金额</Typography><Box sx={{ mt: 0.5, overflowWrap: 'anywhere' }}>{stats.approved_logs_without_ledger.map(log => <Typography key={log.id} variant="caption" component="div">{log.id} · {source(log.source_kind)} · {log.reason}</Typography>)}</Box></Box>}
  </Stack>
</Paper>

const LedgerSnapshotPanel: React.FC<{ snapshot: ReportLedgerSnapshot }> = ({ snapshot }) => <Box data-testid="report-ledger-snapshot" sx={{ minWidth: 0 }}>
  <Paper variant="outlined" sx={{ p: 1.5, mb: 1.5, overflowWrap: 'anywhere' }}>
    <Typography fontWeight={700}>本版本账本统计</Typography>
    <Typography variant="body2" color="text.secondary">发生日期：{snapshot.scope.start_date} 至 {snapshot.scope.as_of}</Typography>
    <Typography variant="body2" color="text.secondary">事实截点：{snapshot.scope.fact_cutoff}</Typography>
    <Typography variant="body2" color="text.secondary">口径：{snapshot.metric_version} · {snapshot.basis}</Typography>
    <Typography variant="body2" sx={{ mt: 1 }}>工程量按施工任务、计量项、单位、来源分别列示；金额按币种和来源列示。不同分组不合成一个工程量。</Typography>
    <Typography variant="caption" color="text.secondary">{snapshot.resource_basis || '人员和文字口径以该版本冻结日报为准。'}</Typography>
    <Box component="details" sx={{ mt: 1 }}><Typography component="summary" variant="caption" sx={{ cursor: 'pointer' }}>统计内容标识与缺失来源</Typography><Typography variant="caption" component="div">SHA256：{snapshot.content_sha256 || '未提供，无法核验'}</Typography>{snapshot.missing_sources?.map(item => <Typography key={`${item.source_kind}:${item.source_id}`} variant="caption" component="div">来源缺失：{item.source_kind} · {item.source_id}</Typography>)}</Box>
  </Paper>
  <Period label="本期" stats={snapshot.period} />
  <Period label="累计" stats={snapshot.cumulative} />
  <Box component="details" sx={{ mb: 2 }}><Typography component="summary" variant="body2" sx={{ cursor: 'pointer', mb: 1 }}>上期对照（同一事实截点）</Typography><Period label="上期" stats={snapshot.previous_period} /></Box>
  <Paper variant="outlined" sx={{ p: 1.5, mb: 2 }}>
    <Typography fontWeight={700} sx={{ mb: 1 }}>冻结 P6 计划对照</Typography>
    <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>{snapshot.p6?.import ? `导入批次：${snapshot.p6.import.file_name || snapshot.p6.import.id}` : '截点前无 P6 导入；计划偏差未知。'}</Typography>
    {snapshot.p6?.items?.map(item => <Box key={item.p6_task_id} sx={{ borderTop: '1px solid', borderColor: 'divider', pt: 1, mt: 1 }}>
      <Typography variant="body2" fontWeight={600}>{item.task_code || item.p6_task_id} · {item.task_name || '未命名作业'}</Typography>
      <Typography variant="body2">确认目标：{value(item.planned_quantity)} {item.quantity_unit || '单位未知'} · 已批准实绩：{value(item.actual_quantity)} {item.quantity_unit || '单位未知'}</Typography>
      <Typography variant="body2">确认目标完成比例：{value(item.actual_percent)}{item.actual_percent == null ? '' : '%'} · 日期线性参考：{value(item.planned_percent)}{item.planned_percent == null ? '' : '%'}</Typography>
      {item.mappings?.map(mapping => <Typography key={mapping.work_task_id} variant="caption" component="div" sx={{ overflowWrap: 'anywhere' }}>任务 {mapping.work_task_id} · 显式分配比例 {value(mapping.allocation_ratio * 100)}%</Typography>)}
      {item.actual_groups?.map((row, index) => <Typography key={index} variant="caption" component="div">实绩分组：{value(row.net_quantity)} {row.unit || '单位未知'} · {row.metric_code} · {source(row.source_kind)}</Typography>)}
      {item.amounts?.map(row => <Typography key={`${row.currency}:${row.source_kind}`} variant="caption" component="div">金额分组：{value(row.amount)} {row.currency || '币种未知'} · {source(row.source_kind)}</Typography>)}
      <Typography variant="caption" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>{item.note || '计划曲线偏差与完工预测未知。'}</Typography>
    </Box>)}
    {snapshot.p6?.notes?.map((note, index) => <Typography key={index} variant="caption" component="div" sx={{ mt: 0.5 }}>{note}</Typography>)}
  </Paper>
  {snapshot.limits?.map((limit, index) => <Typography key={index} variant="caption" color="text.secondary" component="div">{limit}</Typography>)}
</Box>

export default LedgerSnapshotPanel
