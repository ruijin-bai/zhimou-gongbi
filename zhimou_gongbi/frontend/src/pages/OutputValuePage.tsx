/** OutputValuePage — 截点内的任务实绩账本，币种与来源分别核对。 */
import React, { useEffect, useMemo, useRef, useState } from 'react'
import {
  Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Checkbox, Chip,
  CircularProgress, FormControlLabel, Pagination, Paper, Stack, TextField, Typography,
} from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { useNavigate, useSearchParams } from 'react-router-dom'
import ReturnToContext from '../components/common/ReturnToContext'
import PageHeader from '../components/common/PageHeader'
import { workpointsApi } from '../api/workpoints'
import type { LedgerAmountGroup, LedgerOutputValueScope, LedgerOutputValueSummary } from '../api/workpoints'
import { useProject } from '../store/ProjectContext'
import { SOURCE_KIND_LABELS } from '../utils/constants'
import type { SourceKind } from '../types'

const PAGE_SIZE = 12
const numberText = (value: number | string | null | undefined, money = false) => {
  if (value == null || value === '' || !Number.isFinite(Number(value))) return '未取得'
  return new Intl.NumberFormat('zh-CN', { maximumFractionDigits: money ? 2 : 3, minimumFractionDigits: money ? 2 : 0 }).format(Number(value))
}
const sourceLabel = (kind: string) => SOURCE_KIND_LABELS[kind as SourceKind] || '来源待核'
const reasons: Record<string, string> = { task_unbound: '尚未关联计量任务', quantity_unknown: '工程量未记录', not_published: '尚未形成账本记录' }
const cutoffText = (value?: string | null) => value ? `${value.replace('T', ' ').replace(/Z$/, '')} UTC` : '不限入账截点'
const AmountRows: React.FC<{ rows?: LedgerAmountGroup[]; label: string }> = ({ rows = [], label }) => <Stack component="ul" aria-label={label} sx={{ p: 0, m: 0, listStyle: 'none' }}>
  {rows.map((row, index) => <Stack component="li" key={`${row.currency}:${row.source_kind}:${index}`} direction={{ xs: 'column', sm: 'row' }} spacing={1} justifyContent="space-between" alignItems={{ sm: 'center' }} sx={{ py: 1, borderTop: index ? '1px solid' : undefined, borderColor: 'divider' }}>
    <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap><Typography variant="body2" fontWeight={700}>{row.currency || '币种未记录'}</Typography><Chip size="small" label={sourceLabel(row.source_kind)} variant="outlined" /></Stack>
    <Typography variant="body1" fontWeight={700} sx={{ fontVariantNumeric: 'tabular-nums' }}>{numberText(row.amount, true)}</Typography>
  </Stack>)}
</Stack>

