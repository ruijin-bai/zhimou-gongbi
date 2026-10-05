/** 固定模板周报/月报：程序算数，AI只写解释；关键数字可溯源；发布后冻结，修订另起版本 */
import React, { useCallback, useEffect, useState } from 'react'
import {
  Alert, Box, Button, Chip, CircularProgress, Drawer, Grid, IconButton, MenuItem, Paper, Stack, Table, TableBody, TableCell,
  TableHead, TableRow, TextField, Typography,
} from '@mui/material'
import CloseIcon from '@mui/icons-material/Close'
import EditIcon from '@mui/icons-material/EditOutlined'
import { useProject } from '../store/ProjectContext'
import { useAuth } from '../hooks/useAuth'
import { RISK_LABEL, fmtMoney, fmtNum, siteloopApi, type ReportEdition } from '../api/siteloop'
import { EngineChip, ConfirmTextDialog } from '../components/siteloop/shared'

const STATUS: Record<string, { label: string; color: 'default' | 'success' | 'warning' }> = {
  draft: { label: '草稿', color: 'warning' }, published: { label: '已发布', color: 'success' }, superseded: { label: '已被修订替代', color: 'default' },
}

const money = (list: any[] | undefined) => (list && list.length ? list.map((x) => fmtMoney(x.value, x.currency)).join('；') : '—')
const pct = (list: any[] | undefined) => (list && list.length ? list.map((x) => (x.value === null || x.value === undefined ? '—' : `${x.value}%`)).join('；') : '—')

const MetricValue: React.FC<{ k: string; v: any }> = ({ k, v }) => {
  if (v === null || v === undefined) return <>未知</>
  if (k === 'period_ev' || k === 'cum_ev') return <>{money(v)}</>
  if (k === 'ev_pct' || k === 'pv_pct') return <>{pct(v)}</>
  if (k === 'spi') return <>{v.map((x: any) => x.value ?? '—').join('；') || '—'}</>
  if (k === 'issues_new') return <>{v.total}（安全{v['安全']}，质量{v['质量']}）</>
  if (Array.isArray(v)) return <>{v.length} 项</>
  if (typeof v === 'object') return <>{JSON.stringify(v)}</>
  return <>{String(v)}</>
}

const TableMetric: React.FC<{ k: string; v: any[] }> = ({ k, v }) => {
  if (!v?.length) return <Typography sx={{ fontSize: 12.5, color: '#7B8794' }}>无</Typography>
  if (k === 'quantity_table') return (
    <Table size="small"><TableHead><TableRow>{['类别', '单位', '本期', '累计', '目标', '完成%', '计划%'].map((h) => <TableCell key={h} sx={{ fontWeight: 700 }}>{h}</TableCell>)}</TableRow></TableHead>
      <TableBody>{v.map((r: any) => <TableRow key={r.group + r.unit}><TableCell>{r.group}</TableCell><TableCell>{r.unit}</TableCell><TableCell>{fmtNum(r.period, 1)}</TableCell><TableCell>{fmtNum(r.actual)}</TableCell><TableCell>{fmtNum(r.target)}</TableCell><TableCell>{r.actual_pct ?? '—'}</TableCell><TableCell>{r.planned_pct ?? '—'}</TableCell></TableRow>)}</TableBody></Table>)
  if (k === 'risk_table') return (
    <Table size="small"><TableHead><TableRow>{['作业', '风险', '实物/计划%', '滞后', '浮时', '预测完成'].map((h) => <TableCell key={h} sx={{ fontWeight: 700 }}>{h}</TableCell>)}</TableRow></TableHead>
      <TableBody>{v.map((r: any) => <TableRow key={r.task_code}><TableCell>{r.task_code} {r.task_name}</TableCell><TableCell>{RISK_LABEL[r.risk]}</TableCell><TableCell>{r.actual_pct ?? '—'}/{r.planned_pct ?? '—'}</TableCell><TableCell>{r.slip_workdays ?? '—'}</TableCell><TableCell>{r.total_float_days ?? '—'}</TableCell><TableCell>{r.forecast_finish || '—'}</TableCell></TableRow>)}</TableBody></Table>)
  if (k === 'next_activities') return <>{v.map((r: any) => <Typography key={r.task_code} sx={{ fontSize: 12.5 }}>• {r.task_code} {r.task_name}｜剩余 {fmtNum(r.remaining_quantity)} {r.unit}{r.required_rate ? `，需 ${fmtNum(r.required_rate, 1)}/工作日` : ''}</Typography>)}</>
  if (k === 'decisions') return <>{v.map((r: any) => <Typography key={r.suggestion_id} sx={{ fontSize: 12.5 }}>• {r.title}</Typography>)}</>
  if (k === 'weekly_trend') return <>{v.map((r: any) => <Typography key={r.week_start} sx={{ fontSize: 12.5 }}>• {r.week_start}：EV {fmtMoney(r.ev, r.currency)}｜PV {fmtMoney(r.pv, r.currency)}{r.external_real !== null ? `｜台账 ${fmtMoney(r.external_real)}` : ''}{r.external_synthetic !== null ? `｜仿真台账 ${fmtMoney(r.external_synthetic)}` : ''}</Typography>)}</>
  return null
}

