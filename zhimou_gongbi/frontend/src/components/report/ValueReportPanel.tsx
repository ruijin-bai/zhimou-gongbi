import React from 'react'
import { Alert, Box, Paper, Stack, Table, TableBody, TableCell, TableHead, TableRow, Typography } from '@mui/material'
import type { ReportValueSnapshot, ReportValuePeriod, ReportPhysicalSnapshot, ReportResourceObservations } from '../../types/reportValue'
import { reportDecimal } from '../../utils/reportValue'

const Amounts: React.FC<{ stats: ReportValuePeriod }> = ({ stats }) => <>
  {stats.amounts.length ? stats.amounts.map(row => <Box key={row.currency} sx={{ mb: 0.5 }}>
    <Typography fontWeight={600}>{row.amount == null ? '完整金额未知' : reportDecimal(row.amount)} {row.currency}</Typography>
    {row.amount == null && <Typography variant="caption" color="text.secondary">已知部分 {reportDecimal(row.known_subtotal)} {row.currency}；其余未提供或不能按该期间分解。</Typography>}
  </Box>) : <Typography variant="body2" color="text.secondary">未提供已批准产值记录</Typography>}
</>

const PeriodDetails: React.FC<{ label: string; period: ReportValuePeriod }> = ({ label, period }) => <Box sx={{ mt: 1 }}>
  <Typography fontWeight={600}>{label} · {period.start_date} 至 {period.end_date}</Typography>
  <Amounts stats={period} />
  {!!period.entries_without_price && <Typography variant="body2">{period.entries_without_price} 笔缺价或币种，完整金额不可算。</Typography>}
  {!!period.historical?.record_ids.length && <Typography variant="body2">采用 {period.historical.record_ids.length} 条原期间汇总；未拆成逐日记录。</Typography>}
  {period.historical?.overlapping_periods.map(row => <Typography key={row.id} variant="body2" sx={{ mt: 0.5 }}>原{row.granularity === 'month' ? '月' : row.granularity === 'year' ? '年' : '周'}汇总 {row.period_start} 至 {row.period_end}：{reportDecimal(row.amount)} {row.currency}。跨过本次边界，未均摊。</Typography>)}
  {period.historical?.source_conflicts.map(row => <Typography key={row.id} variant="body2" sx={{ mt: 0.5 }}>{row.scope_key} · {row.period_start} 至 {row.period_end}：原本期与开累差异 {reportDecimal(row.source_cumulative_delta)}；原金额保留，本期完整合计不可算。</Typography>)}
  {!!period.historical?.data_gaps.length && <Typography variant="body2">原期间覆盖或金额存在缺口，完整合计不可算；缺口保留在本版本来源。</Typography>}
</Box>

