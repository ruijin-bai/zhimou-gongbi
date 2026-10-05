/** 进度分析：实物工程量进度 / 产值进度 / 工期风险 三分开，口径与依据可核验 */
import React, { useCallback, useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  Alert, Box, Button, Checkbox, Chip, ToggleButton, ToggleButtonGroup, useMediaQuery, CircularProgress, FormControlLabel, Grid, MenuItem, Paper, Stack, Tab, Table, TableBody,
  TableCell, TableHead, TableRow, Tabs, TextField, Typography,
} from '@mui/material'
import { useProject } from '../store/ProjectContext'
import { useAuth } from '../hooks/useAuth'
import { RISK_COLOR, RISK_LABEL, fmtMoney, fmtNum, siteloopApi, type Activity, type ProgressAnalysis } from '../api/siteloop'
import { EngineChip, KpiCard, SectionTitle, WeeklyValueChart } from '../components/siteloop/shared'
import ActivityDrawer from '../components/siteloop/ActivityDrawer'

const TEMPLATE = 'week_start,week_end,output_value,currency,planned_value,note\n2026-06-01,2026-06-07,125000.00,USD,,示例行（请替换为真实台账）\n'
const downloadTemplate = () => {
  const url = URL.createObjectURL(new Blob(['\ufeff' + TEMPLATE], { type: 'text/csv;charset=utf-8' }))
  const a = document.createElement('a'); a.href = url; a.download = '周产值台账模板.csv'; a.click(); URL.revokeObjectURL(url)
}

