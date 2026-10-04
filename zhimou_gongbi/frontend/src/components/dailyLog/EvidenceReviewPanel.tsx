import React, { useEffect, useRef, useState } from 'react'
import { Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Paper, Stack, TextField, Typography } from '@mui/material'
import FactCheckOutlinedIcon from '@mui/icons-material/FactCheckOutlined'
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { useAuth } from '../../hooks/useAuth'
import { useProject } from '../../store/ProjectContext'
import { evidenceReviewsApi, type EvidenceCitation, type EvidenceFinding, type EvidenceReview, type EvidenceSource } from '../../api/evidenceReviews'
import { useUIContext } from '../../store/UIContext'
import { withReturnContext } from '../../utils/returnContext'

const labels: Record<string, string> = { daily_log: '施工日报', image: '现场影像', image_input: '本次原图', actual_entry: '批准实绩', work_task: '施工任务', ai_observation: '固定识别尝试', p6_task: 'P6参考作业', p6_import: 'P6来源批次', task_plan_mapping: '人工确认的计划关联' }
const fields: Record<string, string> = { date: '施工日期', completion: '完成情况', process: '工序内容', construction_part: '施工部位', issues: '现场问题', next_day_plan: '次日计划', crew: '施工班组', personnel: '人员投入', machinery: '机械投入', materials: '材料使用', confirmed_facts: '人工确认事实', quantity_done: '完成工程量', quantity: '实绩数量', quantity_unit: '工程量单位', unit: '任务/实绩单位', image_ids: '绑定影像', image_id: '影像', capture_time: '拍摄时间', source_kind: '来源性质', content_sha256: '原件摘要', byte_sha256: '核查时原件摘要', recorded_sha256: '上传记录摘要', capture_date_basis: '日期依据', target_quantity: '任务目标量', work_task_id: '施工任务', personnel_count: '现场人数', machinery_count: '机械台数', planned_end: '计划结束日期', status: '记录状态', id: '对象标识', input_image_sha256: '识别时的影像摘要' }
const valueText = (value: unknown) => value == null ? '未知/未填写' : typeof value === 'object' ? JSON.stringify(value) : String(value)
const message = (e: unknown) => (e as { response?: { data?: { message?: string } }; message?: string })?.response?.data?.message || (e as Error)?.message || '证据核查暂时不可用，请重试'

interface Props {
  logId: string
  version: number
  sourceKey: string
  dirty: boolean
  disabled: boolean
  canApply: boolean
  onBusyChange: (busy: boolean) => void
  onApplySuggestion: (text: string) => void
}

