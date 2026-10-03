import React, { useEffect, useRef, useState } from 'react'
import { Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Paper, Stack, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography } from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { methodComparisonsApi, type MethodCase, type MethodInspection, type MethodOverview, type MethodQueueRecord, type MethodSample, type MethodSource } from '../../api/methodComparisons'
import { getLiveToken } from '../../api/client'
import { useAuth } from '../../hooks/useAuth'
import { useProject } from '../../store/ProjectContext'

const methods: Record<string, string> = { single_image: '单图识别', evidence_check: '当日证据核查', cross_record: '跨记录核查' }
const statuses: Record<string, string> = { completed: '已完成', failed: '失败', not_run: '未执行', evaluated: '已评价', unknown: '未知', exact: '严格吻合', value_mismatch: '数值不一致', unit_mismatch: '单位不一致', miss: '缺失或文本不一致', refusal_match: '正确拒答', refusal_false: '过度拒答', refusal_wrong: '无依据作答', matched: '匹配固定标签', extra_or_duplicate: '多报或重复', invalid_citation_or_code: '引用或疑点代码无效' }
const reasons: Record<string, string> = { not_run: '未执行', failed: '执行失败', labels_missing: '缺独立疑点标签', legacy_reference: '旧输出协议，疑点不可评价', legacy_findings_without_code: '疑点缺受控代码' }
const sourceNames: Record<string, string> = { real_capture: '声明现场采集', synthetic: '合成测试', synthetic_test: '合成对照样本', demo: '演示', legacy_unknown: '来源待核' }
const findingNames: Record<string, string> = { evidence_missing: '证据缺失', record_conflict: '当日记录矛盾', history_conflict: '历史实绩冲突', plan_conflict: '计划参考冲突', image_conflict: '影像与记录冲突', unit_conflict: '单位冲突', date_conflict: '日期冲突', duplicate_evidence: '重复证据' }
const text = (value: unknown): string => value == null ? '未知 / 未填写' : typeof value === 'string' ? value : JSON.stringify(value)
const percent = (value: number | null | undefined) => value == null ? '未知' : `${(value * 100).toFixed(1)}%`
const asObject = (value: unknown): Record<string, unknown> | null => value !== null && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : null
const label = (value: string) => statuses[value] || value
const compact = { minWidth: 0, overflowWrap: 'anywhere' as const }
const pre = { fontSize: 12, m: 0, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', maxHeight: 300, overflow: 'auto' }
type FileKey = 'set' | 'manifest' | 'results'
type Selection = { sampleId: string; methodId: string; raw: unknown; sources: MethodSource[]; contextValidation: string }

function ReferenceSources({ selection }: { selection: Selection }) {
  const { sources } = selection
  if (!sources.length) return <Alert severity="warning">此引用未找到对应的冻结来源对象，不能作为已定位依据。原声明保留在上方。</Alert>
  if (sources.length > 1) return <Stack spacing={1}>
    <Alert severity="warning">无法唯一定位：当前类型与ID对应 {sources.length} 条冻结来源候选。以下保留全部原值，不选择其中一条，也不能据此认定引用正确。</Alert>
    {sources.map((source, index) => <Box key={index} data-testid="method-reference-source"><Typography variant="subtitle2">冻结来源候选 {index + 1}</Typography><Box component="pre" sx={pre}>{JSON.stringify(source, null, 2)}</Box></Box>)}
  </Stack>
  const source = sources[0], ref = asObject(selection.raw)
  const knownVersion = (value: unknown) => typeof value === 'string' ? !!value.trim() : typeof value === 'number' && Number.isFinite(value)
  const versionKnown = knownVersion(ref?.source_version) && knownVersion(source.source_version)
  const versionMatches = versionKnown && typeof ref?.source_version === typeof source.source_version && ref?.source_version === source.source_version
  const hashKnown = typeof ref?.content_sha256 === 'string' && !!ref.content_sha256.trim() && typeof source.content_sha256 === 'string' && !!source.content_sha256.trim()
  const hashMatches = hashKnown && ref?.content_sha256 === source.content_sha256
  return <Stack spacing={1}>
    <Alert severity={versionMatches && hashMatches ? 'info' : 'warning'}>
      <Typography variant="body2" data-testid="method-reference-version-status">{versionKnown ? versionMatches ? '版本一致' : '版本不匹配' : '版本未取得或格式未知，无法核对'}</Typography>
      <Typography variant="body2" data-testid="method-reference-hash-status">{hashKnown ? hashMatches ? '摘要一致' : '摘要不匹配' : '摘要未取得或格式未知，无法核对'}</Typography>
      <Typography variant="caption">这里只核对版本与摘要两项；字段和值是否吻合及最终评分仍以服务端结果为准，不能据此认定引用正确或现场事实真实。</Typography>
    </Alert>
    <Box data-testid="method-reference-source"><Typography variant="subtitle2">同一方法的冻结来源记录</Typography><Box component="pre" sx={pre}>{JSON.stringify(source, null, 2)}</Box></Box>
  </Stack>
}

function Overview({ value }: { value: MethodOverview }) {
  const finding = value.findings
  return <Paper variant="outlined" sx={{ p: 1.5, ...compact }} data-testid="method-overview" data-method-id={value.method_id}>
    <Typography component="h3" variant="subtitle2">{methods[value.method_id] || value.method_id}</Typography>
    <Typography variant="caption" color="text.secondary" sx={compact}>{value.method_id}</Typography>
    <Stack direction="row" useFlexGap flexWrap="wrap" gap={.75} sx={{ my: 1 }}><Chip size="small" label={`完整队列 ${value.queue_total}`} /><Chip size="small" variant="outlined" label={`完成 ${value.completed}`} /><Chip size="small" variant="outlined" label={`失败 ${value.failed}`} /><Chip size="small" variant="outlined" label={`未执行 ${value.not_run}`} /></Stack>
    <Typography variant="body2">执行覆盖：{value.completed}/{value.queue_total} · {percent(value.coverage)}</Typography>
    <Typography variant="body2">疑点标签覆盖：{finding.labelled}/{finding.queue_total} · {percent(finding.label_coverage)}</Typography>
    <Typography variant="body2">已标注评价覆盖：{finding.evaluated}/{finding.labelled} · {percent(finding.coverage)}</Typography>
    <Typography variant="body2">全队列评价覆盖：{finding.evaluated}/{finding.queue_total} · {percent(finding.queue_evaluation_coverage)}</Typography>
    <Typography variant="body2">疑点评价未知：{finding.unknown} 项</Typography>
    <Typography variant="body2" sx={{ mt: .75 }}>数值吻合：{value.numeric.value_correct}/{value.numeric.value_total}{value.numeric.value_total === 0 ? '（分母为空，未评价）' : ''}；单位吻合：{value.numeric.unit_correct}/{value.numeric.unit_total}{value.numeric.unit_total === 0 ? '（分母为空，未评价）' : ''}</Typography>
    <Typography variant="body2">应拒答 {value.refusal.expected} · 正确拒答 {value.refusal.correct} · 过度拒答 {value.refusal.over_refused} · 无依据作答 {value.refusal.answered_without_basis}</Typography>
    <Typography variant="body2" sx={{ mt: .75 }}>已知耗时：{text(value.known_elapsed_ms)}{value.known_elapsed_ms == null ? '' : ' ms'} · 已记录 {value.timed_items}/{value.queue_total} 项</Typography>
    <Typography variant="caption" color="text.secondary">已执行项耗时合计：{text(value.elapsed_ms)}{value.elapsed_ms == null ? '' : ' ms'}；未执行项不推定耗时。</Typography>
    <Typography variant="body2" sx={{ mt: .5 }}>已知费用：{value.costs?.length ? value.costs.map(row => `${row.amount} ${row.currency}`).join('；') : '未知'} · 已记录 {value.costed_items}/{value.queue_total} 项</Typography>
    <Accordion disableGutters elevation={0} sx={{ mt: .75, borderTop: '1px solid #E2E8F0', '&:before': { display: 'none' } }}><AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="caption">查看指标口径与未知原因</Typography></AccordionSummary><AccordionDetails sx={{ px: 0, py: .5 }}>
      <Typography variant="body2">TP {text(finding.true_positive)} / FP {text(finding.false_positive)} / FN {text(finding.false_negative)}</Typography>
      <Typography variant="body2">精确率 {percent(finding.precision)} · 召回率 {percent(finding.recall)} · 引用匹配 {percent(finding.citation_match_rate)}</Typography>
      {Object.entries(finding.unknown_reasons).map(([reason, count]) => <Typography key={reason} variant="caption" component="div">{reasons[reason] || reason}：{count} 项</Typography>)}
      {Object.entries(value.fields).map(([field, score]) => <Typography key={field} variant="caption" component="div">{field}：已评分 {score.scored}；严格吻合 {score.strict_accuracy == null ? '未知' : `${score.strict_accuracy}%`}</Typography>)}
      <Typography variant="caption" color="text.secondary">数值、单位与字段口径仅针对成功输出；失败、未执行和未标注仍在上述完整分母中。费用分币种，不换汇或合计。</Typography>
    </AccordionDetails></Accordion>
  </Paper>
}

function Attempt({ methodId, sample, row, detail, onReference }: { methodId: string; sample: MethodSample; row?: MethodQueueRecord; detail?: MethodCase; onReference: (raw: unknown, detail?: MethodCase) => void }) {
  const citations = (refs: unknown[]) => <Stack direction="row" useFlexGap flexWrap="wrap" gap={.5}>{refs.map((ref, index) => {
    const object = asObject(ref)
    return <Button key={index} size="small" sx={{ px: .5, fontSize: 12, ...compact }} onClick={() => onReference(ref, detail)}>引用：{text(object?.source_kind)} · {text(object?.field_path)}</Button>
  })}</Stack>
  return <Paper variant="outlined" sx={{ p: 1.5, ...compact }} data-testid="method-sample-attempt" data-method-id={methodId}>
    <Typography component="h3" variant="subtitle2">{methods[methodId] || methodId}</Typography>
    {!row ? <Typography variant="body2" color="text.secondary">{sample.split === 'test' ? '当前完整队列未返回此项，不能视为已执行。' : '训练 / 开发样本，不属于 test 评价队列；本轮未评分。'}</Typography> : <>
      <Stack direction="row" useFlexGap flexWrap="wrap" gap={.75} sx={{ my: .75 }}><Chip size="small" label={label(row.status)} />{detail && <Chip size="small" variant="outlined" label={`疑点${label(detail.findings.status)}`} />}</Stack>
      {row.error_code && <Alert severity="warning" sx={{ my: .75, ...compact }}>执行错误：{row.error_code}</Alert>}
      {detail?.findings.reason && <Typography variant="body2" color="text.secondary">未评价原因：{reasons[detail.findings.reason] || detail.findings.reason}</Typography>}
      <Typography variant="caption" color="text.secondary">当前上下文：{detail?.context_source_validation === 'passed' ? '冻结结构已核对，真实性仍未认证' : '旧来源结构，尚未完整核验'}</Typography>
      <Box sx={{ overflowX: 'auto', mt: 1, width: '100%' }}><Table size="small" aria-label={`${methodId} 字段差异`}><TableHead><TableRow><TableCell>字段 / 固定标签</TableCell><TableCell>实际输出 / 判定</TableCell></TableRow></TableHead><TableBody>
        {Object.entries(sample.labels).map(([field, expected]) => {
          const score = detail?.fields.find(item => item.field === field)
          return <TableRow key={field}><TableCell sx={compact}><Typography variant="caption">{field}</Typography><Typography variant="body2" sx={compact}>{text(expected)}</Typography></TableCell><TableCell sx={compact}>
            <Typography variant="body2" sx={compact}>{row.prediction ? text(row.prediction[field]) : '无成功输出'}</Typography><Typography variant="caption" color="text.secondary">{score ? `${label(score.status)} · ${score.detail}` : '本项未评分'}</Typography>
            {Array.isArray(row.field_citations?.[field]) && citations(row.field_citations![field])}
          </TableCell></TableRow>
        })}
      </TableBody></Table></Box>
      <Typography variant="subtitle2" sx={{ mt: 1 }}>本条输出的疑点</Typography>
      {Array.isArray(row.findings) && row.findings.length ? row.findings.map((finding, index) => {
        const object = asObject(finding), code = typeof object?.finding_code === 'string' ? object.finding_code : ''
        const outcome = detail?.findings.details?.find(item => item.index === index)?.outcome
        return <Box key={index} sx={{ borderTop: '1px solid #E2E8F0', pt: .75, mt: .75 }} data-testid="method-finding" data-finding-index={index}>
          <Typography variant="body2" fontWeight={600}>{code ? findingNames[code] || code : '旧疑点声明 · 代码未知'}</Typography>
          <Typography variant="caption" color="text.secondary">{outcome ? label(outcome) : '本条未评价，不能推定正确'}</Typography>
          {Array.isArray(object?.citations) ? citations(object.citations) : <Typography variant="caption" component="div">引用声明缺失或格式不可用</Typography>}
          {object?.detail != null && <Typography variant="body2" sx={compact}>{text(object.detail)}</Typography>}
          {!object && <Box component="pre" sx={pre}>{text(finding)}</Box>}
        </Box>
      }) : <Typography variant="body2" color="text.secondary">{row.status === 'completed' ? '未声明疑点；是否与标签吻合仍以上方服务端评价为准。' : '失败或未执行，无成功疑点输出。'}</Typography>}
      <Accordion disableGutters elevation={0} sx={{ mt: 1, '&:before': { display: 'none' } }}><AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="caption">核对本方法冻结标签与执行声明</Typography></AccordionSummary><AccordionDetails sx={{ px: 0 }}>
        <Typography variant="caption">疑点标签（缺失为未知，空列表表示明确无疑点）</Typography><Box component="pre" sx={pre}>{text(sample.finding_labels?.methods?.[methodId] ?? null)}</Box>
        <Typography variant="caption">执行声明 · 未认证真实模型运行</Typography><Box component="pre" sx={pre}>{text(row.execution)}</Box>
      </AccordionDetails></Accordion>
    </>}
  </Paper>
}

const MethodComparisonWorkspace: React.FC<{ projectId: string; token: string }> = ({ projectId, token }) => {
  const [files, setFiles] = useState<Partial<Record<FileKey, File>>>({})
  const [inspection, setInspection] = useState<MethodInspection | null>(null)
  const [sampleId, setSampleId] = useState(''), [selection, setSelection] = useState<Selection | null>(null)
  const [busy, setBusy] = useState(false), [error, setError] = useState('')
  const mounted = useRef(false), sequence = useRef(0), locked = useRef(false), abort = useRef<AbortController | null>(null)
  const isCurrent = () => mounted.current && getLiveToken() === token && localStorage.getItem('token') === token && localStorage.getItem('currentProjectId') === projectId
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; sequence.current += 1; abort.current?.abort() } }, [])
  const choose = (key: FileKey, file?: File) => {
    if (locked.current || !isCurrent()) return
    setFiles(current => ({ ...current, [key]: file })); setInspection(null); setSelection(null); setSampleId('')
  }
  const inspect = async () => {
    if (locked.current || !isCurrent() || !files.set || !files.manifest || !files.results) return
    locked.current = true; const request = ++sequence.current
    abort.current = new AbortController(); setBusy(true); setError(''); setInspection(null); setSelection(null); setSampleId('')
    try {
      const response = await methodComparisonsApi.inspect(projectId, { set: files.set, manifest: files.manifest, results: files.results }, abort.current.signal)
      if (!isCurrent() || request !== sequence.current) return
      const data = response.data
      if (data.schema_version !== 'method_comparison_inspect_v1' || data.project_id !== projectId || data.read_only !== true || data.persisted !== false || data.can_claim_real_accuracy !== false || data.comparison.can_claim_real_accuracy !== false || data.declarations.source_and_label_evidence_verified !== false || data.declarations.external_execution_verified !== false) throw new Error('返回资料与当前项目或只读核对口径不一致，已拒绝显示。')
      if (data.comparison.methods.length !== 3 || data.comparison.queue.some(row => !data.samples.some(sample => sample.sample_id === row.sample_id && sample.split === 'test'))) throw new Error('完整三方法队列或 test 分组不一致，已拒绝显示。')
      setInspection(data); setSampleId(data.samples.find(sample => sample.split === 'test')?.sample_id || data.samples[0]?.sample_id || '')
    } catch (failure) {
      if (isCurrent() && request === sequence.current) {
        const detail = asObject((failure as { data?: unknown })?.data)?.detail
        setError(typeof detail === 'string' && detail.trim() ? detail : (failure as Error)?.message || '方法结果核对失败，请保留错误并核对三份文件。')
      }
    } finally { if (isCurrent() && request === sequence.current) { locked.current = false; setBusy(false) } }
  }
  const sample = inspection?.samples.find(item => item.sample_id === sampleId)
  const openReference = (methodId: string, raw: unknown, detail?: MethodCase) => {
    if (!isCurrent() || !sample) return
    const ref = asObject(raw), sources = detail?.context_sources.filter(item => item.source_kind === ref?.source_kind && item.source_id === ref?.source_id) || []
    setSelection({ sampleId: sample.sample_id, methodId, raw, sources, contextValidation: detail?.context_source_validation || 'legacy_unverified' })
  }
  return <Stack spacing={1.5} sx={compact} data-testid="method-comparison-panel">
    <Alert severity="info">只核对你选择的冻结文件，不运行模型、不保存研究或批准结果。来源真实性、独立标签和真实模型执行尚未验证，不能据此宣布官方 75% 达标。</Alert>
    <Paper variant="outlined" sx={{ p: 1.5, ...compact }}>
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: 'repeat(3, minmax(0, 1fr))' }, gap: 1.5 }}>
        {([{ key: 'set', name: '冻结样本（JSON / JSONL）', accept: '.json,.jsonl' }, { key: 'manifest', name: '冻结清单（JSON）', accept: '.json' }, { key: 'results', name: '执行结果（JSON）', accept: '.json' }] as const).map(item => <Box key={item.key} sx={compact}>
          <Typography component="label" htmlFor={`method-file-${item.key}`} variant="body2" fontWeight={600}>{item.name}</Typography>
          <Button component="label" variant="outlined" size="small" disabled={busy} sx={{ display: 'flex', my: .5 }}>选择文件<input id={`method-file-${item.key}`} aria-label={item.name} type="file" hidden accept={item.accept} disabled={busy} onChange={event => choose(item.key, event.target.files?.[0])} /></Button>
          <Typography variant="caption" component="div" sx={compact}>{files[item.key] ? `${files[item.key]!.name} · ${files[item.key]!.size} 字节` : '尚未选择'}</Typography>
        </Box>)}
      </Box>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} alignItems={{ sm: 'center' }} justifyContent="space-between" sx={{ mt: 1 }}><Typography variant="caption" color="text.secondary">每件上限 3 MiB，共最多 200 个样本。失败与未执行保留在完整队列中。</Typography><Button size="small" variant="contained" disabled={busy || !files.set || !files.manifest || !files.results} onClick={() => { void inspect() }}>{busy ? '正在核对…' : '核对方法结果'}</Button></Stack>
    </Paper>
    {error && <Alert severity="error" sx={compact} data-testid="method-comparison-error">{error}</Alert>}
    {busy && <Stack direction="row" spacing={1} alignItems="center"><CircularProgress size={18} /><Typography variant="body2">正在核对冻结摘要、完整队列和引用…</Typography></Stack>}
    {inspection && <Box data-testid="method-comparison-result" sx={{ display: 'flex', flexDirection: 'column', gap: 1.5, ...compact }}>
      <Typography variant="body2" sx={compact}>固定协议 {inspection.comparison.protocol} · {inspection.samples.length} 个冻结样本 · 来源声明：{Object.entries(inspection.comparison.test_sources).map(([kind, count]) => `${sourceNames[kind] || kind} ${count}`).join('；')}（仅 test）</Typography>
      <Box component="details" sx={compact}><Typography component="summary" variant="caption" sx={{ cursor: 'pointer' }}>查看冻结标识与核对边界</Typography><Typography variant="caption" component="div" sx={compact}>清单摘要：{inspection.comparison.manifest_sha256}</Typography>{inspection.comparison.limitations.map((item, index) => <Typography key={index} variant="caption" component="div">{item}</Typography>)}<Box component="pre" sx={pre}>{JSON.stringify(inspection.comparison.real_accuracy_eligibility, null, 2)}</Box></Box>
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', lg: 'repeat(3, minmax(0, 1fr))' }, gap: 1.5 }}>{inspection.comparison.methods.map(item => <Overview key={item.method_id} value={item} />)}</Box>
      <TextField id="method-sample-selector" select label="逐样本并列核对" value={sampleId} size="small" fullWidth onChange={event => { setSampleId(event.target.value); setSelection(null) }}>{inspection.samples.map(item => <MenuItem key={item.sample_id} value={item.sample_id} sx={compact}>{item.sample_id} · {item.split}</MenuItem>)}</TextField>
      {sample && <>
        <Stack direction="row" useFlexGap flexWrap="wrap" gap={.75}><Chip size="small" label={`分组 ${sample.split}`} /><Chip size="small" variant="outlined" label={sourceNames[String(sample.provenance.source_kind)] || `来源待核：${text(sample.provenance.source_kind)}`} /><Chip size="small" variant="outlined" label={`标签声明：${text(sample.provenance.label_kind)}`} /></Stack>
        {sample.split !== 'test' && <Alert severity="info">此样本用于训练或开发，未纳入本轮 test 评价；没有已评分结论。</Alert>}
        <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', lg: 'repeat(3, minmax(0, 1fr))' }, gap: 1.5 }}>{inspection.comparison.methods.map(method => <Attempt key={method.method_id} methodId={method.method_id} sample={sample} row={inspection.comparison.queue.find(item => item.sample_id === sampleId && item.method_id === method.method_id)} detail={inspection.comparison.cases.find(item => item.sample_id === sampleId && item.method_id === method.method_id)} onReference={(raw, detail) => openReference(method.method_id, raw, detail)} />)}</Box>
        <Accordion disableGutters elevation={0}><AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="body2">查看本样本来源、原图摘要与冻结标签</Typography></AccordionSummary><AccordionDetails><Box component="pre" sx={pre}>{JSON.stringify({ provenance: sample.provenance, images: sample.images, labels: sample.labels }, null, 2)}</Box></AccordionDetails></Accordion>
      </>}
    </Box>}
    <Dialog open={!!selection} onClose={() => setSelection(null)} fullWidth maxWidth="md" data-testid="method-reference-dialog"><DialogTitle>核对方法引用来源</DialogTitle><DialogContent>{selection && <Stack spacing={1} sx={compact}>
      <Typography variant="body2">样本 {selection.sampleId} · 方法 {methods[selection.methodId] || selection.methodId}</Typography>
      <Typography variant="caption" color="text.secondary">{selection.contextValidation === 'passed' ? '冻结来源结构已核对；引用定位不代表现场事实真实。' : '旧来源结构未完整核验，不能包装为已验证引用。'}</Typography>
      <Typography variant="subtitle2">本条输出的精确引用声明</Typography><Box component="pre" sx={pre}>{JSON.stringify(selection.raw, null, 2)}</Box>
      <ReferenceSources selection={selection} />
      <Typography variant="caption" color="text.secondary">引用字段、值、版本及摘要均保留原样。匹配判定沿用服务端结果，不能据此认证原图真实性或改变评分。</Typography>
    </Stack>}</DialogContent><DialogActions><Button onClick={() => setSelection(null)}>关闭</Button></DialogActions></Dialog>
  </Stack>
}
const MethodComparisonPanel: React.FC = () => {
  const { currentProject, projectKey } = useProject(), { user, token } = useAuth()
  if (!currentProject || !user || !token) return <Alert severity="info">请选择有权限的项目后核对方法结果。</Alert>
  return <MethodComparisonWorkspace key={`${currentProject.id}:${projectKey}:${user.id}:${token}`} projectId={currentProject.id} token={token} />
}
export default MethodComparisonPanel
