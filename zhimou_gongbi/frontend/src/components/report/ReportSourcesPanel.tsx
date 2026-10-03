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
  TableHead, TableRow, Typography,
} from '@mui/material'
import { useNavigate } from 'react-router-dom'
import { useUIContext } from '../../store/UIContext'
import { useAuth } from '../../hooks/useAuth'
import RefreshIcon from '@mui/icons-material/Refresh'
import {
  reportSourcesApi,
  type ReportIntegrityResult,
  type ReportSourceItem,
  type ReportSourcesResult,
} from '../../api/reports'
import {
  emptySourcesNotice, fmtCapturedAt, shortHash, sourceKindLabel, summarizeIntegrity, verdictMeta,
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
  if (item.source_kind === 'work_task' || item.source_kind === 'actual_entry') return { href: '/project-control/ledger?view=tasks', label: '核对施工台账' }
  if (item.source_kind === 'issue') return { href: `/issues?issue_id=${encodeURIComponent(item.source_id)}`, label: '打开问题记录' }
  return item.link ? { href: item.link, label: `打开${kindLabel(item.source_kind)}` } : null
}

const TONE_STYLE: Record<'ok' | 'bad' | 'unknown', { color: string; bg: string }> = {
  ok: { color: '#1F7A45', bg: '#E8F5EC' },
  bad: { color: '#C0392B', bg: '#FDECEA' },
  // 关键：unverifiable 用中性灰蓝，绝不用绿色 —— 没查到不等于没问题
  unknown: { color: '#5A6675', bg: '#EEF2F6' },
}