const EvidenceReviewPanel: React.FC<Props> = ({ logId, version, sourceKey, dirty, disabled, canApply, onBusyChange, onApplySuggestion }) => {
  const { user, token, canCreateRecords } = useAuth()
  const { currentProject, projectKey } = useProject()
  const navigate = useNavigate()
  const location = useLocation()
  const [params] = useSearchParams()
  const focusedReview = params.get('focus_evidence_review_id') || ''
  const { requestNavigation } = useUIContext()
  const scope = JSON.stringify([user?.id, token, currentProject?.id, projectKey, logId, version, sourceKey])
  const scopeRef = useRef(scope); scopeRef.current = scope
  const alive = useRef(false), epoch = useRef(0), running = useRef(false)
  const busyCallback = useRef(onBusyChange); busyCallback.current = onBusyChange
  const [reviews, setReviews] = useState<EvidenceReview[]>([])
  const [selected, setSelected] = useState('')
  const [loadedScope, setLoadedScope] = useState('')
  const [loading, setLoading] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [historyReload, setHistoryReload] = useState(0)
  const [citationError, setCitationError] = useState('')
  const [source, setSource] = useState<{ ref: EvidenceCitation; item: EvidenceSource; scope: string; reviewId: string } | null>(null)
  const [applied, setApplied] = useState('')
  const [ruleExpansion, setRuleExpansion] = useState<{ scope: string; reviewId: string; expanded: boolean } | null>(null)
  const [reviewMode, setReviewMode] = useState<'joint_images' | 'records'>('joint_images')
  const fresh = (key: string, request: number) => alive.current && scopeRef.current === key && epoch.current === request && localStorage.getItem('token') === token

  useEffect(() => {
    alive.current = true
    const request = ++epoch.current
    running.current = false; setBusy(false); busyCallback.current(false)
    setReviews([]); setSelected(''); setLoadedScope(''); setSource(null); setError(''); setCitationError(''); setApplied(''); setRuleExpansion(null); setLoading(true); setReviewMode('joint_images')
    evidenceReviewsApi.list(logId).then(res => {
      if (!fresh(scope, request)) return
      const items = res.data || []
      setReviews(items); setSelected(focusedReview ? items.find(item => item.id === focusedReview)?.id || '' : items[0]?.id || ''); setLoadedScope(scope)
    }).catch(e => { if (fresh(scope, request)) setError(message(e)) })
      .finally(() => { if (fresh(scope, request)) setLoading(false) })
    return () => { alive.current = false; epoch.current += 1; running.current = false; busyCallback.current(false) }
    // 作用域包括身份/项目/日报版本和绑定影像；异步结果不得跨作用域进入。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scope, historyReload, focusedReview])

  const run = async () => {
    if (disabled || dirty || running.current || !canCreateRecords || localStorage.getItem('token') !== token) return
    const key = scope, request = ++epoch.current
    running.current = true; setBusy(true); busyCallback.current(true); setError(''); setCitationError(''); setApplied('')
    try {
      const res = await evidenceReviewsApi.generate(logId, version, true, reviewMode)
      if (!fresh(key, request)) return
      setReviews(current => [res.data, ...current.filter(item => item.id !== res.data.id)].slice(0, 5))
      setSelected(res.data.id); setLoadedScope(key); setRuleExpansion(null)
    } catch (e) {
      if (fresh(key, request)) setError(message(e))
    } finally {
      if (fresh(key, request)) { running.current = false; setBusy(false); busyCallback.current(false) }
    }
  }
  const visible = loadedScope === scope ? reviews : []
  const review = visible.find(item => item.id === selected)
  const missingFocusedReview = loadedScope === scope && !!focusedReview && !review && !visible.some(item => item.id === focusedReview)
  // Keep the server index with each item: display order must not change adoption identity.
  const indexedFindings = review?.findings.map((finding, index) => ({ finding, index })) || []
  const aiFindings = indexedFindings.filter(({ finding }) => finding.origin === 'ai')
  const otherRules = indexedFindings.filter(({ finding }) => finding.origin !== 'ai')
  const completedAiFindings = review?.model_status === 'completed' && aiFindings.length > 0
  const rulesExpanded = ruleExpansion?.scope === scope && ruleExpansion.reviewId === review?.id
    ? ruleExpansion.expanded : !completedAiFindings
  const visibleSource = source?.scope === scope && source.reviewId === review?.id ? source : null
  const actualMode = review?.review_mode || review?.context_snapshot.review_mode || 'records'
  const imageInputs = review?.context_snapshot.sources.filter(item => item.source_kind === 'image_input') || []
  const unknownCaptureDates = imageInputs.filter(item => !item.data.capture_time).length
  const current = !!review?.current_match && review.log_version === version && !dirty
  const canAdopt = canApply && current && !disabled && !busy && localStorage.getItem('token') === token
  const showSource = (ref: EvidenceCitation) => {
    const item = review?.context_snapshot.sources.find(candidate => candidate.source_kind === ref.source_kind && candidate.source_id === ref.source_id && candidate.source_version === ref.source_version && candidate.content_sha256 === ref.content_sha256)
    setCitationError('')
    if (item && review) setSource({ ref, item, scope, reviewId: review.id })
    else setCitationError('该引用缺少匹配的固定来源或版本，无法定位。请核对核查记录，不能用其他来源替代。')
  }
  const originalLink = () => {
    if (!visibleSource) return ''
    const { item } = visibleSource
    if (item.source_kind === 'daily_log') {
      const query = new URLSearchParams()
      if (item.source_version != null) query.set('source_log_version', String(item.source_version))
      return `/daily-logs/${encodeURIComponent(item.source_id)}${query.size ? `?${query}` : ''}`
    }
    if (['image', 'image_input'].includes(item.source_kind)) return `/images?focus=${encodeURIComponent(item.source_id)}`
    if (item.source_kind === 'ai_observation' && item.data.primary_image_id) return `/images?focus=${encodeURIComponent(String(item.data.primary_image_id))}`
    if (item.source_kind === 'actual_entry' && item.data.source_log_id) {
      const query = new URLSearchParams({ source_entry_id: item.source_id })
      if (item.data.source_revision != null) query.set('source_revision', String(item.data.source_revision))
      return `/daily-logs/${encodeURIComponent(String(item.data.source_log_id))}?${query}`
    }
    if (['project_manager', 'manager', 'admin'].includes(user?.role || '') && ['p6_task', 'p6_import'].includes(item.source_kind)) return `/project-control/plan/p6?import_id=${encodeURIComponent(String(item.data.import_id || item.source_id))}`
    return ''
  }
  const renderFinding = ({ finding, index }: { finding: EvidenceFinding; index: number }) => <Box key={`${review!.id}:${index}`} sx={{ borderTop: '1px solid #E2E8F0', pt: 1.5 }}>
    <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap"><Typography variant="body2" fontWeight={600}>{finding.title}</Typography><Chip size="small" variant="outlined" label={finding.origin === 'ai' ? `${({ images: 'AI影像疑点', mixed: 'AI综合疑点', records: 'AI记录疑点' })[finding.evidence_basis || 'records']} · 待核对` : '规则检查'} /></Stack>
    <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5, whiteSpace: 'pre-wrap' }}>{finding.detail}</Typography>
    <Stack direction="row" gap={0.5} flexWrap="wrap" sx={{ mt: 0.5 }}>{finding.citations.map((ref, n) => <Button key={n} size="small" onClick={() => showSource(ref)}>{labels[ref.source_kind] || ref.source_kind} · {fields[ref.field_path] || ref.field_path}</Button>)}</Stack>
    {finding.suggestion?.field === 'next_day_plan' && <Box sx={{ bgcolor: '#F5F8FB', p: 1, mt: 0.5 }}><Typography variant="body2">补证建议：{finding.suggestion.text}</Typography>{canApply && <Button size="small" disabled={!canAdopt || applied.includes(`|${index}|`)} onClick={() => {
      if (!canAdopt || localStorage.getItem('token') !== token) return
      onApplySuggestion(`【待确认的补证建议】${finding.suggestion!.text}`); setApplied(value => value + `|${index}|`)
    }}>加入次日计划草稿</Button>}</Box>}
  </Box>
  return <Paper variant="outlined" sx={{ p: 2, mb: 2 }} data-testid="evidence-review-panel">
    <Stack direction="row" gap={1} alignItems="center" justifyContent="space-between" flexWrap="wrap">
      <Box><Typography component="h2" sx={{ fontSize: 15, fontWeight: 700 }}>证据核查</Typography><Typography variant="body2" color="text.secondary">联合查看本次现场照片，对照日报、同任务批准历史和 P6 参考，定位疑点并提出补证建议。</Typography></Box>
      {canCreateRecords && <Stack direction="row" alignItems="center" gap={1} flexWrap="wrap" sx={{ width: { xs: '100%', sm: 'auto' } }}>
        <TextField id="evidence-review-mode" select size="small" label="核查依据" value={reviewMode} disabled={disabled || busy || loading} onChange={e => setReviewMode(e.target.value as 'records' | 'joint_images')} sx={{ minWidth: 190, flex: { xs: 1, sm: 'initial' } }}>
          <MenuItem value="joint_images">现场原图联合核查</MenuItem><MenuItem value="records">核对已保存记录</MenuItem>
        </TextField>
        <Button startIcon={busy ? <CircularProgress size={16} /> : <FactCheckOutlinedIcon />} variant="outlined" disabled={disabled || dirty || busy || loading} onClick={run}>{busy ? '正在核查…' : reviewMode === 'joint_images' ? '联合核查现场影像' : '核查已保存证据'}</Button>
      </Stack>}
    </Stack>
    {dirty && <Alert severity="info" sx={{ mt: 1 }}>先保存本次修改，再核查该版本。已有结果只供参考，不能采纳到已变化的草稿。</Alert>}
    {error && <Alert severity="warning" sx={{ mt: 1 }}>
      <Box>{error}</Box><Typography variant="body2">核查暂不可用，已保存的事实与影像保留，可按岗位权限继续人工填写或复核。</Typography>
      <Button size="small" disabled={disabled || busy || loading} onClick={() => setHistoryReload(value => value + 1)}>重新读取核查记录</Button>
    </Alert>}
    {citationError && <Alert severity="warning" sx={{ mt: 1 }}>{citationError}</Alert>}
    {missingFocusedReview && <Alert severity="warning" sx={{ mt: 1 }}>来源核查记录当前不可用，未替换为其他记录。{visible.length > 0 && <Button size="small" onClick={() => setSelected(visible[0].id)}>查看当前核查记录</Button>}</Alert>}
    {loading && <Typography variant="caption" display="block" sx={{ mt: 1 }}>正在读取核查历史…</Typography>}
    {visible.length > 1 && <TextField select size="small" label="核查记录" value={selected} onChange={e => { setSelected(e.target.value); setApplied(''); setCitationError(''); setRuleExpansion(null) }} disabled={busy} sx={{ mt: 1.5, minWidth: 220, maxWidth: '100%' }}>{visible.map(item => <MenuItem key={item.id} value={item.id}>{item.created_at.slice(0, 16).replace('T', ' ')} · 日报 v{item.log_version}</MenuItem>)}</TextField>}
    {!review && !loading && !error && !missingFocusedReview && <Typography variant="body2" color="text.secondary" sx={{ mt: 1.5 }}>{canCreateRecords ? '核查结果会列出具体疑点、引用位置和补证建议；不会修改你的事实或替你批准。' : '尚无核查记录。资料员可查看已有结果及引用来源。'}</Typography>}
    {review && <Box sx={{ mt: 1.5 }}>
      <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap" sx={{ mb: 1 }}><Chip size="small" variant="outlined" label={actualMode === 'joint_images' ? '现场原图联合核查' : '已保存记录核查'} /><Typography variant="caption" color="text.secondary">{actualMode === 'joint_images' ? imageInputs.length ? `本次调用输入 ${imageInputs.length} 张原图${unknownCaptureDates ? ` · ${unknownCaptureDates} 张拍摄日期待核` : ''}` : '本次未送入原图，仅保留规则检查' : '核对保存的文字、固定识别结果和来源记录，未重新读取原图'}</Typography></Stack>
      {!current && <Alert severity="warning" sx={{ mb: 1 }}>上下文已变化：此记录保留为历史，请重新核查当前保存版本；旧建议不能直接采纳。</Alert>}
      <Alert severity={review.model_status === 'completed' ? 'info' : 'warning'} sx={{ mb: 1.5 }}>{review.model_note || '模型结果需人工核对'}{review.model_status === 'completed' && <Typography variant="caption" display="block">{review.provider} / {review.model_name} · 引用匹配不代表语义判断已获确认</Typography>}</Alert>
      <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 1 }}>发生日期截至 {review.context_snapshot.as_of} · 已知事实截至 {review.context_snapshot.fact_cutoff.slice(0, 19).replace('T', ' ')} · {review.context_snapshot.sources.length} 项固定来源</Typography>
      {!review.findings.length && <Alert severity="info">本次范围内未发现可定位疑点；这不代表证据完全充分或工程验收通过。</Alert>}
      <Stack spacing={1.5}>
        {!!aiFindings.length && <Stack spacing={1.5} data-testid="evidence-ai-findings">{aiFindings.map(renderFinding)}</Stack>}
        {!!otherRules.length && <Box data-testid="evidence-rule-findings" sx={{ borderTop: '1px solid #E2E8F0', pt: 1 }}>
          <Stack direction="row" gap={1} alignItems="center" justifyContent="space-between" flexWrap="wrap">
            <Typography variant="body2" fontWeight={600}>规则检查 · {otherRules.length} 项待核</Typography>
            <Button size="small" data-testid="evidence-rules-toggle" aria-expanded={rulesExpanded} aria-controls={`evidence-rules-${review.id}`} onClick={() => setRuleExpansion({ scope, reviewId: review.id, expanded: !rulesExpanded })}>{rulesExpanded ? '收起规则详情' : '展开规则详情'}</Button>
          </Stack>
          {!rulesExpanded && <Typography data-testid="evidence-rules-summary" variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>需核对：{otherRules.map(({ finding }) => finding.title).join('；')}。展开查看依据和补证建议。</Typography>}
          <Stack id={`evidence-rules-${review.id}`} data-testid="evidence-rules-details" spacing={1.5} hidden={!rulesExpanded} sx={{ display: rulesExpanded ? 'flex' : 'none', mt: 0.5 }}>{otherRules.map(renderFinding)}</Stack>
        </Box>}
      </Stack>
      <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1.5 }}>核查只给建议。采纳后仍需保存、人工确认与独立复核；数量、单位和审批状态不会被自动改写。</Typography>
    </Box>}
    <Dialog open={!!visibleSource} onClose={() => setSource(null)} fullWidth maxWidth="sm">
      <DialogTitle>定位引用来源</DialogTitle><DialogContent>{visibleSource && <Stack spacing={1}><Typography>{labels[visibleSource.ref.source_kind] || visibleSource.ref.source_kind} · {String(visibleSource.item.data.original_filename || visibleSource.item.data.date || visibleSource.item.data.task_code || '')}</Typography><Typography variant="body2">{fields[visibleSource.ref.field_path] || visibleSource.ref.field_path}：{valueText(visibleSource.ref.value)}</Typography>{visibleSource.item.source_kind === 'image_input' && <Typography variant="body2" color="text.secondary">拍摄时间：{valueText(visibleSource.item.data.capture_time)}。{visibleSource.item.data.recorded_sha256 ? '已与上传记录摘要比对；影像内容仍需人工核对。' : '缺少上传时的原件摘要，只固定了本次读取的内容。'}</Typography>}<Typography variant="caption" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>固定对象 {visibleSource.ref.source_id} · 版本 {visibleSource.ref.source_version ?? '未提供'}<br />摘要 {visibleSource.ref.content_sha256}</Typography><Typography variant="body2" color="text.secondary">以上为核查时固定的引用值。原记录可能已变化，请结合版本核对。</Typography></Stack>}</DialogContent>
      <DialogActions><Button onClick={() => setSource(null)}>关闭</Button>{originalLink() && <Button disabled={disabled || busy} onClick={() => {
        const link = originalLink(), returnParams = new URLSearchParams(location.search)
        returnParams.set('focus_evidence_review_id', review!.id)
        requestNavigation(() => { setSource(null); navigate(withReturnContext(link, `${location.pathname}?${returnParams}`)) })
      }}>打开原记录</Button>}</DialogActions>
    </Dialog>
  </Paper>
}
export default EvidenceReviewPanel
