import { useEffect, useRef, useState } from 'react'
import { Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Chip, CircularProgress, Divider, Grid, Stack, TextField, Typography } from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { p6Api } from '../../api/p6'
import type { P6NetworkResponse, P6RawRow } from '../../api/p6'

const relationNames = { FS: '完成 → 开始', SS: '开始 → 开始', FF: '完成 → 完成', SF: '开始 → 完成' }
const reasons: Record<string, string> = {
  unknown_relation_type: '关系类型未识别', missing_lag: '未记录 lag 小时',
  unresolved_predecessor: '前置作业未在本批次定位', unresolved_successor: '后置作业未在本批次定位',
  missing_predecessor_id: '缺前置作业ID', missing_successor_id: '缺后置作业ID',
  duplicate_relation: '原文件存在重复关系', network_cycle: '关系包含循环',
  duplicate_calendar_id: '同一日历ID存在多条原行', missing_calendar_id: '缺日历ID',
  calendar_worktimes_not_decoded: '工作时段和例外日尚未解码',
}
const hours = (value: string | null | undefined) => value == null ? '未记录' : `${Number(value).toLocaleString('zh-CN', { maximumFractionDigits: 6 })} 小时`
const rawLabel = (row: P6RawRow) => `原文件第 ${row.line_number} 行`

function RawRows({ rows, title = '查看原始记录' }: { rows: P6RawRow[]; title?: string }) {
  return <Accordion disableGutters elevation={0} sx={{ bgcolor: 'transparent', '&:before': { display: 'none' } }}>
    <AccordionSummary expandIcon={<ExpandMoreIcon />} sx={{ px: 0 }}><Typography variant="caption">{title}</Typography></AccordionSummary>
    <AccordionDetails sx={{ p: 0 }}><Stack spacing={1}>{rows.map((row, index) => <Box key={index}>
      <Typography variant="caption" color="text.secondary">{rawLabel(row)} · 字段和值按原列序保留</Typography>
      <TextField fullWidth multiline minRows={2} maxRows={6} value={`%F\t${row.field_names.join('\t')}\n${row.raw_line}`} inputProps={{ readOnly: true, 'aria-label': `${title} ${row.line_number}` }} sx={{ mt: .5, '& textarea': { fontFamily: 'monospace', fontSize: 12 } }} />
    </Box>)}</Stack></AccordionDetails>
  </Accordion>
}

