/** 作业偏差依据抽屉：计算输入、公式、原因数据、建议行动、受影响紧后作业 */
import React, { useEffect, useState } from 'react'
import { Box, Chip, Divider, Drawer, IconButton, Stack, Table, TableBody, TableCell, TableRow, Typography } from '@mui/material'
import CloseIcon from '@mui/icons-material/Close'
import { RISK_COLOR, RISK_LABEL, fmtNum, siteloopApi, type Activity, type Suggestion } from '../../api/siteloop'
import { SuggestionCard } from './shared'
import { actionFor } from './ActionFor'

const Row: React.FC<{ k: string; v: React.ReactNode; hint?: string }> = ({ k, v, hint }) => (
  <TableRow>
    <TableCell sx={{ width: 150, color: '#5A6675', fontSize: 12.5, py: 0.75 }}>{k}</TableCell>
    <TableCell sx={{ fontSize: 13, py: 0.75 }}>{v}{hint && <Typography component="div" sx={{ fontSize: 11, color: '#9AA5B1' }}>{hint}</Typography>}</TableCell>
  </TableRow>
)

const ActivityDrawer: React.FC<{ activity: Activity | null; projectId: string; onClose: () => void; method?: Record<string, string> }> = ({ activity: a, projectId, onClose, method }) => {
  const [sugs, setSugs] = useState<Suggestion[]>([])
  const load = () => {
    if (!a) return
    siteloopApi.suggestions({ project_id: projectId, subject_id: a.p6_task_id, status: 'all', agent_code: 'progress', limit: 5 })
      .then((r) => setSugs(r.data)).catch(() => setSugs([]))
  }
  useEffect(load, [a?.p6_task_id, projectId])
  if (!a) return null
  const unit = a.unit || ''
  return (
    <Drawer anchor="right" open={!!a} onClose={onClose} PaperProps={{ sx: { width: { xs: '100%', sm: 560 }, p: 2 } }}>
      <Stack direction="row" alignItems="center" gap={1}>
        <Chip size="small" label={RISK_LABEL[a.risk]} sx={{ bgcolor: RISK_COLOR[a.risk], color: '#fff', fontWeight: 700 }} />
        <Typography sx={{ fontWeight: 800, fontSize: 16 }}>{a.task_code}</Typography>
        <IconButton sx={{ ml: 'auto' }} onClick={onClose} aria-label="关闭"><CloseIcon /></IconButton>
      </Stack>
      <Typography sx={{ fontSize: 14, mb: 1 }}>{a.task_name}</Typography>
      {a.risk_reasons?.length > 0 && (
        <Box sx={{ bgcolor: '#FFF6E5', border: '1px solid #F2D49B', borderRadius: 1, p: 1, mb: 1.5 }}>
          {a.risk_reasons.map((r, i) => <Typography key={i} sx={{ fontSize: 13 }}>• {r}</Typography>)}
        </Box>
      )}
      <Typography sx={{ fontWeight: 700, fontSize: 13.5, mt: 1 }}>计算依据</Typography>
      <Table size="small">
        <TableBody>
          <Row k="P6计划窗口" v={`${a.baseline_start || '—'} ~ ${a.baseline_finish || '—'}`} hint={`当前计划完成 ${a.current_finish || '—'}；日历 ${a.calendar}${a.calendar_basis === 'calendar_days_reference' ? '（日历缺失，按日历日参考）' : ''}`} />
          <Row k="关键性/浮时" v={`${a.is_critical === null ? '未知' : a.is_critical ? '关键' : '非关键'}；总浮时 ${a.total_float_days ?? '—'} 天${a.finish_float_days !== undefined && a.finish_float_days !== a.total_float_days ? `；完成浮时 ${a.finish_float_days} 天` : ''}`} hint={`${a.critical_basis || ''}${a.float_basis ? '；比较口径：' + a.float_basis : ''}`} />
          {!a.milestone && <Row k="实物量" v={`${fmtNum(a.actual_quantity, 1)} / ${fmtNum(a.target_quantity, 1)} ${unit}（${a.actual_pct ?? '—'}%）`} hint="已批准账本净量×分配比例 / 目标量" />}
          {!a.milestone && <Row k="计划至今" v={`${fmtNum(a.planned_quantity_to_date, 1)} ${unit}（${a.planned_pct ?? '—'}%）`} hint="基线窗口内已过工作日/总工作日 × 目标量" />}
          {!a.milestone && <Row k="近期日均产量" v={`${fmtNum(a.recent_rate, 1)} ${unit}/工作日`} hint={a.recent_window} />}
          {a.required_rate ? <Row k="按期所需日产量" v={`${fmtNum(a.required_rate, 1)} ${unit}/工作日`} hint={`剩余 ${fmtNum(a.remaining_quantity, 1)} ${unit}，计划内剩余 ${a.workdays_left_in_plan} 个工作日`} /> : null}
          <Row k="预测完成" v={a.forecast_finish || '无法预测'} hint={a.forecast_basis || '剩余量÷近期日均产量→所需工作日→按作业日历推算'} />
          <Row k="滞后" v={a.slip_workdays === null || a.slip_workdays === undefined ? '—' : `${a.slip_workdays} 个工作日`} hint={a.completion_delay_lower_bound_workdays ? `超出浮时部分约 ${a.completion_delay_lower_bound_workdays} 个工作日（未重算全网）` : undefined} />
          {a.pending_quantity ? <Row k="待审核量" v={`${fmtNum(a.pending_quantity, 1)} ${unit}`} hint="尚未批准入账，不计入以上实际值" /> : null}
          {a.work_tasks?.length > 0 && <Row k="映射施工任务" v={a.work_tasks.map((w) => `${w.label}（分配${w.allocation_ratio}）`).join('；')} hint="显式映射，同一实绩分配合计≤100%" />}
          {a.entry_count !== undefined && <Row k="账本实绩行" v={`${a.entry_count} 条`} />}
        </TableBody>
      </Table>
      {a.causes && a.causes.length > 0 && (
        <>
          <Typography sx={{ fontWeight: 700, fontSize: 13.5, mt: 2 }}>可能原因（数据线索）</Typography>
          {a.causes.map((c, i) => <Typography key={i} sx={{ fontSize: 13, mt: 0.5 }}>• {c.text}<Typography component="span" sx={{ fontSize: 11, color: '#9AA5B1' }}>（{c.evidence.type}，{c.evidence.ids.length}条）</Typography></Typography>)}
        </>
      )}
      {a.downstream && a.downstream.length > 0 && (
        <>
          <Typography sx={{ fontWeight: 700, fontSize: 13.5, mt: 2 }}>受影响紧后作业（P6逻辑关系）</Typography>
          <Stack direction="row" gap={0.5} flexWrap="wrap" sx={{ mt: 0.5 }}>
            {a.downstream.map((d) => <Chip key={d.p6_task_id} size="small" label={`${d.task_code}${d.is_critical ? ' ★' : ''}`} title={d.task_name} />)}
          </Stack>
        </>
      )}
      <Divider sx={{ my: 2 }} />
      <Typography sx={{ fontWeight: 700, fontSize: 13.5, mb: 1 }}>进度分析师建议</Typography>
      {sugs.length === 0 ? <Typography sx={{ fontSize: 12.5, color: '#7B8794' }}>暂无建议（可在"进度分析"页运行进度分析师）</Typography>
        : <Stack gap={1}>{sugs.map((s) => <SuggestionCard key={s.id} s={s} onChanged={load} primary={actionFor(s, load)} />)}</Stack>}
      {method && (
        <Box sx={{ mt: 2, p: 1, bgcolor: '#F4F6F9', borderRadius: 1 }}>
          <Typography sx={{ fontSize: 11.5, fontWeight: 700, color: '#5A6675' }}>口径</Typography>
          {Object.entries(method).map(([k, v]) => <Typography key={k} sx={{ fontSize: 11.5, color: '#5A6675' }}>• {v}</Typography>)}
        </Box>
      )}
    </Drawer>
  )
}

export default ActivityDrawer
