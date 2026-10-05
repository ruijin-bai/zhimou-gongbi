/** 现场闭环共享组件：鉴权图片、建议卡片、依据列表、引擎标签、指标卡、周度曲线 */
import React, { useEffect, useState } from 'react'
import {
  Box, Button, Chip, Collapse, Dialog, DialogActions, DialogContent, DialogTitle, Paper, Stack, TextField, Tooltip, Typography,
} from '@mui/material'
import ReactECharts from 'echarts-for-react'
import { getImageApiUrl, getImageObjectUrl } from '../../api/images'
import { SUGGESTION_KIND_LABEL } from './labels'
import {
  ENGINE_LABEL, SEVERITY_COLOR, SEVERITY_LABEL, STATUS_LABEL, fmtMoney, siteloopApi,
  type Evidence, type Suggestion, type WeekPoint,
} from '../../api/siteloop'

export const AuthImg: React.FC<{ id: string; height?: number; width?: number | string; full?: boolean; alt?: string }> = ({ id, height = 120, width = '100%', full, alt }) => {
  const [url, setUrl] = useState<string | null>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let active = true
    let created: string | null = null
    getImageObjectUrl(getImageApiUrl(id, full ? 'file' : 'thumbnail')).then((u) => {
      created = u
      if (active) setUrl(u)
    }).catch(() => active && setFailed(true))
    return () => { active = false; if (created) URL.revokeObjectURL(created) }
  }, [id, full])
  if (failed) return <Box sx={{ height, width, bgcolor: '#EEF2F6', display: 'grid', placeItems: 'center', fontSize: 12, color: '#5A6675' }}>图片不可用</Box>
  if (!url) return <Box sx={{ height, width, bgcolor: '#EEF2F6' }} />
  return <Box component="img" src={url} alt={alt || '现场照片'} sx={{ height, width, objectFit: 'cover', borderRadius: 1, display: 'block' }} />
}

export const SeverityChip: React.FC<{ severity: string }> = ({ severity }) => (
  <Chip size="small" label={SEVERITY_LABEL[severity] || severity}
        sx={{ bgcolor: SEVERITY_COLOR[severity] || '#5A6675', color: '#fff', fontWeight: 700, height: 22 }} />
)

export const EngineChip: React.FC<{ engine?: string | null }> = ({ engine }) => (
  <Tooltip title={engine || ''}><Chip size="small" variant="outlined" label={ENGINE_LABEL(engine)} sx={{ height: 22, fontSize: 11 }} /></Tooltip>
)

const EVIDENCE_TYPE: Record<string, string> = {
  p6_task: 'P6作业', metric: '计算指标', actual_entries: '账本实绩', daily_logs: '日报', daily_log: '日报', site_image: '照片',
  issues: '问题', work_task: '施工任务', boq_item: '清单项', p6_relations: '逻辑关系', ai_observation: '照片AI观察',
  weekly_value_record: '周产值台账', daily_logs_pending: '待审日报',
}

const KEY_LABEL: Record<string, string> = {
  baseline: '基线窗口', current_finish: '当前计划完成', total_float_days: '总浮时(天)', is_critical: '关键', calendar: '日历',
  actual: '实际', planned_to_date: '计划至今', target: '目标量', unit: '单位', recent_rate: '近期日均', window: '统计窗口',
  required_rate: '按期所需日产', forecast_finish: '预测完成', slip_workdays: '滞后(工作日)', capture_time: '拍摄时间',
  source_kind: '来源', quantity: '数量', net: '已入账净量', cues: '关键词', unit_price: '单价', score: '匹配分',
  ratio_sum: '分配合计',
}
const SOURCE_TEXT: Record<string, string> = { synthetic: '仿真', real_capture: '现场采集', demo: '演示', legacy_unknown: '来源未知' }
const scalar = (k: string, x: unknown) => {
  if (typeof x === 'boolean') return x ? '是' : '否'
  if (k === 'source_kind') return SOURCE_TEXT[String(x)] || String(x)
  if (k === 'capture_time') return String(x).slice(0, 16).replace('T', ' ')
  return valueText(x)
}

const valueText = (v: unknown): string => {
  if (v === null || v === undefined) return ''
  if (typeof v === 'string' || typeof v === 'number' || typeof v === 'boolean') return String(v)
  if (Array.isArray(v)) return v.map(valueText).join('；')
  return Object.entries(v as Record<string, unknown>).filter(([, x]) => x !== null && x !== undefined && x !== '')
    .map(([k, x]) => `${KEY_LABEL[k] || k}：${scalar(k, x)}`).join('，')
}

