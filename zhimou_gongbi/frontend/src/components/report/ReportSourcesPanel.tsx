/**
 * ReportSourcesPanel —— 报表来源与完整性（T14）
 *
 * ## 为什么需要它
 * T13 在服务端把"这份报告的每个数字来自哪条日报/哪张图"记成了可追溯的来源清单，
 * 但如果界面上看不到，复核人依然只能"相信报告"。这个面板把三件事摆到台面上：
 * 1. **来源清单**：每条来源的类型、版本、内容哈希、抓取时间，并能跳回原始记录；
 * 2. **完整性判定**：intact / changed / unverifiable —— 其中 unverifiable **不等于通过**，
 *    必须显式显示为"无法核验"，避免把"没查到"当成"没问题"；
 * 3. **局限说明**：后端返回的 limits 原样展示，不隐藏口径缺口。
 */
import React, { useCallback, useEffect, useState, useRef } from 'react'
import {
  Alert, Box, Button, Chip, CircularProgress, Paper, Stack, Table, TableBody, TableCell,
  TableHead, TableRow, Typography, useMediaQuery, useTheme,
} from '@mui/material'
import { useNavigate } from 'react-router-dom'
import { useUIContext } from '../../store/UIContext'
import { useAuth } from '../../hooks/useAuth'
import { useProject } from '../../store/ProjectContext'
import { isContextReturnPath, withReturnContext } from '../../utils/returnContext'
import RefreshIcon from '@mui/icons-material/Refresh'
import {
  reportSourcesApi,
  type ReportIntegrityResult,
  type ReportSourceItem,
  type ReportSourcesResult,
} from '../../api/reports'
import {
  canSubmitReportFacts, emptySourcesNotice, fmtCapturedAt, shortHash, sourceKindLabel, summarizeIntegrity, verdictMeta,
} from '../../utils/reportSources'

const errText = (e: unknown, fallback: string): string => {
  const anyE = e as { response?: { data?: { message?: string } }; message?: string }
  return anyE?.response?.data?.message || anyE?.message || fallback
}

const NEW_KINDS: Record<string, string> = { p6_task: 'P6 作业', p6_import: 'P6 导入批次',
  task_plan_mapping: '任务计划关联', work_task: '施工任务', issue: '问题记录' }
const kindLabel = (kind: string) => NEW_KINDS[kind] || sourceKindLabel(kind)
function frozenNote(note: string | null) {
  try {
    const parsed = JSON.parse(note || '') as { snapshot?: Record<string, unknown>; snapshot_sha256?: string }
    return parsed.snapshot && typeof parsed.snapshot === 'object' ? parsed : null
  } catch { return null }
}

function destination(item: ReportSourceItem, canViewPlan: boolean) {
  if (['p6_task', 'p6_import', 'task_plan_mapping'].includes(item.source_kind)) {
    const data = frozenNote(item.note)?.snapshot
    const importId = item.source_kind === 'p6_import' ? item.source_id : data?.import_id
    return canViewPlan && typeof importId === 'string' ? { href: `/project-control/plan/p6?import_id=${encodeURIComponent(importId)}`, label: '核对P6批次' } : null
  }
  if (item.source_kind === 'daily_log') {
    const query = new URLSearchParams()
    if (item.source_version != null) query.set('report_source_log_version', String(item.source_version))
    return { href: `/daily-logs/${encodeURIComponent(item.source_id)}${query.size ? `?${query}` : ''}`, label: '打开日报' }
  }
  if (item.source_kind === 'work_task') return { href: `/project-control/ledger?view=tasks&focus_task_id=${encodeURIComponent(item.source_id)}`, label: '核对当前施工任务' }
  if (item.source_kind === 'actual_entry') {
    const data = frozenNote(item.note)?.snapshot
    if (typeof data?.source_log_id === 'string') {
      const query = new URLSearchParams({ source_entry_id: item.source_id })
      if (data.source_revision != null) query.set('source_revision', String(data.source_revision))
      return { href: `/daily-logs/${encodeURIComponent(data.source_log_id)}?${query}`, label: '打开实绩来源日报' }
    }
    return typeof data?.work_task_id === 'string' ? { href: `/project-control/ledger?view=tasks&focus_task_id=${encodeURIComponent(data.work_task_id)}`, label: '核对当前施工任务' } : null
  }
  if (item.source_kind === 'issue') return { href: `/issues?issue_id=${encodeURIComponent(item.source_id)}`, label: '打开问题记录' }
  return typeof item.link === 'string' && isContextReturnPath(item.link) ? { href: item.link, label: `打开${kindLabel(item.source_kind)}` } : null
}

