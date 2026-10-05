/** Management import preserves original periods and explicit mapping; never fabricates diaries. */
import React, { useEffect, useRef, useState } from 'react'
import { Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, MenuItem, Paper, Stack,
  Table, TableBody, TableCell, TableContainer, TableHead, TablePagination, TableRow, TextField, Typography } from '@mui/material'
import { historicalValuesApi, type BusinessPeriod, type HistoryBatch, type HistoryMapping, type HistoryPreview, type HistoryScope, type SourceSheet } from '../../api/historicalValues'
import { factLedgerApi, type ConstructionTask } from '../../api/factLedger'
import { useProject } from '../../store/ProjectContext'
import { useUIContext } from '../../store/UIContext'
import { useAuth } from '../../hooks/useAuth'

const unknown = (value: string | null | undefined) => value == null ? '未知' : value
const errorText = (error: unknown) => error instanceof Error ? error.message : '历史接入读取失败'
const unit = (value: string | null) => (value || '').trim().toLowerCase().replace(/³/g, '3').replace(/²/g, '2')
const grains = { year: '年汇总', month: '月汇总', week: '周汇总' }
const gapLabels: Record<string, string> = {
  currency_confirmation_required: '原表币种需确认', cumulative_period_mismatch: '本期与开累不一致',
  formula_cache_missing: '公式缺少已保存结果', summary_detail_mismatch: '汇总与分项不一致',
  period_overlap: '来源期间重叠', period_order_invalid: '来源期间顺序异常',
}

function SourceTables({ sheet, businessPeriods }: { sheet: SourceSheet; businessPeriods?: BusinessPeriod[] }) {
  return <>
    <TableContainer><Table size="small" aria-label={`${sheet.sheet}原始期间`}><TableHead><TableRow>
      {['原粒度', '开始', '结束', '原表本期金额', '开累对账差'].map(h => <TableCell key={h}>{h}</TableCell>)}
    </TableRow></TableHead><TableBody>{sheet.periods.map(p => <TableRow key={p.period_end}>
      <TableCell>{grains[p.granularity]}</TableCell><TableCell>{p.period_start}</TableCell><TableCell>{p.period_end}</TableCell>
      <TableCell title={`原精度 ${unknown(p.raw_amount)} · ${p.amount_basis}`}>{unknown(p.amount)}</TableCell>
      <TableCell>{unknown(p.cumulative_vs_period_cent_delta)}</TableCell>
    </TableRow>)}</TableBody></Table></TableContainer>
    {!!businessPeriods?.length && <Box sx={{ mt: 2 }}><Typography variant="subtitle2">本批业务期间对应（原表金额保留）</Typography>
      <TableContainer><Table size="small" aria-label={`${sheet.sheet}业务期间对应`}><TableHead><TableRow>
        {['粒度', '原表开始', '原表结束标签', '业务开始', '业务截止', '原表金额', '报告采用金额'].map(h => <TableCell key={h}>{h}</TableCell>)}
      </TableRow></TableHead><TableBody>{businessPeriods.map(p => <TableRow key={p.original_period_end}>
        <TableCell>{grains[p.granularity]}</TableCell><TableCell>{p.original_period_start}</TableCell><TableCell>{p.original_period_end}</TableCell>
        <TableCell>{p.period_start}</TableCell><TableCell>{p.period_end}</TableCell><TableCell>{unknown(p.original_amount)}</TableCell>
        <TableCell>{unknown(p.report_amount)}<Typography variant="caption" display="block">{p.report_amount == null ? '待对账' : p.selected_report_basis === 'source_cumulative_difference' ? '原表开累差额' : '原表本期'}</Typography></TableCell>
      </TableRow>)}</TableBody></Table></TableContainer></Box>}
    {sheet.row_reconciliation_differences.length > 0 && <Box sx={{ mt: 2 }}>
      <Typography variant="subtitle2">原表行差异</Typography>
      <TableContainer><Table size="small" aria-label={`${sheet.sheet}原表行差异`}><TableHead><TableRow>
        {['清单编号', '截止日期', '本周量原格', '开累量原格', '开累差量－本周量'].map(h => <TableCell key={h}>{h}</TableCell>)}
      </TableRow></TableHead><TableBody>{sheet.row_reconciliation_differences.map(r => <TableRow key={`${r.source_key}:${r.period_end}`}>
        <TableCell>{r.boq_code}</TableCell><TableCell>{r.period_end}</TableCell>
        <TableCell>{r.weekly_quantity_source.cell} · {r.weekly_quantity_source.raw_decimal}</TableCell>
        <TableCell>{r.cumulative_quantity_source.cell} · {r.cumulative_quantity_source.raw_decimal}</TableCell>
        <TableCell>{r.quantity_delta}</TableCell>
      </TableRow>)}</TableBody></Table></TableContainer>
    </Box>}
  </>
}