const OutputValuePage: React.FC<{ embedded?: boolean }> = ({ embedded = false }) => {
  const { currentProject, projectKey } = useProject()
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const focusedWorkpoint = params.get('workpoint_id')
  const initialDay = params.get('as_of') || params.get('date') || ''
  const [asOf, setAsOf] = useState(/^\d{4}-\d{2}-\d{2}$/.test(initialDay) ? initialDay : '')
  const [factCutoff, setFactCutoff] = useState('')
  const [applied, setApplied] = useState<LedgerOutputValueScope>(() => ({ as_of: /^\d{4}-\d{2}-\d{2}$/.test(initialDay) ? initialDay : undefined }))
  const [reload, setReload] = useState(0)
  const [data, setData] = useState<LedgerOutputValueSummary | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [query, setQuery] = useState('')
  const [showAll, setShowAll] = useState(false)
  const [page, setPage] = useState(1)
  const [historyPage, setHistoryPage] = useState(1)
  const scope = useRef('')
  const projectId = currentProject?.id || ''
  scope.current = `${projectId}:${projectKey}:${applied.as_of || ''}:${applied.fact_cutoff || ''}:${reload}`

  useEffect(() => {
    let alive = true
    const key = scope.current
    const fresh = () => alive && scope.current === key
    setData(null); setError(''); setPage(1); setHistoryPage(1)
    if (!projectId) { setLoading(false); return () => { alive = false } }
    setLoading(true)
    // 查全量清单后本地收纳空节点，避免不可比较的量或多币种金额被当作空记录。
    workpointsApi.getOutputValueSummary(projectId, true, applied)
      .then(res => {
        if (!fresh()) return
        if (!res.data || res.data.basis !== 'actual_entries') { setError('未取得任务实绩账本口径，请更新服务后重试。'); return }
        setData(res.data)
      })
      .catch((err: any) => { if (fresh()) setError(err?.message || '账本金额加载失败，请重试。') })
      .finally(() => { if (fresh()) setLoading(false) })
    return () => { alive = false }
  }, [projectId, projectKey, applied, reload])
  useEffect(() => { setPage(1) }, [query, focusedWorkpoint, showAll])

  const updateQuery = () => {
    setApplied({ as_of: asOf || undefined, fact_cutoff: factCutoff ? `${factCutoff}${factCutoff.length === 16 ? ':00' : ''}Z` : undefined })
    setReload(value => value + 1)
  }
  const filtered = useMemo(() => (data?.items || []).filter(item =>
    (!focusedWorkpoint || item.id === focusedWorkpoint)
    && (!query.trim() || item.name.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()))
    && (showAll || !!item.actuals?.length || !!item.amounts?.length)
  ), [data, focusedWorkpoint, query, showAll])
  const pageCount = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const pageItems = filtered.slice((Math.min(page, pageCount) - 1) * PAGE_SIZE, Math.min(page, pageCount) * PAGE_SIZE)
  const history = data?.approved_logs_without_ledger || []
  const historyCount = Math.max(1, Math.ceil(history.length / PAGE_SIZE))
  const historyItems = history.slice((Math.min(historyPage, historyCount) - 1) * PAGE_SIZE, Math.min(historyPage, historyCount) * PAGE_SIZE)
  const returnTo = `/project-control/progress-value${params.size ? `?${params.toString()}` : ''}`
  const action = <Button variant="contained" disabled={loading || !projectId} onClick={updateQuery}>{loading ? '查询中…' : '更新查询'}</Button>

  return <Box>
    <ReturnToContext />
    {!embedded ? <PageHeader title="产值对账" subtitle="按发生日与入账截点核对任务实绩，币种和来源分别列出。账本金额不等同于业主计量认证。" action={action} /> : <Box sx={{ mb: 2 }}>{action}</Box>}
    <Paper variant="outlined" sx={{ p: 2, mb: 2 }}>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
        <TextField size="small" type="date" label="施工发生截止日" value={asOf} onChange={event => setAsOf(event.target.value)} InputLabelProps={{ shrink: true }} helperText="留空查询全部发生日期" sx={{ flex: 1, minWidth: 0 }} />
        <TextField size="small" type="datetime-local" label="入账截点（UTC）" value={factCutoff} onChange={event => setFactCutoff(event.target.value)} InputLabelProps={{ shrink: true }} helperText="以 UTC 输入，留空查询全部入账记录" sx={{ flex: 1, minWidth: 0 }} />
      </Stack>
      <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>当前查询：{applied.as_of ? `发生日期截至 ${applied.as_of}` : '全部发生日期'} · {cutoffText(applied.fact_cutoff)}。修改条件后点击“更新查询”。</Typography>
    </Paper>
    {!projectId && <Alert severity="info">请先选择项目，再核对账本金额。</Alert>}
    {loading && <Stack direction="row" alignItems="center" spacing={1} sx={{ py: 3 }}><CircularProgress size={22} /><Typography>正在读取任务实绩账本…</Typography></Stack>}
    {error && <Alert severity="error" action={<Button color="inherit" onClick={() => setReload(value => value + 1)}>重试查询</Button>} sx={{ mb: 2 }}>{error}</Alert>}
    {data && <>
      <Paper variant="outlined" sx={{ p: 2, mb: 2 }}>
        <Typography component="h2" variant="h6" fontWeight={700}>已入账金额</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5, mb: 1 }}>以下按币种与来源分别归集，不跨币种或来源计算总金额。</Typography>
        {data.amounts?.length ? <AmountRows rows={data.amounts} label="项目账本金额分组" /> : <Alert severity="info">当前截点未取得可计算金额；已有实绩缺量价或历史资料未入账时，也不会显示为零产值。</Alert>}
      </Paper>
      {history.length > 0 && <Paper variant="outlined" sx={{ p: 2, mb: 2 }}>
        <Typography component="h2" variant="subtitle1" fontWeight={700}>历史资料未归入实绩账本</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>已有 {history.length} 份批准日报尚未形成可归集的任务实绩。请逐条回查，不将它们混入账本数量或金额。</Typography>
        <Stack component="ul" aria-label="未入账历史日报" sx={{ listStyle: 'none', m: 0, p: 0 }}>
          {historyItems.map((record, index) => <Stack component="li" key={record.id} direction={{ xs: 'column', sm: 'row' }} spacing={1} alignItems={{ sm: 'center' }} sx={{ py: 1, borderTop: index ? '1px solid' : undefined, borderColor: 'divider' }}>
            <Box sx={{ flex: 1 }}><Typography variant="body2">{reasons[record.reason] || '归集原因待核'}</Typography><Typography variant="caption" color="text.secondary">{sourceLabel(record.source_kind)}</Typography></Box>
            <Button size="small" aria-label={`查看未入账日报 ${record.id}`} onClick={() => navigate(`/daily-logs/${record.id}?from=${encodeURIComponent(returnTo)}`)}>查看日报</Button>
          </Stack>)}
        </Stack>
        {historyCount > 1 && <Pagination aria-label="历史资料分页" size="small" count={historyCount} page={Math.min(historyPage, historyCount)} onChange={(_, value) => setHistoryPage(value)} sx={{ mt: 1 }} />}
      </Paper>}
      {focusedWorkpoint && <Alert severity="info" action={<Button color="inherit" onClick={() => { const next = new URLSearchParams(params); next.delete('workpoint_id'); setParams(next) }}>查看全部分项</Button>} sx={{ mb: 2 }}>下方明细限定为来源页面指定的分项；上方金额分组仍按全项目展示。</Alert>}
      <Paper variant="outlined" sx={{ p: 2, mb: 2 }}>
        <Typography component="h2" variant="h6" fontWeight={700}>分项账本明细</Typography>
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} alignItems={{ sm: 'center' }} sx={{ my: 1.5 }}>
          <TextField size="small" label="搜索分项" value={query} onChange={event => setQuery(event.target.value)} sx={{ flex: 1, minWidth: 0 }} />
          <FormControlLabel control={<Checkbox checked={showAll} onChange={event => setShowAll(event.target.checked)} />} label="显示全部清单节点" sx={{ mr: 0 }} />
        </Stack>
        <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 1 }}>匹配 {filtered.length} 项 · 每页 {PAGE_SIZE} 项</Typography>
        <Stack spacing={1.5}>
          {pageItems.map(item => <Box key={item.id} sx={{ p: 1.5, border: 1, borderColor: 'divider', borderRadius: 1 }}>
            <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" spacing={1}>
              <Typography variant="subtitle1" fontWeight={700} sx={{ overflowWrap: 'anywhere' }}>{item.name}</Typography>
              <Button size="small" sx={{ flexShrink: 0, alignSelf: 'flex-start' }} onClick={() => navigate(`/project-control/ledger?workpoint_id=${item.id}&from=${encodeURIComponent(returnTo)}`)}>查看分项台账</Button>
            </Stack>
            {item.amounts?.length ? <AmountRows rows={item.amounts} label={`${item.name}金额分组`} /> : <Typography variant="body2" color="text.secondary" sx={{ py: 1 }}>尚无可计算的账本金额</Typography>}
            {!!item.entries_without_price && <Alert severity="warning" sx={{ my: 1 }}>有 {item.entries_without_price} 条账本记录缺少单价或币种，金额尚未计算；以下数量仍按任务、单位和来源分别列出。</Alert>}
            <Accordion disableGutters elevation={0} sx={{ borderTop: 1, borderColor: 'divider', '&:before': { display: 'none' } }}>
              <AccordionSummary expandIcon={<ExpandMoreIcon />} sx={{ px: 0 }}><Typography variant="body2" fontWeight={600}>计量与清单参考</Typography></AccordionSummary>
              <AccordionDetails sx={{ px: 0, pt: 0 }}>
                {item.actuals?.length ? <Stack component="ul" aria-label={`${item.name}计量分组`} sx={{ listStyle: 'none', p: 0, m: 0 }}>
                  {item.actuals.map((actual, index) => <Box component="li" key={`${actual.work_task_id}:${actual.metric_code}:${actual.unit}:${actual.source_kind}:${index}`} sx={{ py: 1, borderBottom: 1, borderColor: 'divider' }}>
                    <Typography variant="body2" fontWeight={600}>{actual.metric_code === 'quantity' ? '工程量' : actual.metric_code}：{numberText(actual.net_quantity)} {actual.unit || '单位未记录'}</Typography>
                    <Typography variant="caption" color="text.secondary" sx={{ display: 'block', overflowWrap: 'anywhere' }}>{sourceLabel(actual.source_kind)} · 任务 {actual.work_task_id}</Typography>
                  </Box>)}
                </Stack> : <Typography variant="body2" color="text.secondary">此节点尚无可归集的任务实绩；历史批准日报请在上方回查。</Typography>}
                <Typography variant="body2" color="text.secondary" sx={{ mt: 1.5 }}>清单金额：{numberText(item.contract_value, true)} · 币种待核，不用于产值完成率。</Typography>
              </AccordionDetails>
            </Accordion>
          </Box>)}
          {!pageItems.length && <Alert severity="info">{query.trim() ? '没有匹配分项，请调整搜索。' : '当前没有可列示的分项账本记录。可显示全部清单节点，历史批准资料仍可单独回查。'}</Alert>}
        </Stack>
        {pageCount > 1 && <Pagination aria-label="分项分页" size="small" count={pageCount} page={Math.min(page, pageCount)} onChange={(_, next) => setPage(next)} sx={{ mt: 2 }} />}
      </Paper>
      <Accordion variant="outlined" disableGutters elevation={0} sx={{ '&:before': { display: 'none' } }}>
        <AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography fontWeight={600}>清单金额参考与口径说明</Typography></AccordionSummary>
        <AccordionDetails>
          <Typography variant="body2">末级清单金额合计：{numberText(data.total_output_value, true)} · 币种待核</Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>这是清单配置的静态数值，不是认证金额，也不与账本金额相除计算完成率。</Typography>
          {(data.notes || []).map((note, index) => <Typography key={index} variant="body2" color="text.secondary" sx={{ mt: 1 }}>{note}</Typography>)}
        </AccordionDetails>
      </Accordion>
    </>}
  </Box>
}
export default OutputValuePage