const TONE_STYLE: Record<'ok' | 'bad' | 'unknown', { color: string; bg: string }> = {
  ok: { color: '#1F7A45', bg: '#E8F5EC' },
  bad: { color: '#C0392B', bg: '#FDECEA' },
  // 关键：unverifiable 用中性灰蓝，绝不用绿色 —— 没查到不等于没问题
  unknown: { color: '#5A6675', bg: '#EEF2F6' },
}

const ReportSourcesPanel: React.FC<{ kind: 'weekly' | 'monthly'; reportId?: string | null; returnTo?: string; valueReport?: boolean }> = ({ kind, reportId, returnTo = '/project-control/reports', valueReport = false }) => {
  const navigate = useNavigate()
  const { requestNavigation } = useUIContext()
  const { canEditReports, user, token } = useAuth()
  const { currentProject, projectKey } = useProject()
  const mobile = useMediaQuery(useTheme().breakpoints.down('sm'))
  const [sources, setSources] = useState<ReportSourcesResult | null>(null)
  const [integrity, setIntegrity] = useState<ReportIntegrityResult | null>(null)
  const [facts, setFacts] = useState<ReportIntegrityResult | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const request = useRef(0)
  const scope = useRef('')
  const scopeKey = `${user?.id}:${token}:${currentProject?.id}:${projectKey}:${kind}:${reportId || ''}`
  scope.current = scopeKey

  const load = useCallback(async () => {
    if (!reportId) { setSources(null); setIntegrity(null); return }
    const ticket = ++request.current
    const key = scope.current
    const fresh = () => ticket === request.current && key === scope.current && localStorage.getItem('token') === token
    setLoading(true)
    setError('')
    setSources(null); setIntegrity(null); setFacts(null)
    try {
      const [s, i, f] = await Promise.allSettled([
        reportSourcesApi.sources(kind, reportId),
        reportSourcesApi.integrity(kind, reportId),
        valueReport ? reportSourcesApi.integrity(kind, reportId, true) : Promise.resolve(null),
      ])
      if (!fresh()) return
      const errors: string[] = []
      if (s.status === 'fulfilled' && s.value.data?.report_id === reportId && s.value.data.report_kind === kind && Array.isArray(s.value.data.items)) setSources(s.value.data)
      else errors.push(s.status === 'rejected' ? `来源清单读取失败：${errText(s.reason, '请重试')}` : '来源清单与所选报告不一致或未返回，请重新读取。')
      if (i.status === 'fulfilled' && i.value.data?.report_id === reportId && i.value.data.report_kind === kind && Array.isArray(i.value.data.changed) && Array.isArray(i.value.data.unverifiable) && Array.isArray(i.value.data.limits)) setIntegrity(i.value.data)
      else errors.push(i.status === 'rejected' ? `完整性核验失败：${errText(i.reason, '请重试')}` : '完整性结果与所选报告不一致或未返回，请重新核验。')
      if (valueReport) {
        if (f.status === 'fulfilled' && f.value?.data.report_id === reportId && f.value.data.report_kind === kind) setFacts(f.value.data)
        else errors.push('报告数字来源核验失败，请重试；不能据附件核验结果代替数字核验。')
      }
      setError(errors.join('；'))
    } catch (e) {
      if (!fresh()) return
      setError(errText(e, '来源与完整性加载失败'))
      setSources(null)
      setIntegrity(null)
    } finally {
      if (fresh()) setLoading(false)
    }
  }, [kind, reportId, scopeKey, token, valueReport])

  useEffect(() => { load(); return () => { request.current += 1 } }, [load])

  if (!reportId) return null

  if (loading) {
    return (
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, p: 2, color: '#5A6675' }}>
        <CircularProgress size={18} /> 正在加载来源清单与完整性…
      </Box>
    )
  }

  const comparableIntegrity = sources?.items.length && integrity?.total_sources === sources.items.length ? integrity : null
  const summary = summarizeIntegrity(comparableIntegrity)
  const meta = verdictMeta(summary.passed ? 'intact' : summary.tone === 'bad' ? 'changed' : 'unverifiable')
  const tone = TONE_STYLE[summary.tone]
  const items = sources?.items || []
  const sourceStateLabel = sources?.source_state === 'legacy_unknown' ? '历史件未保存来源基线'
    : sources?.frozen ? '来源已固化' : '来源尚未固化'
  const rows = items.map(item => {
    const changed = integrity?.changed.some(value => value.source_id === item.source_id)
    const unknown = integrity?.unverifiable.some(value => value.source_id === item.source_id)
    return { item, changed, label: changed ? '已变化' : unknown ? '无法核验' : summary.passed ? '未变化' : '待核对', frozen: frozenNote(item.note), target: user?.role === 'viewer' ? null : destination(item, canEditReports) }
  })
  const sourceDetails = ({ item, frozen }: typeof rows[number]) => <>
    <Typography variant="body2" fontWeight={600} sx={{ overflowWrap: 'anywhere' }}>{kindLabel(item.source_kind)} · {frozen ? String(frozen.snapshot?.task_name || frozen.snapshot?.process_name || frozen.snapshot?.title || item.source_id.slice(0, 8)) : item.note || item.source_id.slice(0, 8)}</Typography>
    <Box component="details" sx={{ mt: 0.75 }}><Typography component="summary" variant="caption" color="text.secondary" sx={{ cursor: 'pointer' }}>查看固化标识</Typography><Box sx={{ mt: 0.75, maxWidth: 420, overflowWrap: 'anywhere' }}><Typography variant="caption" component="div">来源编号：{item.source_id}</Typography><Typography variant="caption" component="div" title={item.content_sha256 || ''}>内容标识：{shortHash(item.content_sha256)}</Typography><Typography variant="caption" component="div">固化时间：{fmtCapturedAt(item.captured_at)}</Typography></Box></Box>
    {frozen && <Box component="details" sx={{ mt: 0.75 }}><Typography component="summary" variant="caption" sx={{ cursor: 'pointer' }}>查看完整冻结记录</Typography><Typography variant="caption" component="div" sx={{ overflowWrap: 'anywhere' }}>记录 SHA256：{frozen.snapshot_sha256 || '未提供'}</Typography><Box component="pre" sx={{ fontSize: 12, maxWidth: { xs: '100%', md: 480 }, maxHeight: 260, overflow: 'auto', whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{JSON.stringify(frozen.snapshot, null, 2)}</Box></Box>}
  </>
  const sourceStatus = (row: typeof rows[number]) => <Chip size="small" variant="outlined" color={row.changed ? 'warning' : summary.passed ? 'success' : 'default'} label={row.label} />
  const sourceAction = ({ target }: typeof rows[number]) => target ? <Button size="small" onClick={() => requestNavigation(() => navigate(withReturnContext(target.href, returnTo)))}>{target.label}</Button> : <Typography variant="caption">{user?.role === 'viewer' ? '来源摘要只读' : '请查看完整冻结记录'}</Typography>

  return (
    <Paper variant="outlined" sx={{ p: 2, mb: 2 }} data-testid="report-sources-panel">
      <Stack direction="row" alignItems="center" spacing={1} sx={{ flexWrap: 'wrap', rowGap: 0.5 }}>
        <Typography sx={{ fontSize: 13.5, fontWeight: 700, color: '#1F2933' }}>
          数据来源与完整性
        </Typography>
        <Chip
          label={meta.label}
          size="small"
          sx={{ height: 21, fontSize: 11.5, fontWeight: 700, bgcolor: tone.bg, color: tone.color }}
        />
        {sources?.frozen && (
          <Chip label="已冻结" size="small" sx={{ height: 21, fontSize: 11.5, bgcolor: '#EAF2F9', color: '#1565A0' }} />
        )}
        <Box sx={{ flexGrow: 1 }} />
        <Button size="small" startIcon={<RefreshIcon />} onClick={load} sx={{ textTransform: 'none' }}>
          重新核验
        </Button>
      </Stack>

      {error && <Alert severity="error" sx={{ mt: 1.5 }}>{error}</Alert>}
      {valueReport && facts && <Alert severity={canSubmitReportFacts(facts) ? 'info' : 'warning'} sx={{ mt: 1.5 }}>
        {canSubmitReportFacts(facts) ? `报告数字来源已核验（${facts.total_sources} 条）；没有照片或可选附件无法核验，不影响上报。下方保留包含附件的完整核验结果。` : '报告数字来源尚未通过核验，请核对变化或缺失的业务记录。'}
      </Alert>}
      {sources && integrity && sources.items.length !== integrity.total_sources && <Alert severity="warning" sx={{ mt: 1.5 }}>来源清单与核验数量不一致，尚不能判定全部来源未变。请重新核验。</Alert>}

      {integrity && (
        <Typography sx={{ fontSize: 11.5, color: '#7B8794', mt: 0.75 }}>
          {sources && items.length ? comparableIntegrity ? `共 ${summary.totalSources} 条来源：未变 ${summary.intact} 条、已变化 ${summary.changedCount} 条、无法核验 ${summary.unverifiableCount} 条` : `已读取 ${items.length} 条来源；核验结果待核对` : sources ? sourceStateLabel : '来源清单尚未读取，不能判断完整性'}
          {items.length && sources?.source_state ? ` · ${sourceStateLabel}` : ''}
        </Typography>
      )}

      {/* 未通过时必须说明原因，避免"只是没变绿"被当成通过 */}
      {integrity && items.length > 0 && !summary.passed && summary.reasons.length > 0 && (
        <Alert severity={summary.tone === 'bad' ? 'warning' : 'info'} sx={{ mt: 1, py: 0.4 }}>
          {summary.reasons.map((reason, index) => (
            <Typography key={index} sx={{ fontSize: 12 }}>· 未通过核验：{reason}</Typography>
          ))}
        </Alert>
      )}

      {integrity && summary.changedCount > 0 && (
        <Alert severity="warning" sx={{ mt: 1.25, py: 0.4 }}>
          {integrity.changed.map((item, index) => (
            <Typography key={`${item.source_id}-${index}`} sx={{ fontSize: 12 }}>
              · 来源 {item.source_id} 已变化：{item.reason}（记录 {shortHash(item.expected_sha256)} → 当前 {shortHash(item.current_sha256)}）
            </Typography>
          ))}
        </Alert>
      )}

      {integrity && items.length > 0 && summary.unverifiableCount > 0 && (
        <Alert severity="info" sx={{ mt: 1, py: 0.4, bgcolor: '#F2F7FC', color: '#0F5A99' }}>
          {integrity.unverifiable.map((item, index) => (
            <Typography key={`${item.source_id}-${index}`} sx={{ fontSize: 12 }}>
              · {item.source_id ? `来源 ${item.source_id}` : '未保存来源基线'} 无法核验：{item.reason}
            </Typography>
          ))}
        </Alert>
      )}

      {!sources ? <Alert severity="warning" sx={{ mt: 1.5 }}>来源清单尚未读取，无法据此判断报告有没有来源。请重新核验。</Alert> : items.length === 0 ? (
        <Alert severity={valueReport && facts && canSubmitReportFacts(facts) ? 'info' : 'warning'} sx={{ mt: 1.5 }}>
          {valueReport && facts && canSubmitReportFacts(facts) ? '本次冻结范围没有业务来源记录；产值按未知保留，可提交该版本。' : '这份报告未保存可回查的来源清单，无法核验。请作为待核对材料使用；重新生成报告后再核对当前来源。'}
        </Alert>
      ) : mobile ? <Stack spacing={1.5} sx={{ mt: 1.5 }}>{rows.map(row => <Box key={`${row.item.source_kind}:${row.item.source_id}`} data-testid={`report-source-${row.item.source_kind}-${row.item.source_id}`} sx={{ borderTop: '1px solid', borderColor: 'divider', pt: 1.5, minWidth: 0 }}>
        {sourceDetails(row)}<Stack direction="row" alignItems="center" gap={1} flexWrap="wrap" sx={{ mt: 1 }}><Typography variant="caption">保存版本：{row.item.source_version == null ? '未提供' : `v${row.item.source_version}`}</Typography>{sourceStatus(row)}</Stack><Box sx={{ mt: 0.5 }}>{sourceAction(row)}</Box>
      </Box>)}</Stack> : (
        <Box sx={{ mt: 1.5, overflowX: 'auto' }}>
          <Table size="small"><TableHead><TableRow><TableCell>来源资料</TableCell><TableCell>保存版本</TableCell><TableCell>核验情况</TableCell><TableCell align="right">回查</TableCell></TableRow></TableHead><TableBody>{rows.map(row => <TableRow key={`${row.item.source_kind}:${row.item.source_id}`} data-testid={`report-source-${row.item.source_kind}-${row.item.source_id}`}><TableCell>{sourceDetails(row)}</TableCell><TableCell>{row.item.source_version == null ? '未提供' : `v${row.item.source_version}`}</TableCell><TableCell>{sourceStatus(row)}</TableCell><TableCell align="right">{sourceAction(row)}</TableCell></TableRow>)}</TableBody></Table>
        </Box>
      )}

      <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1.5 }}>
        此处核验报告与保存来源是否一致；工程真实性与计量认证仍需相应岗位审核。
      </Typography>
      <Box component="details" sx={{ mt: 1.5, borderTop: '1px solid', borderColor: 'divider', pt: 1.5 }}>
        <Typography component="summary" variant="caption" color="text.secondary" sx={{ cursor: 'pointer' }}>核验口径与原始说明</Typography>
        <Stack spacing={1} sx={{ mt: 1.5, overflowWrap: 'anywhere' }}>
          {integrity?.limits.map((limit, index) => <Typography key={index} variant="caption">{limit}</Typography>)}
          {sources && items.length === 0 && <><Typography variant="caption">{emptySourcesNotice(sources)}</Typography>{summary.reasons.map((reason, index) => <Typography key={`reason-${index}`} variant="caption">{reason}</Typography>)}{integrity?.unverifiable.map((item, index) => <Typography key={`unknown-${index}`} variant="caption">{item.reason}</Typography>)}</>}
          <Typography variant="caption">来源内容标识在生成报告时保存；来源修改显示“已变化”。没有可比对的基线时显示“无法核验”，不代表通过。</Typography>
        </Stack>
      </Box>
    </Paper>
  )
}

export default ReportSourcesPanel