const HistoricalImportPanel: React.FC = () => {
  const { currentProject } = useProject(); const { user } = useAuth(); const { setUnsavedChanges, requestNavigation } = useUIContext()
  const canManage = user?.role === 'manager' || user?.role === 'admin'
  const projectId = currentProject?.id || ''; const scope = `${user?.id}:${projectId}`
  const context = useRef(scope); context.current = scope
  const mounted = useRef(true); const flight = useRef(false); const sequence = useRef(0)
  const pending = useRef<{ body: string; requestId: string } | null>(null)
  const [file, setFile] = useState<File | null>(null); const [preview, setPreview] = useState<HistoryPreview | null>(null)
  const [mappings, setMappings] = useState<HistoryScope[]>([]); const [tasks, setTasks] = useState<ConstructionTask[]>([])
  const [batches, setBatches] = useState<HistoryBatch[]>([]); const [selected, setSelected] = useState<HistoryBatch | null>(null)
  const [activationEnabled, setActivationEnabled] = useState(false)
  const [openings, setOpenings] = useState<{ id: string; scope_key: string; version_number: number }[]>([])
  const [busy, setBusy] = useState(false); const [loaded, setLoaded] = useState(false); const [error, setError] = useState('')
  const [notice, setNotice] = useState(''); const [page, setPage] = useState(0); const [sheetIndex, setSheetIndex] = useState(0)
  const [search, setSearch] = useState(''); const [savedBody, setSavedBody] = useState('')
  const body = preview ? JSON.stringify({ source_sha256: preview.source_sha256, scopes: mappings }) : ''
  const dirty = !!body && body !== savedBody
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; sequence.current++ } }, [])
  useEffect(() => {
    setUnsavedChanges(dirty || busy, undefined, { blocked: busy, message: busy ? '历史文件正在解析或保存，请等待结果。' : '历史映射尚未保存，离开将丢失本次输入。' })
    const warn = (event: BeforeUnloadEvent) => { if (dirty || flight.current) { event.preventDefault(); event.returnValue = '' } }
    window.addEventListener('beforeunload', warn)
    return () => { setUnsavedChanges(false); window.removeEventListener('beforeunload', warn) }
  }, [dirty, busy, setUnsavedChanges])
  const current = (captured: string, request: number) => mounted.current && context.current === captured && sequence.current === request
  const reload = async (initial = false) => {
    if (!projectId || !canManage || flight.current && !initial) return
    const captured = scope, request = ++sequence.current; flight.current = true; setBusy(true); setError('')
    try {
      const [history, taskList, openingList] = await Promise.all([historicalValuesApi.batches(projectId), factLedgerApi.listTasks({ project_id: projectId, include_closed: true }), historicalValuesApi.openings(projectId)])
      if (!current(captured, request)) return
      setBatches(history.data.items); setActivationEnabled(history.data.activation_enabled); setTasks(taskList.data.items); setOpenings(openingList.data.items); setLoaded(true)
    } catch (e) { if (current(captured, request)) { setError(errorText(e)); setLoaded(false) } }
    finally { if (current(captured, request)) { flight.current = false; setBusy(false) } }
  }
  useEffect(() => { void reload(true) }, [scope]) // A StrictMode replay must supersede its cancelled read.
  const parse = async () => {
    if (!file || !projectId || flight.current) return
    const captured = scope, request = ++sequence.current; flight.current = true; setBusy(true); setError(''); setNotice('')
    try {
      const result = await historicalValuesApi.preview(projectId, file)
      if (!current(captured, request)) return
      setPreview(result.data); setSelected(null); setSavedBody(''); pending.current = null; setSheetIndex(0); setPage(0)
      setMappings(result.data.sheets.map(s => ({ sheet: s.sheet, scope_key: s.sheet, currency: '', task_links: [], mismatch_resolution: 'pending', resolution_note: null })))
      setNotice('只读预览完成，原文件和业务实绩未改变。请在管理端明确币种和需要的任务关联。')
    } catch (e) { if (current(captured, request)) setError(errorText(e)) }
    finally { flight.current = false; if (current(captured, request)) setBusy(false) }
  }
  const update = (index: number, patch: Partial<HistoryScope>) => setMappings(old => old.map((m, i) => i === index ? { ...m, ...patch } : m))
  const save = async () => {
    if (!preview || !file || !loaded || flight.current) return
    if (mappings.some(m => !/^[A-Z]{3}$/.test(m.currency) || !m.scope_key.trim() || m.mismatch_resolution !== 'pending' && !m.resolution_note?.trim())) {
      setError('请填写每个范围的币种；选择开累优先时，填写本批差异处理说明。'); return
    }
    if (!pending.current || pending.current.body !== body) pending.current = { body, requestId: crypto.randomUUID() }
    const mapping: HistoryMapping = { source_sha256: preview.source_sha256, scopes: mappings, request_id: pending.current.requestId }
    const captured = scope, request = ++sequence.current; flight.current = true; setBusy(true); setError('')
    try {
      const result = await historicalValuesApi.stage(projectId, file, mapping)
      if (!current(captured, request)) return
      setSelected(result.data); setSavedBody(body); setBatches(old => [result.data, ...old.filter(b => b.id !== result.data.id)])
      setNotice('历史映射批次已保存；未启用期初，未创建日报、审批或新增实绩。')
    } catch (e) { if (current(captured, request)) setError(errorText(e) + '。重试保留同一请求编号；文件及映射不变时不会重复建批。') }
    finally { flight.current = false; if (current(captured, request)) setBusy(false) }
  }
  const readBatch = async (batch: HistoryBatch) => {
    if (flight.current) return
    const captured = scope, request = ++sequence.current; flight.current = true; setBusy(true); setError('')
    try {
      const result = await historicalValuesApi.batch(batch.id)
      if (!current(captured, request)) return
      setSelected(result.data); setPreview(result.data.preview); setMappings(result.data.mapping.scopes); setFile(null); setSheetIndex(0); setPage(0)
      setSavedBody(JSON.stringify(result.data.mapping)); pending.current = null
      setNotice('正在回看已保存的原表解析与映射；修订请重新选择原文件并创建新批次。')
    } catch (e) { if (current(captured, request)) setError(errorText(e)) }
    finally { flight.current = false; if (current(captured, request)) setBusy(false) }
  }
  const activate = async () => {
    if (!selected || !activationEnabled || dirty || flight.current) return
    const captured = scope, request = ++sequence.current; flight.current = true; setBusy(true); setError('')
    try {
      const keys = new Set(selected.mapping.scopes.map(s => s.scope_key))
      const result = await historicalValuesApi.activate(selected.id, openings.filter(o => keys.has(o.scope_key)).map(o => o.id))
      if (!current(captured, request)) return
      setSelected(result.data); setBatches(old => old.map(b => b.id === result.data.id ? result.data : b)); setNotice('期初版本已启用。历史期间已包含在期初中，不再重复累加。')
    } catch (e) { if (current(captured, request)) setError(errorText(e)) }
    finally { flight.current = false; if (current(captured, request)) setBusy(false) }
  }
  if (!projectId) return <Alert severity="info">请先选择项目。</Alert>
  if (!canManage) return <Alert severity="info">历史接入由项目管理人员维护。</Alert>
  const sheet = preview?.sheets[sheetIndex], mapping = mappings[sheetIndex]
  const rows = sheet?.items.filter(i => !search || `${i.boq_code} ${i.description} ${i.source_row}`.toLowerCase().includes(search.toLowerCase())) || []
  const quantityLookup = new Map(sheet?.opening_preview.quantity_items.map(q => [q.source_key, q]) || [])
  return <Stack spacing={2}>
    <Paper variant="outlined" sx={{ p: 2 }}>
      <Typography variant="h6">历史产值与开累期初</Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>保留原表年、月、周粒度。已包含在期初里的历史记录不再累加；没有历史照片、日报和审批就不补造。</Typography>
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={1} alignItems={{ md: 'center' }}>
        <Button component="label" variant="outlined" disabled={busy}>选择产值表<input data-testid="history-file" hidden type="file" accept=".xlsx" disabled={busy} onChange={e => {
          const next = e.target.files?.[0] || null; e.target.value = ''
          requestNavigation(() => { setFile(next); setPreview(null); setMappings([]); setSelected(null); setSavedBody(''); setNotice(''); pending.current = null })
        }} /></Button>
        <Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>{file?.name || '尚未选择文件'}</Typography>
        <Button variant="contained" onClick={() => void parse()} disabled={!file || busy}>解析预览</Button>
        <Button onClick={() => void reload()} disabled={busy}>重读批次</Button>
      </Stack>
    </Paper>
    {error && <Alert severity="error">{error}</Alert>}{notice && <Alert severity="info">{notice}</Alert>}
    {!activationEnabled && loaded && <Alert severity="info">当前可预览和保存映射批次。真实业务期初启用需审核，最终写入开关保持关闭。</Alert>}
    {preview && sheet && mapping && <Paper variant="outlined" sx={{ p: 2 }}>
      <Typography variant="caption" sx={{ overflowWrap: 'anywhere' }}>文件 SHA256：{preview.source_sha256}</Typography>
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={1} sx={{ mt: 1, mb: 2 }}>
        <TextField select label="原表工作表" value={sheetIndex} disabled={busy} onChange={e => { setSheetIndex(Number(e.target.value)); setPage(0); setSearch('') }}>
          {preview.sheets.map((s, i) => <MenuItem key={s.sheet} value={i}>{s.sheet}</MenuItem>)}
        </TextField>
        <TextField label="接入范围标识" value={mapping.scope_key} disabled={busy || !file} onChange={e => update(sheetIndex, { scope_key: e.target.value })} />
        <TextField required label="币种（三字母）" value={mapping.currency} disabled={busy || !file} onChange={e => update(sheetIndex, { currency: e.target.value.trim().toUpperCase() })} inputProps={{ maxLength: 3 }} />
      </Stack>
      <Typography variant="body2">原表截止标签 {unknown(sheet.opening_preview.cutoff_date)} · 开累产值 {unknown(sheet.opening_preview.amount)} · 已知开累量 {sheet.opening_preview.known_quantity_items}项</Typography>
      <Stack spacing={1} sx={{ my: 2 }}>
        <TextField select label="原表周标签与业务结算日" value={mapping.business_week_end_weekday ?? ''} disabled={busy || !file} onChange={e => update(sheetIndex, { business_week_end_weekday: e.target.value === '' ? null : Number(e.target.value) })} helperText="仅明确原表标签是结算日或稍后登记日时选择；周标签按此前最近结算日覆盖，保留原标签。月、年不拆分。">
          <MenuItem value="">直接使用原表日期</MenuItem>
          {['周一', '周二', '周三', '周四', '周五', '周六', '周日'].map((label, day) => <MenuItem key={day} value={day} disabled={day !== currentProject?.weekly_report_end_weekday}>{label}</MenuItem>)}
        </TextField>
        {mapping.business_week_end_weekday != null && <TextField label="业务日期对应说明" required value={mapping.business_calendar_note || ''} disabled={busy || !file} onChange={e => update(sheetIndex, { business_calendar_note: e.target.value })} helperText="例如原10/2标签实际覆盖截至10/1；下一周10/2—8。项目需先配置相同结算日。" />}
        <TextField label="已明确无生产的年度（可选）" value={(mapping.confirmed_zero_production_years || []).join(',')} disabled={busy || !file} onChange={e => {
          const text = e.target.value.trim(); if (/^(\d{0,4})(,\d{0,4})*$/.test(text)) update(sheetIndex, { confirmed_zero_production_years: text ? text.split(',').map(Number) : [] })
        }} helperText="仅填已明确确认的年份，如2025；不从原表空白推断，不补建月或日记录。" />
        {!!mapping.confirmed_zero_production_years?.length && <TextField label="无生产年度确认说明" required value={mapping.zero_production_note || ''} disabled={busy || !file} onChange={e => update(sheetIndex, { zero_production_note: e.target.value })} />}
      </Stack>
      {sheet.gaps.length > 0 && <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>来源待核：{sheet.gaps.map(g => `${gapLabels[g.code] || '原表数据需核对'}${g.cell ? `(${g.cell})` : ''}`).join('；')}</Typography>}
      <Stack spacing={1} sx={{ my: 2 }}>
        {sheet.gaps.some(g => g.code === 'cumulative_period_mismatch') && <Alert severity="warning">原表本期与开累有差异，原数保持。未决定接入依据时，允许保存批次供对账，不能启用期初。</Alert>}
        <TextField select label="本批差异处理" value={mapping.mismatch_resolution} disabled={busy || !file} onChange={e => update(sheetIndex, { mismatch_resolution: e.target.value as HistoryScope['mismatch_resolution'] })}>
          <MenuItem value="pending">待对账，暂不启用</MenuItem><MenuItem value="use_source_cumulative">接入期初采用原表开累，保留本期差异</MenuItem>
        </TextField>
        {mapping.mismatch_resolution !== 'pending' && <TextField label="差异处理说明" required value={mapping.resolution_note || ''} disabled={busy || !file} onChange={e => update(sheetIndex, { resolution_note: e.target.value })} />}
      </Stack>
      <Accordion><AccordionSummary>原始期间与对账出处</AccordionSummary><AccordionDetails><SourceTables sheet={sheet} businessPeriods={!dirty ? selected?.reconciliation.scopes.find(s => s.scope_key === mapping.scope_key)?.business_periods : undefined} /></AccordionDetails></Accordion>
      <Accordion><AccordionSummary>后台任务关联（{mapping.task_links.length}项）</AccordionSummary><AccordionDetails>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>按原表行明确对应任务，不按名称自动确认。量未知保持未知；没有任务关联也可先接入已有产值。</Typography>
        <TextField label="查找原表清单" size="small" value={search} onChange={e => { setSearch(e.target.value); setPage(0) }} />
        <TableContainer><Table size="small" aria-label="历史任务映射"><TableHead><TableRow>{['原表行/清单', '单位', '开累量', '施工任务'].map(h => <TableCell key={h}>{h}</TableCell>)}</TableRow></TableHead>
          <TableBody>{rows.slice(page * 25, (page + 1) * 25).map(i => <TableRow key={i.source_key}>
            <TableCell>{i.source_row} · {i.boq_code}<Typography variant="caption" display="block">{i.description}</Typography></TableCell><TableCell>{i.unit || '未知'}</TableCell>
            <TableCell>{unknown(quantityLookup.get(i.source_key)?.quantity)}</TableCell><TableCell sx={{ minWidth: 210 }}>
              <TextField select fullWidth size="small" label={`原表${i.source_row}对应任务`} value={mapping.task_links.find(l => l.source_key === i.source_key)?.work_task_id || ''} disabled={busy || !file || !loaded}
                onChange={e => update(sheetIndex, { task_links: [...mapping.task_links.filter(l => l.source_key !== i.source_key), ...(e.target.value ? [{ source_key: i.source_key, work_task_id: e.target.value }] : [])] })}>
                <MenuItem value="">暂不关联</MenuItem>{tasks.filter(t => unit(t.unit) === unit(i.unit)).map(t => <MenuItem key={t.id} value={t.id}>{t.process_code} · {t.process_name || t.unit}</MenuItem>)}
              </TextField>
            </TableCell></TableRow>)}</TableBody></Table></TableContainer>
        <TablePagination component="div" count={rows.length} page={page} rowsPerPage={25} rowsPerPageOptions={[25]} onPageChange={(_, p) => setPage(p)} labelRowsPerPage="每页" />
      </AccordionDetails></Accordion>
      <Stack direction="row" spacing={1} sx={{ mt: 2 }}><Button variant="contained" onClick={() => void save()} disabled={busy || !file || !loaded}>保存映射批次</Button>
        {activationEnabled && selected && <Button variant="outlined" onClick={() => void activate()} disabled={busy || dirty || selected.state === 'activated' || selected.reconciliation.activation_blockers.length > 0}>启用本批期初{openings.some(o => selected.mapping.scopes.some(s => s.scope_key === o.scope_key)) ? '（替代已有版本）' : ''}</Button>}
      </Stack>
      {selected && <Alert severity={selected.reconciliation.activation_blockers.length ? 'warning' : 'info'} sx={{ mt: 1 }}>
        批次 {selected.id} · {selected.state === 'activated' ? '已启用期初' : '已保存映射'}{selected.reconciliation.activation_blockers.length ? ` · 尚有${selected.reconciliation.activation_blockers.length}个范围待对账` : ''}
        {selected.reconciliation.scopes.map(s => <Typography variant="body2" key={s.scope_key}>{s.scope_key} · 原表标签 {unknown(s.original_cutoff_date || s.cutoff_date)} → 业务期初截至 {unknown(s.cutoff_date)} · {unknown(s.opening_amount)}</Typography>)}
      </Alert>}
    </Paper>}
    <Paper variant="outlined" sx={{ p: 2 }}><Typography variant="subtitle1">已保存批次</Typography>
      {!loaded ? <Typography variant="body2">批次尚未读取成功，请重读。</Typography> : batches.length === 0 ? <Typography variant="body2">暂无历史批次。</Typography> :
        <TableContainer><Table size="small" aria-label="历史接入批次"><TableHead><TableRow>{['原文件', '保存时间', '状态', '回看'].map(h => <TableCell key={h}>{h}</TableCell>)}</TableRow></TableHead><TableBody>
          {batches.map(b => <TableRow key={b.id}><TableCell>{b.file_name}</TableCell><TableCell>{b.staged_at}</TableCell><TableCell>{b.state === 'activated' ? '已启用期初' : '映射已保存'}</TableCell>
            <TableCell><Button disabled={busy || dirty} onClick={() => void readBatch(b)}>回看批次</Button></TableCell></TableRow>)}
        </TableBody></Table></TableContainer>}
    </Paper>
  </Stack>
}
export default HistoricalImportPanel