const ReportSourcesPanel: React.FC<{ kind: 'weekly' | 'monthly'; reportId?: string | null; returnTo?: string }> = ({ kind, reportId, returnTo = '/project-control/reports' }) => {
  const navigate = useNavigate()
  const { requestNavigation } = useUIContext()
  const { canEditReports } = useAuth()
  const [sources, setSources] = useState<ReportSourcesResult | null>(null)
  const [integrity, setIntegrity] = useState<ReportIntegrityResult | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const request = useRef(0)
  const scope = useRef('')
  scope.current = `${kind}:${reportId || ''}`

  const load = useCallback(async () => {
    if (!reportId) { setSources(null); setIntegrity(null); return }
    const ticket = ++request.current
    const key = scope.current
    const fresh = () => ticket === request.current && key === scope.current
    setLoading(true)
    setError('')
    try {
      const [s, i] = await Promise.all([
        reportSourcesApi.sources(kind, reportId),
        reportSourcesApi.integrity(kind, reportId),
      ])
      if (!fresh()) return
      setSources(s.data || null)
      setIntegrity(i.data || null)
    } catch (e) {
      if (!fresh()) return
      setError(errText(e, '来源与完整性加载失败'))
      setSources(null)
      setIntegrity(null)
    } finally {
      if (fresh()) setLoading(false)
    }
  }, [kind, reportId])

  useEffect(() => { load(); return () => { request.current += 1 } }, [load])

  if (!reportId) return null

  if (loading) {
    return (
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, p: 2, color: '#5A6675' }}>
        <CircularProgress size={18} /> 正在加载来源清单与完整性…
      </Box>
    )
  }

  const summary = summarizeIntegrity(integrity)
  const meta = verdictMeta(integrity?.verdict)
  const tone = TONE_STYLE[summary.tone]
  const items = sources?.items || []
  const sourceStateLabel = sources?.source_state === 'legacy_unknown' ? '历史件未保存来源基线'
    : sources?.frozen ? '来源已固化' : '来源尚未固化'

  return (
    <Paper variant="outlined" sx={{ p: 2, mb: 2 }}>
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

      {integrity && (
        <Typography sx={{ fontSize: 11.5, color: '#7B8794', mt: 0.75 }}>
          {items.length ? `共 ${summary.totalSources} 条来源：未变 ${summary.intact} 条、已变化 ${summary.changedCount} 条、无法核验 ${summary.unverifiableCount} 条` : sourceStateLabel}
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

      {items.length === 0 ? (
        <Alert severity="warning" sx={{ mt: 1.5 }}>
          这份报告未保存可回查的来源清单，无法核验。请作为待核对材料使用；重新生成报告后再核对当前来源。
        </Alert>
      ) : (
        <Box sx={{ mt: 1.5, overflowX: 'auto' }}>
          <Table size="small"><TableHead><TableRow><TableCell>来源资料</TableCell><TableCell>保存版本</TableCell><TableCell>核验情况</TableCell><TableCell align="right">回查</TableCell></TableRow></TableHead><TableBody>{items.map(item => {
            const frozen = frozenNote(item.note)
            const target = destination(item, canEditReports)
            const changed = integrity?.changed.some(value => value.source_id === item.source_id)
            const unknown = integrity?.unverifiable.some(value => value.source_id === item.source_id)
            const label = changed ? '已变化' : unknown ? '无法核验' : summary.passed ? '未变化' : '待核对'
            return <TableRow key={`${item.source_kind}:${item.source_id}`}><TableCell>
              <Typography variant="body2" fontWeight={600}>{kindLabel(item.source_kind)} · {frozen ? String(frozen.snapshot?.task_name || frozen.snapshot?.process_name || frozen.snapshot?.title || item.source_id.slice(0, 8)) : item.note || item.source_id.slice(0, 8)}</Typography>
              <Box component="details" sx={{ mt: 0.75 }}><Typography component="summary" variant="caption" color="text.secondary" sx={{ cursor: 'pointer' }}>查看固化标识</Typography><Box sx={{ mt: 0.75, maxWidth: 420, overflowWrap: 'anywhere' }}><Typography variant="caption" component="div">来源编号：{item.source_id}</Typography><Typography variant="caption" component="div" title={item.content_sha256 || ''}>内容标识：{shortHash(item.content_sha256)}</Typography><Typography variant="caption" component="div">固化时间：{fmtCapturedAt(item.captured_at)}</Typography></Box></Box>
              {frozen && <Box component="details" sx={{ mt: 0.75 }}><Typography component="summary" variant="caption" sx={{ cursor: 'pointer' }}>查看完整冻结记录</Typography><Typography variant="caption" component="div" sx={{ overflowWrap: 'anywhere' }}>记录 SHA256：{frozen.snapshot_sha256 || '未提供'}</Typography><Box component="pre" sx={{ fontSize: 12, maxWidth: { xs: 210, md: 480 }, maxHeight: 260, overflow: 'auto', whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{JSON.stringify(frozen.snapshot, null, 2)}</Box></Box>}
            </TableCell><TableCell>{item.source_version == null ? '未提供' : `v${item.source_version}`}</TableCell><TableCell><Chip size="small" variant="outlined" color={changed ? 'warning' : summary.passed ? 'success' : 'default'} label={label} /></TableCell><TableCell align="right">{target ? <Button size="small" onClick={() => requestNavigation(() => navigate(`${target.href}${target.href.includes('?') ? '&' : '?'}from=${encodeURIComponent(returnTo)}`))}>{target.label}</Button> : '请查看完整冻结记录'}</TableCell></TableRow>
          })}</TableBody></Table>
        </Box>
      )}

      <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1.5 }}>
        此处核验报告与保存来源是否一致；工程真实性与计量认证仍需相应岗位审核。
      </Typography>
      <Box component="details" sx={{ mt: 1.5, borderTop: '1px solid', borderColor: 'divider', pt: 1.5 }}>
        <Typography component="summary" variant="caption" color="text.secondary" sx={{ cursor: 'pointer' }}>核验口径与原始说明</Typography>
        <Stack spacing={1} sx={{ mt: 1.5, overflowWrap: 'anywhere' }}>
          {integrity?.limits.map((limit, index) => <Typography key={index} variant="caption">{limit}</Typography>)}
          {items.length === 0 && <><Typography variant="caption">{emptySourcesNotice(sources)}</Typography>{summary.reasons.map((reason, index) => <Typography key={`reason-${index}`} variant="caption">{reason}</Typography>)}{integrity?.unverifiable.map((item, index) => <Typography key={`unknown-${index}`} variant="caption">{item.reason}</Typography>)}</>}
          <Typography variant="caption">来源内容标识在生成报告时保存；来源修改显示“已变化”。没有可比对的基线时显示“无法核验”，不代表通过。</Typography>
        </Stack>
      </Box>
    </Paper>
  )
}

export default ReportSourcesPanel