export const EvidenceList: React.FC<{ evidence: Evidence[]; dense?: boolean }> = ({ evidence, dense }) => (
  <Stack gap={0.75}>
    {evidence.map((e, i) => (
      <Box key={i} sx={{ display: 'flex', gap: 1, alignItems: 'flex-start', fontSize: 12.5 }}>
        <Chip size="small" label={EVIDENCE_TYPE[e.type] || e.type} sx={{ height: 20, fontSize: 11, flexShrink: 0 }} />
        <Box sx={{ minWidth: 0 }}>
          <Typography component="span" sx={{ fontSize: 12.5, fontWeight: 600 }}>{e.label}</Typography>
          {e.value !== null && e.value !== undefined && (
            <Typography component="div" sx={{ fontSize: 12, color: '#5A6675', wordBreak: 'break-all' }}>{valueText(e.value)}</Typography>
          )}
          {e.type === 'site_image' && !dense && <Box sx={{ mt: 0.5, width: 220 }}><AuthImg id={e.id} height={130} /></Box>}
          {!dense && e.id && e.type !== 'metric' && (
            <Typography sx={{ fontSize: 10.5, color: '#9AA5B1', fontFamily: 'monospace' }}>ID {e.id.slice(0, 80)}</Typography>
          )}
        </Box>
      </Box>
    ))}
  </Stack>
)

interface SuggestionCardProps {
  s: Suggestion
  onChanged?: () => void
  /** 自定义主操作（如"确认为整改单"），替代通用采纳 */
  primary?: React.ReactNode
  compact?: boolean
}

export const SuggestionCard: React.FC<SuggestionCardProps> = ({ s, onChanged, primary, compact }) => {
  const [open, setOpen] = useState(!compact)
  const [rejecting, setRejecting] = useState(false)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const act = async (decision: string, n?: string) => {
    setBusy(true); setErr('')
    try {
      await siteloopApi.decide(s.id, { decision, note: n })
      setRejecting(false)
      onChanged?.()
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <Paper variant="outlined" sx={{ p: 1.5, borderLeft: `4px solid ${SEVERITY_COLOR[s.severity] || '#5A6675'}` }} data-testid="suggestion-card">
      <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap" sx={{ mb: 0.5 }}>
        <SeverityChip severity={s.severity} />
        <Chip size="small" label={s.agent_name} sx={{ height: 22, bgcolor: '#E8F1F8', color: '#1565A0', fontWeight: 600 }} />
        {SUGGESTION_KIND_LABEL[s.kind] && <Chip size="small" variant="outlined" label={SUGGESTION_KIND_LABEL[s.kind]} sx={{ height: 22 }} />}
        {s.status !== 'open' && <Chip size="small" label={STATUS_LABEL[s.status] || s.status} sx={{ height: 22 }} />}
        <Typography sx={{ fontSize: 11, color: '#9AA5B1', ml: 'auto' }}>{s.created_at?.slice(5, 16).replace('T', ' ')}</Typography>
      </Stack>
      <Typography sx={{ fontWeight: 700, fontSize: 14, cursor: 'pointer' }} onClick={() => setOpen(!open)}>{s.title}</Typography>
      <Collapse in={open}>
        {s.body && <Typography sx={{ fontSize: 13, whiteSpace: 'pre-wrap', color: '#334155', mt: 0.75 }}>{s.body}</Typography>}
        <Typography sx={{ fontSize: 11.5, fontWeight: 700, color: '#5A6675', mt: 1, mb: 0.5 }}>依据（可回查）</Typography>
        <EvidenceList evidence={s.evidence} />
        {s.decision_note && <Typography sx={{ fontSize: 12, mt: 1, color: '#5A6675' }}>处置说明：{s.decision_note}</Typography>}
        {s.result_type && <Typography sx={{ fontSize: 12, color: '#2E7D5B' }}>已形成{({ issue: '跟进/整改事项', work_task: '任务价格依据' } as Record<string, string>)[s.result_type] || '业务记录'}（编号 {s.result_id?.slice(0, 8)}）</Typography>}
      </Collapse>
      {err && <Typography color="error" sx={{ fontSize: 12, mt: 0.5 }}>{err}</Typography>}
      {s.status === 'open' && (
        <Stack direction="row" gap={1} sx={{ mt: 1 }} flexWrap="wrap">
          {primary ?? <Button size="small" variant="contained" disabled={busy} onClick={() => act('accepted')}>采纳</Button>}
          <Button size="small" color="inherit" disabled={busy} onClick={() => setRejecting(true)}>驳回</Button>
          {!open && <Button size="small" onClick={() => setOpen(true)}>看依据</Button>}
        </Stack>
      )}
      <Dialog open={rejecting} onClose={() => setRejecting(false)} fullWidth maxWidth="xs">
        <DialogTitle>驳回建议</DialogTitle>
        <DialogContent>
          <TextField autoFocus fullWidth multiline minRows={2} label="驳回理由（用于改进Agent）" value={note} onChange={(e) => setNote(e.target.value)} sx={{ mt: 1 }} />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setRejecting(false)}>取消</Button>
          <Button variant="contained" color="error" disabled={!note.trim() || busy} onClick={() => act('rejected', note)}>驳回</Button>
        </DialogActions>
      </Dialog>
    </Paper>
  )
}