export const ValueReportPanel: React.FC<{ value: ReportValueSnapshot; type: 'weekly' | 'monthly' }> = ({ value, type }) => <Paper variant="outlined" sx={{ p: 2, mb: 2, minWidth: 0 }} data-testid="value-report-main">
  <Typography variant="subtitle1" fontWeight={700}>{type === 'weekly' ? '产值周报' : '产值月报'}</Typography>
  {value.report_context && <Typography variant="body2" data-testid="report-frozen-context">{value.report_context.project_name || '项目名称未提供'} · {value.report_context.timezone || '项目时区未配置'} · {value.report_context.source_mode === 'production' ? '业务环境' : value.report_context.source_mode === 'test' ? '测试环境' : value.report_context.source_mode === 'demo' ? '演示环境' : value.report_context.source_mode === 'synthetic' ? '合成环境' : '来源环境待核'}</Typography>}
  <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>{value.scope.start_date} 至 {value.scope.as_of} · 内部产值</Typography>
  <Box sx={{ overflowX: 'auto' }}><Table size="small" aria-label="本期年度开累产值">
    <TableHead><TableRow><TableCell>统计项</TableCell><TableCell>金额 / 币种</TableCell></TableRow></TableHead>
    <TableBody>
      <TableRow><TableCell>{type === 'weekly' ? '本周' : '本月'}已完成</TableCell><TableCell><Amounts stats={value.period} /></TableCell></TableRow>
      <TableRow><TableCell>{value.scope.as_of.slice(0, 4)}年度已完成</TableCell><TableCell><Amounts stats={value.annual} /></TableCell></TableRow>
      <TableRow><TableCell>项目开累</TableCell><TableCell><Amounts stats={value.cumulative} /></TableCell></TableRow>
    </TableBody>
  </Table></Box>
  <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>产值进度分母未配置时比例未知；成本、支付和业主认证未接入。</Typography>
  <Typography variant="caption" color="text.secondary" component="div">事实截点：{value.scope.fact_cutoff} UTC。发生日期与已知事实分别截取。</Typography>
  {value.opening_cutoff_date && <Typography variant="body2" sx={{ mt: 1 }}>{value.scope.as_of < value.opening_cutoff_date ? `本版截至早于接入期初 ${value.opening_cutoff_date}；开累采用原期间汇总，未拆成逐日工程量。` : `接入期初截至 ${value.opening_cutoff_date}；开累只增加截点后的净增量。`}</Typography>}
  {!!value.overlap_entry_ids.length && <Typography variant="body2" sx={{ mt: 0.5 }}>{value.overlap_entry_ids.length} 笔截点前记录已单列，不重复加入期初。</Typography>}
  <Box component="details" sx={{ mt: 1.5 }}><Typography component="summary" variant="body2" sx={{ cursor: 'pointer' }}>期间对账与限制</Typography>
    {value.report_context && <Typography variant="caption" component="div">编制时模板 {value.report_context.template_version} · 计算 {value.report_context.metric_version}</Typography>}
    <PeriodDetails label={type === 'weekly' ? '本周' : '本月'} period={value.period} />
    <PeriodDetails label="前一等长日期窗（参考）" period={value.previous_period} />
    {value.limits.map((text, index) => <Typography key={index} variant="caption" color="text.secondary" component="div" sx={{ mt: 0.5 }}>{text}</Typography>)}
  </Box>
</Paper>