/** 只读原始计划证据，无排程写入或自动修复；scope和epoch共同阻断迟到响应。 */
export default function P6NetworkPanel({ projectId, importId, taskId }: { projectId: string; importId: string; taskId?: string }) {
  const [result, setResult] = useState<{ scope: string; data: P6NetworkResponse } | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [retry, setRetry] = useState(0)
  const epoch = useRef(0)
  const scope = `${projectId}:${importId}:${taskId || ''}`
  useEffect(() => {
    let alive = true
    const request = ++epoch.current
    setResult(null); setError(''); setLoading(true)
    p6Api.getNetwork(importId, projectId, taskId).then(response => {
      if (!alive || request !== epoch.current) return
      const data = response.data
      if (!data || data.project_id !== projectId || data.import_id !== importId || (taskId && data.selected_task?.id !== taskId)) throw new Error('未取得当前项目与计划版本的来源记录，请重试。')
      setResult({ scope, data })
    }).catch(reason => { if (alive && request === epoch.current) setError(reason?.message || '关系与日历出处加载失败，请重试。') })
      .finally(() => { if (alive && request === epoch.current) setLoading(false) })
    return () => { alive = false }
  }, [projectId, importId, taskId, retry, scope])
  const data = result?.scope === scope ? result.data : null
  if (error) return <Alert severity="error" action={<Button color="inherit" size="small" onClick={() => setRetry(v => v + 1)}>重试出处</Button>}>{error}</Alert>
  if (loading || !data) return <Stack direction="row" spacing={1} alignItems="center" sx={{ py: 3 }}><CircularProgress size={18} /><Typography variant="body2">读取当前版本的关系与日历出处…</Typography></Stack>
  const selected = data.selected_task
  const taskName = (id: string | null, sourceId: string | null) => {
    const task = data.tasks.find(item => item.id === id) || (selected?.id === id ? selected : null)
    return task ? `${task.task_code || task.task_id} · ${task.task_name || '未记录名称'}` : `${sourceId || '未记录ID'} · 本批次未定位`
  }
  return <Stack spacing={2} sx={{ minWidth: 0 }}>
    <Box>
      <Typography variant="subtitle1" fontWeight={700}>关系与日历出处</Typography>
      <Typography variant="body2" color="text.secondary">固定查看本次导入的原始计划。后续范围表示关系可达对象，不能据此认定关键路径或损失天数。</Typography>
    </Box>
    {data.source_status === 'legacy_unknown' ? <Alert severity="warning">历史批次未保存关系与日历原行。已有导出字段仍可阅读，缺失出处不能补造；重新上传同 SHA 原文件可补充来源。</Alert> : <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
      <Chip size="small" label="原行已保存" color="primary" variant="outlined" />
      <Chip size="small" label={data.metadata?.network_status === 'resolved' ? '关系端点已解析' : data.metadata?.network_status === 'missing' ? '未提供关系记录' : '关系存在解析缺口'} variant="outlined" />
      <Chip size="small" label={data.metadata?.calendar_status === 'raw_only' ? '日历保留原文 · 尚未解码' : '未提供日历记录'} variant="outlined" />
    </Stack>}
    {selected && <Box sx={{ border: '1px solid #E2E8F0', p: 1.5 }}>
      <Typography variant="subtitle2">{selected.task_code || selected.task_id} · {selected.task_name || '未记录名称'}</Typography>
      <Grid container spacing={1} sx={{ mt: .5 }}>
        <Grid item xs={12} sm={6}><Typography variant="body2">原计划工期：{hours(selected.planned_duration_hours)}</Typography></Grid>
        <Grid item xs={12} sm={6}><Typography variant="body2">P6 导出关键标记：{selected.criticality.is_critical == null ? '未知' : selected.criticality.is_critical ? '是' : '否'}</Typography></Grid>
        <Grid item xs={12} sm={6}><Typography variant="body2">导出总浮时：{hours(selected.criticality.total_float_hours)}</Typography></Grid>
        <Grid item xs={12} sm={6}><Typography variant="body2">导出自由浮时：{hours(selected.criticality.free_float_hours)}</Typography></Grid>
      </Grid>
      <Typography variant="caption" color="text.secondary">以上是 P6 导出值，系统未重算 CPM；工期与 lag 均保留小时，不固定换算为天。</Typography>
      {selected.criticality.potential_conflict && <Alert severity="warning" sx={{ mt: 1 }}>导出关键标记与总浮时可能冲突。P6 关键判据可能不同，请回查原计划，系统不替来源作判断。</Alert>}
      {selected.source_snapshot && <RawRows rows={[selected.source_snapshot.row]} title="查看作业时间与原行" />}
    </Box>}
    <Box>
      <Typography variant="subtitle2" sx={{ mb: 1 }}>前后置关系{selected ? '' : ' · 本批次'}</Typography>
      {data.relations.length === 0 ? <Typography variant="body2" color="text.secondary">{data.source_status === 'legacy_unknown' ? '缺少关系出处，无法核验。' : '本次导入未提供当前范围的关系记录；不能推断不存在依赖。'}</Typography> : <Stack spacing={1}>
        {data.relations.map(row => <Box key={row.id} sx={{ p: 1.5, border: '1px solid #E2E8F0', overflowWrap: 'anywhere' }}>
          <Typography variant="body2" fontWeight={600}>{taskName(row.predecessor_task_id, row.predecessor_source_id)} → {taskName(row.successor_task_id, row.successor_source_id)}</Typography>
          <Typography variant="body2" sx={{ mt: .5 }}>关系：{row.relation_type ? `${row.relation_type}（${relationNames[row.relation_type]}）` : `未识别（${row.relation_type_raw || '未记录'}）`} · lag：{hours(row.lag_hours)}</Typography>
          {row.reasons.length > 0 && <Typography variant="caption" color="warning.dark">{row.reasons.map(reason => reasons[reason] || '原行字段无法可靠解析，请核对原文').join('；')}</Typography>}
          <RawRows rows={[row.raw_fields]} />
        </Box>)}
        {data.relations_truncated && <Alert severity="info">已展示 {data.relations.length} / {data.relation_total} 条关系，超过本次读取上限，范围不完整。</Alert>}
      </Stack>}
    </Box>
    <Box>
      <Typography variant="subtitle2" sx={{ mb: 1 }}>作业日历</Typography>
      {data.calendars.length === 0 ? <Typography variant="body2" color="text.secondary">当前范围没有可核对的日历原文，工作时段和例外日未知。</Typography> : <Stack spacing={1}>{data.calendars.map(calendar => <Box key={calendar.id} sx={{ p: 1.5, border: '1px solid #E2E8F0' }}>
        <Typography variant="body2" fontWeight={600}>{calendar.name || '名称未核定'} · {calendar.source_calendar_id || '未记录ID'}</Typography>
        <Typography variant="body2">源文件每日小时：{hours(calendar.day_hours)} · 每周小时：{hours(calendar.week_hours)}</Typography>
        <Typography variant="caption" color="text.secondary">工作时段和例外日保留在原文中，尚未解码；不能据此作工作日排程。</Typography>
        {calendar.reasons.includes('duplicate_calendar_id') && <Alert severity="warning" sx={{ mt: 1 }}>同一日历ID存在多条原行，未擅自选择小时口径。</Alert>}
        <RawRows rows={calendar.raw_fields.rows} title="查看日历工作时段与例外日原文" />
      </Box>)}</Stack>}
    </Box>
    {selected && <Box>
      <Typography variant="subtitle2">后续作业范围 · 拓扑参考</Typography>
      {data.downstream.has_cycle && <Alert severity="warning" sx={{ mt: 1 }}>本批次包含关系循环，不能据此认定可靠排程或关键路径。</Alert>}
      {data.downstream.items.length > 0 ? <Box component="ul" aria-label="后续作业范围" sx={{ pl: 2.5, my: 1 }}>{data.downstream.items.map(task => <Typography component="li" variant="body2" key={task.id}>{task.task_code || task.task_id} · {task.task_name || '未记录名称'}</Typography>)}</Box> : <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>未取得可解析的后续作业；未知端点和关系未纳入，不代表没有影响。</Typography>}
      {data.downstream.truncated && <Alert severity="info">已达到 {data.downstream.limit} 项上限，后续范围未完整展开。</Alert>}
    </Box>}
    <Divider />
    <Accordion disableGutters elevation={0} sx={{ '&:before': { display: 'none' } }}>
      <AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="caption">批次、文件校验与读取限制</Typography></AccordionSummary>
      <AccordionDetails><Stack spacing={1} sx={{ overflowWrap: 'anywhere' }}>
        <Typography variant="caption">导入批次：{data.import_id}<br />文件 SHA-256：{data.sha256 || '未保存'}<br />出处保存时间：{data.metadata?.captured_at || '未保存'}{data.metadata?.source === 'legacy_sha_replay' ? ' · 同源原文件补充' : ''}</Typography>
        {data.metadata?.wbs_issues?.length ? <Typography variant="caption" color="warning.dark">WBS 层级存在循环或缺父记录，路径仅作参考，需回查原计划。</Typography> : null}
        {data.metadata?.task_issues?.length ? <Typography variant="caption" color="warning.dark">部分作业原行缺失或无法解析，不能据此补造计划数据。</Typography> : null}
        {data.notes.map((note, i) => <Typography variant="caption" color="text.secondary" key={i}>{note}</Typography>)}
      </Stack></AccordionDetails>
    </Accordion>
  </Stack>
}