export const KpiCard: React.FC<{ label: string; value: React.ReactNode; sub?: React.ReactNode; tone?: 'good' | 'warn' | 'bad' | 'neutral'; onClick?: () => void; testId?: string }> = ({ label, value, sub, tone = 'neutral', onClick, testId }) => {
  const color = { good: '#2E7D5B', warn: '#B07800', bad: '#C0392B', neutral: '#1F2933' }[tone]
  return (
    <Paper variant="outlined" data-testid={testId} onClick={onClick} sx={{ p: 1.75, cursor: onClick ? 'pointer' : 'default', height: '100%', '&:hover': onClick ? { borderColor: '#1565A0' } : undefined }}>
      <Typography sx={{ fontSize: 12, color: '#5A6675', fontWeight: 600 }}>{label}</Typography>
      <Typography sx={{ fontSize: 26, fontWeight: 800, color, lineHeight: 1.25, mt: 0.5 }}>{value}</Typography>
      {sub && <Typography sx={{ fontSize: 12, color: '#5A6675', mt: 0.25 }}>{sub}</Typography>}
    </Paper>
  )
}

export const SectionTitle: React.FC<{ children: React.ReactNode; action?: React.ReactNode; hint?: string; spaced?: boolean }> = ({ children, action, hint, spaced }) => (
  <Stack direction="row" alignItems="center" gap={1} sx={{ mb: 1.25, mt: spaced ? 3 : 0.5 }}>
    <Typography sx={{ fontWeight: 800, fontSize: 15.5 }}>{children}</Typography>
    {hint && <Typography sx={{ fontSize: 12, color: '#7B8794' }}>{hint}</Typography>}
    <Box sx={{ ml: 'auto' }}>{action}</Box>
  </Stack>
)

export const WeeklyValueChart: React.FC<{ weekly: WeekPoint[]; height?: number; cumulative?: boolean }> = ({ weekly, height = 260, cumulative = true }) => {
  const currencies = [...new Set(weekly.map((w) => w.currency))]
  const currency = currencies[0]
  const rows = weekly.filter((w) => w.currency === currency)
  if (!rows.length) return <Box sx={{ height, display: 'grid', placeItems: 'center', color: '#7B8794', fontSize: 13 }}>暂无可绘制的周度产值</Box>
  const acc = (key: keyof WeekPoint) => {
    let sum = 0
    return rows.map((r) => {
      const v = r[key] as number | null
      if (v === null || v === undefined) return cumulative ? null : null
      sum += v
      return cumulative ? Math.round(sum) : Math.round(v)
    })
  }
  const series: any[] = [
    { name: '计划产值PV', type: 'line', data: acc('pv'), smooth: true, lineStyle: { type: 'dashed', color: '#7B8794' }, itemStyle: { color: '#7B8794' }, symbol: 'none' },
    { name: '已批准产值EV（账本）', type: 'line', data: acc('ev'), smooth: true, itemStyle: { color: '#1565A0' }, areaStyle: { opacity: 0.08 } },
  ]
  if (rows.some((r) => r.external_real !== null)) series.push({ name: '外部台账（真实导入）', type: 'line', data: acc('external_real'), itemStyle: { color: '#2E7D5B' } })
  if (rows.some((r) => r.external_synthetic !== null)) series.push({ name: '外部台账（仿真）', type: 'line', data: acc('external_synthetic'), itemStyle: { color: '#B85E22' }, lineStyle: { type: 'dotted' } })
  return (
    <ReactECharts style={{ height }} option={{
      animation: false,
      grid: { left: 60, right: 16, top: 36, bottom: 30 },
      tooltip: { trigger: 'axis', valueFormatter: (v: number) => (v === null || v === undefined ? '—' : fmtMoney(v, currency)) },
      legend: { top: 0, textStyle: { fontSize: 11 } },
      xAxis: { type: 'category', data: rows.map((r) => r.week_start.slice(5)), axisLabel: { fontSize: 10 } },
      yAxis: { type: 'value', axisLabel: { formatter: (v: number) => fmtMoney(v), fontSize: 10 } },
      series,
    }} />
  )
}

export const ConfirmTextDialog: React.FC<{ open: boolean; title: string; label: string; onClose: () => void; onSubmit: (text: string) => Promise<void> | void; required?: boolean }> = ({ open, title, label, onClose, onSubmit, required = true }) => {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  return (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth="xs">
      <DialogTitle>{title}</DialogTitle>
      <DialogContent><TextField autoFocus fullWidth multiline minRows={2} label={label} value={text} onChange={(e) => setText(e.target.value)} sx={{ mt: 1 }} /></DialogContent>
      <DialogActions>
        <Button onClick={onClose}>取消</Button>
        <Button variant="contained" disabled={busy || (required && !text.trim())} onClick={async () => { setBusy(true); try { await onSubmit(text) } finally { setBusy(false) } }}>确定</Button>
      </DialogActions>
    </Dialog>
  )
}