const ProgressPage: React.FC = () => {
  const { currentProject } = useProject()
  const { canReview } = useAuth()
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') || 'schedule'
  const [data, setData] = useState<ProgressAnalysis | null>(null)
  const [error, setError] = useState('')
  const [act, setAct] = useState<Activity | null>(null)
  const [scope, setScope] = useState<'focus' | 'active' | 'all'>('focus')
  const narrow = useMediaQuery('(max-width:700px)')
  const [running, setRunning] = useState(false)
  const [runMsg, setRunMsg] = useState<{ text: string; engine?: string } | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [kind, setKind] = useState('real_import')
  const [replace, setReplace] = useState(false)
  const [importMsg, setImportMsg] = useState('')
  const load = useCallback(() => {
    if (!currentProject) return
    setError('')
    siteloopApi.progress(currentProject.id).then((r) => setData(r.data)).catch((e) => setError(e.message))
  }, [currentProject?.id])
  useEffect(load, [load])
  if (!currentProject) return <Alert severity="info">请先选择项目</Alert>

  const runAgent = async () => {
    setRunning(true); setRunMsg(null)
    try {
      const r = await siteloopApi.runAgent('progress', { project_id: currentProject.id })
      setRunMsg({ text: `进度分析师完成：标记 ${r.data.run.output?.flagged ?? 0} 项作业，新增建议 ${r.data.run.output?.suggestions_created ?? 0} 条（同月同风险不重复）`, engine: r.data.run.engine })
    } catch (e) { setRunMsg({ text: (e as Error).message }) } finally { setRunning(false) }
  }
  const doImport = async () => {
    if (!file) return
    const form = new FormData()
    form.append('project_id', currentProject.id); form.append('source_kind', kind); form.append('replace', String(replace)); form.append('file', file)
    try {
      const r = await siteloopApi.importValueRecords(form)
      setImportMsg(`导入完成：新增 ${r.data.created} 周，更新 ${r.data.updated} 周（${kind === 'real_import' ? '真实台账' : '仿真'}）`)
      load()
    } catch (e) { setImportMsg((e as Error).message) }
  }
  const v = data?.value?.[0]
  const acts = (data?.activities || [])
  const allActs = acts.filter((a) => !a.milestone)
  const focusActs = allActs.filter((a) => a.risk === 'high' || a.risk === 'medium')
  const openActs = allActs.filter((a) => a.forecast_finish !== '已完成目标量')
  const shown = scope === 'focus' ? focusActs : scope === 'active' ? openActs : allActs
  return (
    <Box>
      <Stack direction="row" alignItems="center" gap={1.5} sx={{ mb: 1 }} flexWrap="wrap">
        <Typography sx={{ fontSize: 20, fontWeight: 800 }}>进度分析</Typography>
        {data?.plan && <Typography sx={{ fontSize: 12.5, color: '#5A6675', flexBasis: { xs: '100%', md: 'auto' }, order: { xs: 3, md: 0 } }}>计划：{data.plan.file_name}｜数据日期 {data.plan.data_date || '未知'}｜基线 {data.plan.baseline_name || '未知'}｜映射 {data.plan.mapped_activity_count}/{data.plan.activity_count}</Typography>}
        <Box sx={{ ml: 'auto' }} />
        {canReview && <Button variant="contained" onClick={runAgent} disabled={running} data-testid="run-progress-agent">{running ? <CircularProgress size={18} /> : '运行进度分析师'}</Button>}
      </Stack>
      {runMsg && <Alert severity="success" sx={{ mb: 1.5 }}>{runMsg.text} {runMsg.engine && <EngineChip engine={runMsg.engine} />}</Alert>}
      {error && <Alert severity="error">{error}</Alert>}
      {!data && !error && <Stack alignItems="center" sx={{ py: 6 }}><CircularProgress /></Stack>}
      {data && (
        <>
          {data.notes.map((n, i) => <Alert key={i} severity="info" sx={{ mb: 1, py: 0 }}>{n}</Alert>)}
          <Tabs value={tab} onChange={(_, t) => setParams({ tab: t })} sx={{ mb: 2 }}>
            <Tab value="schedule" label="工期风险" data-testid="tab-schedule" />
            <Tab value="quantity" label="实物工程量" data-testid="tab-quantity" />
            <Tab value="value" label="产值" data-testid="tab-value" />
            <Tab value="method" label="口径说明" />
          </Tabs>
          {tab === 'schedule' && (
            <>
              <Grid container spacing={1.5} sx={{ mb: 2 }}>
                <Grid item xs={6} md={3}><KpiCard label="高风险作业" value={data.schedule.high} tone={data.schedule.high ? 'bad' : 'good'} /></Grid>
                <Grid item xs={6} md={3}><KpiCard label="中风险作业" value={data.schedule.medium} tone={data.schedule.medium ? 'warn' : 'good'} /></Grid>
                <Grid item xs={6} md={3}><KpiCard label="超浮时最大（工作日）" value={data.schedule.max_completion_delay_lower_bound_workdays} /></Grid>
                <Grid item xs={6} md={3}><KpiCard label="数据不足作业" value={data.schedule.unknown} sub="未映射或单位不一" /></Grid>
              </Grid>
              <Paper variant="outlined" sx={{ p: 1.5, mb: 2, bgcolor: '#FBFCFE' }}><Typography sx={{ fontSize: 13.5 }} data-testid="schedule-statement">{data.schedule.statement}</Typography></Paper>
              {data.schedule.milestones && data.schedule.milestones.length > 0 && (
                <Stack direction="row" gap={1} sx={{ mb: 2 }} flexWrap="wrap">
                  {data.schedule.milestones.map((m) => (
                    <Paper key={m.p6_task_id} variant="outlined" sx={{ p: 1.25, minWidth: 260 }}>
                      <Typography sx={{ fontSize: 13, fontWeight: 700 }}>🏁 {m.task_name}</Typography>
                      <Typography sx={{ fontSize: 12.5 }}>计划 {m.current_finish}｜预测 <b>{m.forecast_finish || '无法预测'}</b>{(m.slip_workdays || 0) > 0 && <span style={{ color: '#C0392B' }}>（+{m.slip_workdays} 工作日）</span>}</Typography>
                      <Typography sx={{ fontSize: 11, color: '#7B8794' }}>{m.forecast_basis}</Typography>
                    </Paper>
                  ))}
                </Stack>
              )}
              <Stack direction="row" alignItems="center" gap={1} sx={{ mb: 1 }} flexWrap="wrap">
                <Typography sx={{ fontWeight: 800, fontSize: 15, whiteSpace: 'nowrap' }}>作业清单</Typography>
                <ToggleButtonGroup size="small" exclusive value={scope} onChange={(_, v) => v && setScope(v)}>
                  <ToggleButton value="focus" data-testid="scope-focus">需关注（{focusActs.length}）</ToggleButton>
                  <ToggleButton value="active">进行中/未开工（{openActs.length}）</ToggleButton>
                  <ToggleButton value="all">全部（{allActs.length}）</ToggleButton>
                </ToggleButtonGroup>
              </Stack>
              {narrow ? (
                <Stack gap={1}>
                  {shown.map((a) => (
                    <Paper key={a.p6_task_id} variant="outlined" sx={{ p: 1.25 }} onClick={() => setAct(a)} data-testid="activity-row">
                      <Stack direction="row" gap={1} alignItems="center"><Chip size="small" label={RISK_LABEL[a.risk]} sx={{ bgcolor: RISK_COLOR[a.risk], color: '#fff', height: 20, fontSize: 11 }} />
                        <Typography sx={{ fontWeight: 700, fontSize: 13 }}>{a.task_code}</Typography>{a.is_critical && <Chip size="small" label="关键" color="error" variant="outlined" sx={{ height: 18 }} />}</Stack>
                      <Typography sx={{ fontSize: 13, mt: 0.5 }}>{a.task_name}</Typography>
                      <Typography sx={{ fontSize: 12, color: '#5A6675', mt: 0.5 }}>实物 {a.actual_pct ?? '—'}% / 计划 {a.planned_pct ?? '—'}%｜计划完成 {a.current_finish}｜预测 {a.forecast_finish || '—'}{(a.slip_workdays || 0) > 0 ? `（滞后 ${a.slip_workdays} 工作日）` : ''}</Typography>
                    </Paper>))}
                  {shown.length === 0 && <Typography sx={{ fontSize: 13, color: '#7B8794' }}>无</Typography>}
                </Stack>
              ) : (
              <Paper variant="outlined" sx={{ overflowX: 'auto' }}>
                <Table size="small">
                  <TableHead><TableRow>
                    {['风险', '作业', '实物/计划%', '近期日产/所需', '计划完成', '预测完成', '滞后(工作日)', '浮时(天)', '关键'].map((h) => <TableCell key={h} sx={{ fontWeight: 700, whiteSpace: 'nowrap' }}>{h}</TableCell>)}
                  </TableRow></TableHead>
                  <TableBody>
                    {shown.map((a) => (
                      <TableRow key={a.p6_task_id} hover sx={{ cursor: 'pointer' }} onClick={() => setAct(a)} data-testid="activity-row">
                        <TableCell><Chip size="small" label={RISK_LABEL[a.risk]} sx={{ bgcolor: RISK_COLOR[a.risk], color: '#fff', height: 20, fontSize: 11 }} /></TableCell>
                        <TableCell sx={{ minWidth: 220 }}><b>{a.task_code}</b><br /><span style={{ fontSize: 12, color: '#5A6675' }}>{a.task_name}</span></TableCell>
                        <TableCell>{a.actual_pct ?? '—'} / {a.planned_pct ?? '—'}</TableCell>
                        <TableCell sx={{ whiteSpace: 'nowrap' }}>{fmtNum(a.recent_rate, 1)} / {fmtNum(a.required_rate, 1)} {a.unit}</TableCell>
                        <TableCell sx={{ whiteSpace: 'nowrap' }}>{a.current_finish}</TableCell>
                        <TableCell sx={{ whiteSpace: 'nowrap' }}>{a.forecast_finish || '—'}</TableCell>
                        <TableCell sx={{ color: (a.slip_workdays || 0) > 0 ? '#C0392B' : undefined, fontWeight: 700 }}>{a.slip_workdays ?? '—'}</TableCell>
                        <TableCell>{a.finish_float_days ?? a.total_float_days ?? '—'}</TableCell>
                        <TableCell>{a.is_critical === null ? '?' : a.is_critical ? '★' : ''}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
                {shown.length === 0 && <Typography sx={{ fontSize: 13, color: '#7B8794', p: 2 }}>当前筛选下没有作业</Typography>}
              </Paper>
              )}
            </>
          )}
          {tab === 'quantity' && (
            <Paper variant="outlined" sx={{ overflowX: 'auto' }}>
              <Table size="small">
                <TableHead><TableRow>{['工程类别', '单位', '目标量', '累计完成', '完成%', '计划至今', '计划%', '差额'].map((h) => <TableCell key={h} sx={{ fontWeight: 700 }}>{h}</TableCell>)}</TableRow></TableHead>
                <TableBody>
                  {data.quantity_groups.map((g) => (
                    <TableRow key={g.group + g.unit}>
                      <TableCell>{g.group}</TableCell><TableCell>{g.unit}</TableCell><TableCell>{fmtNum(g.target)}</TableCell>
                      <TableCell>{fmtNum(g.actual)}</TableCell><TableCell>{g.actual_pct ?? '—'}</TableCell>
                      <TableCell>{fmtNum(g.planned_to_date)}</TableCell><TableCell>{g.planned_pct ?? '—'}</TableCell>
                      <TableCell sx={{ color: g.planned_to_date !== null && g.actual < g.planned_to_date ? '#C0392B' : '#2E7D5B' }}>{g.planned_to_date !== null ? fmtNum(g.actual - g.planned_to_date) : '—'}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
              <Typography sx={{ fontSize: 12, color: '#7B8794', p: 1 }}>实物量只在同单位内合计；照片识别不计入工程量；待审核报量不计入。</Typography>
            </Paper>
          )}
          {tab === 'value' && (
            <Grid container spacing={2}>
              <Grid item xs={12} md={8}>
                <Grid container spacing={1.5} sx={{ mb: 1.5 }}>
                  <Grid item xs={4}><KpiCard label="EV 已批准产值" value={fmtMoney(v?.ev, v?.currency)} sub={`${v?.ev_pct ?? '—'}%`} /></Grid>
                  <Grid item xs={4}><KpiCard label="PV 计划产值（至今）" value={fmtMoney(v?.pv, v?.currency)} sub={`${v?.pv_pct ?? '—'}%`} /></Grid>
                  <Grid item xs={4}><KpiCard label="SPI = EV / PV" value={v?.spi ?? '—'} tone={v?.spi && v.spi < 0.9 ? 'bad' : 'good'} sub={`BAC ${fmtMoney(v?.bac, v?.currency)}`} /></Grid>
                </Grid>
                <Paper variant="outlined" sx={{ p: 1 }}><WeeklyValueChart weekly={data.weekly} height={300} /></Paper>
              </Grid>
              <Grid item xs={12} md={4}>
                <SectionTitle>导入周度产值台账</SectionTitle>
                <Paper variant="outlined" sx={{ p: 1.5 }}>
                  <Typography sx={{ fontSize: 12.5, color: '#5A6675', mb: 1 }}>CSV/XLSX：week_start, week_end, output_value, currency, planned_value, note。真实台账与仿真分开存储，只有真实台账参与对账。<Button size="small" onClick={downloadTemplate}>下载模板</Button></Typography>
                  <Stack gap={1}>
                    <input type="file" accept=".csv,.xlsx" onChange={(e) => setFile(e.target.files?.[0] || null)} />
                    <TextField select size="small" label="数据性质" value={kind} onChange={(e) => setKind(e.target.value)}>
                      <MenuItem value="real_import">真实台账</MenuItem><MenuItem value="synthetic">仿真（仅演示）</MenuItem>
                    </TextField>
                    <FormControlLabel control={<Checkbox size="small" checked={replace} onChange={(e) => setReplace(e.target.checked)} />} label="替换已有周" />
                    <Button variant="outlined" disabled={!file} onClick={doImport}>导入</Button>
                    {importMsg && <Typography sx={{ fontSize: 12.5 }}>{importMsg}</Typography>}
                  </Stack>
                </Paper>
              </Grid>
            </Grid>
          )}
          {tab === 'method' && (
            <Paper variant="outlined" sx={{ p: 2 }}>
              {Object.entries(data.method).map(([k, m]) => <Typography key={k} sx={{ fontSize: 13.5, mb: 1 }}>• <b>{{ quantity: '实物量', value: '产值', schedule: '工期' }[k] || k}</b>：{m}</Typography>)}
              <Typography sx={{ fontSize: 13, color: '#5A6675', mt: 1 }}>边界：P6 自报的实物完成%不作为计划值；照片识别不计工程量；批准实绩是项目内审核口径，不等于业主计量认证；缺价格、单位、日历时显示未知，不补零。</Typography>
            </Paper>
          )}
        </>
      )}
      <ActivityDrawer activity={act} projectId={currentProject.id} onClose={() => setAct(null)} method={data?.method} />
    </Box>
  )
}

export default ProgressPage