export const ReportFactDetails: React.FC<{ value: ReportValueSnapshot; physical?: ReportPhysicalSnapshot | null; resources?: ReportResourceObservations | null }> = ({ value, physical, resources }) => <Stack spacing={2} data-testid="value-report-details">
  <Paper variant="outlined" sx={{ p: 2, minWidth: 0 }}>
    <Typography fontWeight={700} sx={{ mb: 1 }}>本期净工程量（分别计量）</Typography>
    {value.period.actuals?.length ? <Box sx={{ overflowX: 'auto' }}><Table size="small" aria-label="本期净工程量">
      <TableHead><TableRow><TableCell>施工任务</TableCell><TableCell align="right">净工程量</TableCell><TableCell>单位</TableCell></TableRow></TableHead>
      <TableBody>{value.period.actuals.map(row => <TableRow key={`${row.work_task_id}:${row.metric_code}:${row.unit}:${row.source_kind}`}>
        <TableCell>{row.work_task_name || row.work_task_id}<Typography variant="caption" component="div">{row.source_kind === 'real_capture' ? '现场批准记录' : '来源待核记录'}</Typography></TableCell>
        <TableCell align="right">{reportDecimal(row.net_quantity)}</TableCell><TableCell>{row.unit || '未知'}</TableCell>
      </TableRow>)}</TableBody>
    </Table></Box> : <Typography variant="body2" color="text.secondary">未提供本期任务工程量；有历史产值仍可出报。</Typography>}
    {!!value.opening?.quantity_totals.length && <Box sx={{ overflowX: 'auto', mt: 2 }}><Typography variant="body2" fontWeight={600}>项目任务开累（期初与净增分列）</Typography><Table size="small" aria-label="期初净增开累工程量"><TableHead><TableRow><TableCell>任务</TableCell><TableCell>单位</TableCell><TableCell>期初量</TableCell><TableCell>净增量</TableCell><TableCell>开累量</TableCell></TableRow></TableHead><TableBody>{value.opening.quantity_totals.map((row, index) => <TableRow key={`${row.work_task_id}:${row.unit}:${index}`}><TableCell sx={{ overflowWrap: 'anywhere' }}>{row.work_task_id}</TableCell><TableCell>{row.unit}</TableCell><TableCell>{reportDecimal(row.opening_quantity)}</TableCell><TableCell>{reportDecimal(row.net_increment ?? row.net_quantity)}</TableCell><TableCell>{reportDecimal(value.opening?.basis === 'actual_entries' ? row.net_quantity : row.cumulative_quantity)}</TableCell></TableRow>)}</TableBody></Table></Box>}
  </Paper>
  <Paper variant="outlined" sx={{ p: 2 }}>
    <Typography fontWeight={700} sx={{ mb: 1 }}>项目级物理进度（独立口径）</Typography>
    {physical ? <>
      <Typography variant="body2">截至 {physical.as_of}：实际 {reportDecimal(physical.actual_percent)}{physical.actual_percent == null ? '' : '%'}；已知范围 {reportDecimal(physical.known_subscope_percent)}{physical.known_subscope_percent == null ? '' : '%'}，权重覆盖 {reportDecimal(physical.coverage_percent)}{physical.coverage_percent == null ? '' : '%'}。</Typography>
      <Typography variant="body2">同日对照 {physical.comparison_as_of || '未提供'}：实际 {reportDecimal(physical.comparison_actual_percent)}{physical.comparison_actual_percent == null ? '' : '%'}，计划 {reportDecimal(physical.planned_percent)}{physical.planned_percent == null ? '' : '%'}，偏差 {reportDecimal(physical.gap_pp)}{physical.gap_pp == null ? '' : ' 个百分点'}。</Typography>
      <Typography variant="caption" color="text.secondary">{physical.basis ? `基线 ${physical.basis.baseline_ref} · 权重版本 ${physical.basis.version_number}` : '权重/计划未配置，物理比例未知；不影响产值主报。'}</Typography>
    </> : <Typography variant="body2" color="text.secondary">未提供物理进度基准，不影响产值主报。</Typography>}
  </Paper>
  <Paper variant="outlined" sx={{ p: 2, minWidth: 0 }}>
    <Typography fontWeight={700} sx={{ mb: 1 }}>可选资源观察</Typography>
    {resources?.records.length ? <>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>{resources.record_count} 条填报，涉及 {resources.reported_dates} 个日期；同日记录可能重叠，不合计人天或台班。</Typography>
      <Box sx={{ overflowX: 'auto' }}><Table size="small" aria-label="逐条资源观察"><TableHead><TableRow><TableCell>日期 / 来源版本</TableCell><TableCell>人员</TableCell><TableCell>机械</TableCell><TableCell>材料原文</TableCell></TableRow></TableHead>
        <TableBody>{resources.records.map((row, index) => <TableRow key={row.daily_log_id || index}>
          <TableCell>{row.date}<Typography variant="caption" component="div">{row.daily_log_id?.slice(0, 8)} · v{row.version ?? '未知'}</Typography></TableCell>
          <TableCell>{row.personnel_count == null ? '人数未提供' : `${row.personnel_count} 人（观察）`}<Typography variant="body2">{row.personnel_text || ''}</Typography></TableCell>
          <TableCell>{row.machinery_count == null ? '台数未提供' : `${row.machinery_count} 台（观察）`}<Typography variant="body2">{row.machinery_text || ''}</Typography></TableCell>
          <TableCell>{row.materials_text || '未提供'}</TableCell>
        </TableRow>)}</TableBody></Table></Box>
    </> : <Typography variant="body2" color="text.secondary">资源未填；不能据此称0人或0台，不影响产值报告。</Typography>}
  </Paper>
  {!!value.data_gaps.length && <Alert severity="info">部分历史范围、年度分配或任务期初量未提供；产值主表逐项保留未知和已知小计。</Alert>}
</Stack>