const TABLE_METRICS = new Set(['quantity_table', 'risk_table', 'next_activities', 'decisions', 'weekly_trend'])

const ReportsCenterPage: React.FC = () => {
  const { currentProject } = useProject()
  const { canEditReports } = useAuth()
  const [tpl, setTpl] = useState('weekly_v1')
  const [day, setDay] = useState(() => { const d = new Date(); d.setDate(d.getDate() - 7); return d.toISOString().slice(0, 10) })
  const [list, setList] = useState<ReportEdition[]>([])
  const [cur, setCur] = useState<ReportEdition | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [trace, setTrace] = useState<any>(null)
  const [editing, setEditing] = useState<string | null>(null)
  const loadList = useCallback(() => {
    if (!currentProject) return
    siteloopApi.reports(currentProject.id).then((r) => setList(r.data)).catch((e) => setErr(e.message))
  }, [currentProject?.id])
  useEffect(loadList, [loadList])
  // 进入页面默认打开最近一期：优先已发布版，其次最新草稿
  const autoOpened = React.useRef(false)
  useEffect(() => {
    if (autoOpened.current || cur || !list.length) return
    autoOpened.current = true
    const latest = list.find((e) => e.status === 'published') || list[0]
    siteloopApi.report(latest.id).then((r) => setCur(r.data)).catch(() => undefined)
  }, [list, cur])
  if (!currentProject) return <Alert severity="info">请先选择项目</Alert>
  const open = async (id: string) => { setCur((await siteloopApi.report(id)).data) }
  const generate = async () => {
    setBusy(true); setErr('')
    try { const r = await siteloopApi.generateReport({ project_id: currentProject.id, template_code: tpl, any_day: day }); setCur(r.data); loadList() }
    catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  const publish = async () => {
    if (!cur) return
    try { const r = await siteloopApi.publishReport(cur.id); setCur(r.data); loadList() } catch (e) { setErr((e as Error).message) }
  }
  const openTrace = async (metric: string) => { if (cur) setTrace((await siteloopApi.trace(cur.id, metric)).data) }
  return (
    <Box>
      <Stack direction="row" alignItems="center" gap={1} sx={{ mb: 1.5 }} flexWrap="wrap">
        <Typography sx={{ fontSize: 20, fontWeight: 800 }}>周报 / 月报</Typography>
        <Typography sx={{ fontSize: 12.5, color: '#5A6675' }}>固定模板、固定口径；数值由程序计算并可溯源，AI 只组织解释文字。</Typography>
      </Stack>
      <Paper variant="outlined" sx={{ p: 1.5, mb: 2 }}>
        <Stack direction="row" gap={1.5} alignItems="center" flexWrap="wrap">
          <TextField select size="small" label="模板" value={tpl} onChange={(e) => setTpl(e.target.value)} sx={{ minWidth: 200 }}>
            <MenuItem value="weekly_v1">项目周报（固定模板 v1）</MenuItem><MenuItem value="monthly_v1">项目月报（固定模板 v1）</MenuItem>
          </TextField>
          <TextField size="small" type="date" label="统计期内任一天" value={day} onChange={(e) => setDay(e.target.value)} InputLabelProps={{ shrink: true }} />
          {canEditReports && <Button variant="contained" onClick={generate} disabled={busy} data-testid="generate-report">{busy ? <CircularProgress size={18} /> : '按模板生成'}</Button>}
          <Typography sx={{ fontSize: 12, color: '#7B8794' }}>周报=周一至周日；月报=自然月。已有草稿则重算草稿；已发布则生成修订版。</Typography>
        </Stack>
        {err && <Alert severity="error" sx={{ mt: 1 }}>{err}</Alert>}
      </Paper>
      <Grid container spacing={2}>
        <Grid item xs={12} md={3}>
          <Typography sx={{ fontWeight: 800, mb: 1 }}>版本</Typography>
          <Stack gap={0.75}>
            {list.map((e) => (
              <Paper key={e.id} variant="outlined" sx={{ p: 1, cursor: 'pointer', borderColor: cur?.id === e.id ? '#1565A0' : undefined }} onClick={() => open(e.id)}>
                <Typography sx={{ fontSize: 13, fontWeight: 700 }}>{e.template_code === 'weekly_v1' ? '周报' : '月报'} {e.period_start}~{e.period_end.slice(5)}</Typography>
                <Stack direction="row" gap={0.5} alignItems="center"><Chip size="small" label={`第${e.revision}版`} sx={{ height: 18 }} /><Chip size="small" color={STATUS[e.status].color} label={STATUS[e.status].label} sx={{ height: 18 }} /></Stack>
              </Paper>
            ))}
            {list.length === 0 && <Typography sx={{ fontSize: 12.5, color: '#7B8794' }}>尚无报告</Typography>}
          </Stack>
        </Grid>
        <Grid item xs={12} md={9}>
          {!cur && <Paper variant="outlined" sx={{ p: 4, textAlign: 'center', color: '#7B8794' }}>选择或生成一份报告</Paper>}
          {cur && (
            <Paper variant="outlined" sx={{ p: 2.5 }} data-testid="report-view">
              <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap">
                <Typography sx={{ fontSize: 18, fontWeight: 800 }}>{currentProject.name} {cur.template_name}</Typography>
                <Chip size="small" color={STATUS[cur.status].color} label={`${STATUS[cur.status].label}·第${cur.revision}版`} />
                <EngineChip engine={cur.narrative_engine} />
                {cur.status === 'draft' && canEditReports && <Button size="small" variant="contained" color="success" sx={{ ml: 'auto' }} onClick={publish} data-testid="publish-report">发布</Button>}
              </Stack>
              <Typography sx={{ fontSize: 12.5, color: '#5A6675', mt: 0.5 }}>统计周期 {cur.period_start} 至 {cur.period_end}｜事实截点 {cur.data_cutoff.slice(0, 16).replace('T', ' ')}（UTC）｜{cur.period_rule}</Typography>
              {cur.content_sha256 && <Typography sx={{ fontSize: 11, color: '#7B8794', fontFamily: 'monospace' }}>内容摘要 SHA-256 {cur.content_sha256}</Typography>}
              {cur.change_note && <Alert severity="info" sx={{ mt: 1 }}>{cur.change_note}</Alert>}
              {(cur.metrics?._analysis_notes || []).map((n: string, i: number) => <Typography key={i} sx={{ fontSize: 12, color: '#7B8794' }}>注：{n}</Typography>)}
              {cur.sections?.map((sec) => (
                <Box key={sec.key} sx={{ mt: 2.5 }}>
                  <Typography sx={{ fontWeight: 800, fontSize: 15.5, borderLeft: '4px solid #1565A0', pl: 1 }}>{sec.title}</Typography>
                  <Stack direction="row" gap={1} alignItems="flex-start" sx={{ mt: 1, bgcolor: '#F8FAFC', p: 1, borderRadius: 1 }}>
                    <Typography sx={{ fontSize: 13.5, flex: 1 }}>{sec.narrative}</Typography>
                    <Chip size="small" variant="outlined" label={sec.narrative_source === 'human' ? '人工改写' : sec.narrative_source.startsWith('llm') ? '模型撰写' : '规则模板'} sx={{ height: 20, fontSize: 10.5 }} />
                    {cur.status === 'draft' && canEditReports && <IconButton size="small" onClick={() => setEditing(sec.key)} aria-label="改写解释"><EditIcon fontSize="small" /></IconButton>}
                  </Stack>
                  <Grid container spacing={1} sx={{ mt: 0.5 }}>
                    {sec.metric_keys.filter((k) => !TABLE_METRICS.has(k)).map((k) => (
                      <Grid item xs={6} md={4} key={k}>
                        <Paper variant="outlined" sx={{ p: 1, cursor: 'pointer', '&:hover': { borderColor: '#1565A0' } }} onClick={() => openTrace(k)} data-testid={`metric-${k}`}>
                          <Typography sx={{ fontSize: 11.5, color: '#5A6675' }}>{cur.metric_defs?.[k]?.label} 🔎</Typography>
                          <Typography sx={{ fontSize: 15, fontWeight: 800 }}><MetricValue k={k} v={cur.metrics?.[k]} /></Typography>
                        </Paper>
                      </Grid>
                    ))}
                  </Grid>
                  {sec.metric_keys.filter((k) => TABLE_METRICS.has(k)).map((k) => (
                    <Box key={k} sx={{ mt: 1, overflowX: 'auto' }}>
                      <Typography sx={{ fontSize: 12, color: '#5A6675', cursor: 'pointer' }} onClick={() => openTrace(k)}>{cur.metric_defs?.[k]?.label}（口径：{cur.metric_defs?.[k]?.rule}）🔎</Typography>
                      <TableMetric k={k} v={cur.metrics?.[k]} />
                    </Box>
                  ))}
                </Box>
              ))}
              <Typography sx={{ fontSize: 11.5, color: '#7B8794', mt: 3 }}>本报告数值为项目内已批准实绩口径，不等于业主计量认证或结算；待审核报量、照片识别结果均不计入。</Typography>
            </Paper>
          )}
        </Grid>
      </Grid>
      <Drawer anchor="right" open={!!trace} onClose={() => setTrace(null)} PaperProps={{ sx: { width: { xs: '100%', sm: 620 }, p: 2 } }}>
        {trace && <>
          <Stack direction="row" alignItems="center"><Typography sx={{ fontWeight: 800, fontSize: 16 }}>数字溯源：{trace.definition.label}</Typography><IconButton sx={{ ml: 'auto' }} onClick={() => setTrace(null)}><CloseIcon /></IconButton></Stack>
          <Typography sx={{ fontSize: 13 }}>口径：{trace.definition.rule}</Typography>
          <Typography sx={{ fontSize: 12.5, color: '#5A6675' }}>来源：{trace.definition.source}｜截点 {trace.data_cutoff}</Typography>
          {trace.note && <Alert severity="info" sx={{ mt: 1 }}>{trace.note}</Alert>}
          <Typography sx={{ fontSize: 13, mt: 1, fontWeight: 700 }}>明细 {trace.items.length} 条</Typography>
          <Box sx={{ overflowX: 'auto' }} data-testid="trace-items">
            <Table size="small">
              <TableBody>
                {trace.items.slice(0, 200).map((it: any) => (
                  <TableRow key={it.id}>
                    {it.type === 'actual_entry' ? <>
                      <TableCell sx={{ whiteSpace: 'nowrap' }}>{it.date}</TableCell><TableCell>{it.task}</TableCell>
                      <TableCell>{it.kind === 'original' ? '' : it.kind} {it.quantity} {it.unit}</TableCell>
                      <TableCell>{it.amount ? `${it.currency} ${it.amount}` : '无单价'}</TableCell>
                      <TableCell><Chip size="small" label={it.source_kind === 'synthetic' ? '仿真' : it.source_kind} sx={{ height: 18 }} /></TableCell>
                      <TableCell sx={{ fontSize: 10.5, fontFamily: 'monospace' }}>日报 {it.daily_log_id?.slice(0, 8)}</TableCell>
                    </> : <TableCell colSpan={6}>{it.title || it.process || it.id} {it.status ? `（${it.status}）` : ''} {it.date || ''}</TableCell>}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Box>
        </>}
      </Drawer>
      <ConfirmTextDialog open={!!editing} title="改写本章解释" label="解释文字（数字须与指标一致）" onClose={() => setEditing(null)}
        onSubmit={async (text) => { if (cur && editing) { const r = await siteloopApi.editNarrative(cur.id, { section_key: editing, text }); setCur(r.data); setEditing(null) } }} />
    </Box>
  )
}

export default ReportsCenterPage
