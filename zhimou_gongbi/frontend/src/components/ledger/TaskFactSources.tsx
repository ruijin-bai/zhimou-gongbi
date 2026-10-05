import { useEffect, useRef, useState } from 'react'
import { Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, CircularProgress, Paper, Stack, Typography } from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { useLocation, useNavigate } from 'react-router-dom'
import { factLedgerApi, type TaskFactEntries, type TaskFactEntry } from '../../api/factLedger'
import { useClosureContext } from '../issue-warning/closureContext'
import { useUIContext } from '../../store/UIContext'
import { ledgerSourceLabel } from '../../utils/ledgerLabels'
import { readTaskSourceOffset, sameFactCutoff, taskSourceReturnLink } from '../../utils/taskEvidenceContext'
import TaskSourceImageDrawer from './TaskSourceImageDrawer'
import { colors } from '../../theme/tokens'

export default function TaskFactSources({ projectId, taskId, asOf, factCutoff, includeClosed, onOffsetChange }: { projectId: string; taskId: string; asOf: string; factCutoff: string; includeClosed: boolean; onOffsetChange?: (offset: number) => void }) {
  const { key, projectId: currentProjectId, isCurrent } = useClosureContext()
  const { requestNavigation } = useUIContext()
  const location = useLocation(), navigate = useNavigate()
  const initialPage = readTaskSourceOffset(new URLSearchParams(location.search), taskId)
  const [offset, setOffset] = useState(initialPage.offset), [retry, setRetry] = useState(0)
  const [selectedImage, setSelectedImage] = useState<{ scope: string; entry: TaskFactEntry; id: string } | null>(null)
  useEffect(() => { onOffsetChange?.(offset) }, [offset, onOffsetChange])
  const scope = `${key}:${projectId}:${taskId}:${asOf}:${factCutoff}:${offset}`
  const live = useRef(scope); live.current = scope
  const [read, setRead] = useState<{ scope: string; data?: TaskFactEntries; error?: string } | null>(null)
  useEffect(() => {
    let active = true
    if (initialPage.error || projectId !== currentProjectId || !isCurrent(key)) return
    factLedgerApi.taskEntries(taskId, { project_id: projectId, as_of: asOf || undefined, fact_cutoff: factCutoff || undefined, offset, limit: 50 }).then(res => {
      if (!active || live.current !== scope || !isCurrent(key)) return
      const data = res.data
      if (!data || data.project_id !== projectId || data.work_task_id !== taskId || data.as_of !== (asOf || null) || !sameFactCutoff(data.fact_cutoff, factCutoff) || data.offset !== offset || data.items.some(row => row.work_task_id !== taskId)) throw new Error('来源账本与当前任务或截点不一致，请重新读取')
      setRead({ scope, data })
    }).catch(error => { if (active && live.current === scope && isCurrent(key)) setRead({ scope, error: error?.message || '来源账本读取失败' }) })
    return () => { active = false }
  }, [scope, retry, projectId, currentProjectId, taskId, asOf, factCutoff, offset, key, isCurrent, initialPage.error])
  const result = read?.scope === scope && projectId === currentProjectId && isCurrent(key) ? read : null
  const returnLink = taskSourceReturnLink(location.search, taskId, offset, { asOf, factCutoff, includeClosed })
  const openLog = (entry: TaskFactEntry) => {
    if (live.current !== scope || !isCurrent(key)) return
    const from = returnLink
    const target = new URLSearchParams({ from, source_entry_id: entry.id })
    if (entry.source_revision != null) target.set('source_revision', String(entry.source_revision))
    requestNavigation(() => navigate(`/daily-logs/${encodeURIComponent(entry.source_log_id!)}?${target}`))
  }
  return <Paper variant="outlined" sx={{ p: 2, mt: 2 }} aria-label="实绩来源逐笔核对">
    <Typography variant="subtitle2">实绩来源 · 逐笔核对批准量与影像引用</Typography>
    <Typography variant="caption" color="text.secondary" display="block" sx={{ my: 1 }}>数量与来源版本取发布账本快照；日报打开后显示当前记录，请与下列发布修订核对。冲正、替代行保留，不合并成新的原始事实。</Typography>
    {initialPage.error ? <Alert severity="error">{initialPage.error}</Alert> : !result ? <Stack direction="row" gap={1}><CircularProgress size={16} />正在读取来源账本…</Stack> : result.error ? <Alert severity="error" action={<Button onClick={() => setRetry(x => x + 1)}>重读来源</Button>}>{result.error}；不能当作没有实绩或影像。</Alert> : <>
      {!result.data?.items.length && <Typography variant="body2" color="text.secondary">当前任务与截点没有已发布账本行；未知值不补零。</Typography>}
      <Stack spacing={1}>{result.data?.items.map(entry => <Box key={entry.id} sx={{ borderBottom: `1px solid ${colors.border}`, py: 1, overflowWrap: 'anywhere' }}>
        <Stack direction="row" gap={1} flexWrap="wrap" alignItems="center"><Typography variant="body2" fontWeight={600}>{entry.occurrence_date} · {entry.quantity} {entry.unit} · {entry.metric_code === 'quantity' ? '工程量' : entry.metric_code}</Typography><Typography variant="caption">{ledgerSourceLabel(entry.source_kind)} · {entry.kind === 'reversal' ? '冲正' : entry.kind === 'replacement' ? '替代' : entry.kind === 'original' ? '原始发布' : entry.kind}</Typography></Stack>
        <Typography variant="caption" color="text.secondary" display="block">入账 {entry.released_at.replace('T', ' ').replace(/Z$/, '')} UTC · 日报发布修订 {entry.source_revision ?? '未记录'} · 冻结影像引用 {entry.evidence_image_ids.length} 张</Typography>
        {entry.source_log_id ? <Button size="small" onClick={() => openLog(entry)}>回查日报与影像</Button> : <Typography variant="caption" color="warning.dark">无来源日报引用，不能猜配原图。</Typography>}
        <Typography variant="caption" color="text.secondary" display="block">账本 {entry.id}{entry.corrects_entry_id ? ` · 更正原行 ${entry.corrects_entry_id}` : ''}</Typography>
        <Typography variant="body2">冻结单价 {entry.unit_price ?? '未知'} {entry.currency || ''} · 逐行产值 {entry.amount_snapshot ?? (entry.unit_price == null ? '未知' : '旧聚合口径')} {entry.currency || ''}{entry.pricing_basis?.version_number ? ` · 价格版本 ${entry.pricing_basis.version_number}` : ''}</Typography>
        {entry.pricing_basis?.components?.map((part, index) => <Typography key={index} variant="caption" color="text.secondary" display="block">{part.boq_code} · 来源 {part.source_ref} / {part.source_version} · 份额 {part.share ?? '未知'} · 换算 {part.conversion_factor || '1'} · 单价 {part.rate ?? '未知'} {part.currency || ''}/{part.unit}</Typography>)}
        {!!entry.evidence_image_ids.length && <Accordion disableGutters elevation={0} sx={{ '&:before': { display: 'none' } }}><AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="caption">发布时的影像标识</Typography></AccordionSummary><AccordionDetails><Typography variant="caption" color="text.secondary" display="block">按发布引用读取当前文件，无法访问时不以日报当前图集替代。</Typography><Stack spacing={1} sx={{ mt: 1 }}>{entry.evidence_image_ids.map((id, index) => <Box key={`${id}:${index}`}><Button size="small" onClick={() => { if (isCurrent(key) && live.current === scope) setSelectedImage({ scope, entry, id }) }}>查看引用影像 {index + 1}</Button><Typography variant="caption" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>{id}</Typography></Box>)}</Stack></AccordionDetails></Accordion>}
      </Box>)}</Stack>
      {offset > 0 || result.data?.has_more ? <Stack direction={{ xs: 'column', sm: 'row' }} gap={1} alignItems="flex-start" sx={{ mt: 1 }}><Typography variant="caption" color="text.secondary">每页最多50笔；核对合计仍取完整任务账本。</Typography><Stack direction="row" sx={{ flexShrink: 0 }}><Button size="small" disabled={offset === 0} onClick={() => setOffset(x => Math.max(0, x - 50))}>上一页来源</Button><Button size="small" disabled={!result.data?.has_more || offset >= 100000} onClick={() => setOffset(x => x + 50)}>下一页来源</Button></Stack></Stack> : !!result.data?.items.length && <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>已列出当前截点下的全部发布行。</Typography>}
    </>}
    {selectedImage?.scope === scope && result?.data && <TaskSourceImageDrawer projectId={projectId} imageId={selectedImage.id} sourceContext={{ entryId: selectedImage.entry.id, sourceLogId: selectedImage.entry.source_log_id, sourceRevision: selectedImage.entry.source_revision, asOf, factCutoff, from: returnLink }} onClose={() => setSelectedImage(null)} />}
  </Paper>
}
