import { useEffect, useRef, useState } from 'react'
import { Accordion, AccordionDetails, AccordionSummary, Alert, Button, CircularProgress, Paper, Stack, Typography } from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { managementAI, type ManagementSelection, type ManagementRun } from '../../api/managementAI'
import { checkedManagementRun, readManagementAttempt, writeManagementAttempt, sameManagementSelection, type ManagementAttempt } from '../../utils/managementAIAttempt'
import { useAuth } from '../../hooks/useAuth'
import NarrativeClaimSources from '../report/NarrativeClaimSources'

const gapLabel = (value: string) => value === 'physical_weight_basis_missing' ? '物理进度基准尚未配置，产值仍可办理' : value === 'authoritative_common_plan_point_missing' ? '缺少同日期权威计划点' : value === 'project_scope_has_unweighted_tasks' ? '项目仍有任务未纳入确认权重' : value.startsWith('task_quantity_or_target_unknown') ? '部分任务累计量或目标待核' : value.startsWith('negative_net_quantity') ? '任务负净量需要核对' : value
export default function ManagementAIPanel({ selection, title, returnTo, onClear, onOpenSource, exactCutoff }: {
  selection: ManagementSelection; title: string; returnTo: string; onClear?: () => void; onOpenSource?: () => void; exactCutoff: boolean
}) {
  const { user, token, canReview } = useAuth()
  const scope = `${user?.id}:${token}:${JSON.stringify(selection)}`
  const scopeRef = useRef(scope); scopeRef.current = scope
  const epoch = useRef(0)
  const [run, setRun] = useState<ManagementRun | null>(null), [attempt, setAttempt] = useState<ManagementAttempt | null>(null)
  const [busy, setBusy] = useState(false), [error, setError] = useState(''), [notice, setNotice] = useState('')
  useEffect(() => {
    const id = ++epoch.current; setRun(null); setError(''); setNotice(''); setBusy(false)
    setAttempt(user ? readManagementAttempt(localStorage, user.id, selection) : null)
    // Reading existing explanations never triggers a model call.
    void managementAI.list(selection.project_id, selection.as_of).then(({ data }) => {
      if (scopeRef.current !== scope || epoch.current !== id) return
      const found = data.find(value => sameManagementSelection(value.selection, selection, exactCutoff))
      if (found) setRun(checkedManagementRun(found, found.selection))
    }).catch(e => { if (scopeRef.current === scope && epoch.current === id) setError(e.message || '已有解释读取失败') })
    return () => { epoch.current++ }
  }, [scope]) // Scope includes identity, project, matter and both dates.
  const generate = async (recover: boolean) => {
    if (!user || !canReview || busy) return
    const id = ++epoch.current; setBusy(true); setError(''); setNotice('')
    let saved: ManagementAttempt | null = null
    try {
      saved = recover ? readManagementAttempt(localStorage, user.id, selection) : null
      if (!saved && recover) throw new Error('原请求回执缺失，请明确新建解释')
      if (!saved) saved = { ownerId: user.id, body: { ...selection, request_id: crypto.randomUUID() } }
      writeManagementAttempt(localStorage, saved); setAttempt(saved)
      const deadline = Date.now() + 8000
      let value = checkedManagementRun((await (saved.runId ? managementAI.get(saved.runId) : managementAI.create(saved.body))).data, saved.body, saved)
      saved = { ...saved, runId: value.id }; writeManagementAttempt(localStorage, saved)
      while (value.state === 'queued' || value.state === 'running') {
        if (scopeRef.current !== scope || epoch.current !== id) return
        setRun(old => old?.state === 'succeeded' ? old : value); setAttempt(saved)
        if (Date.now() >= deadline) { setNotice('AI仍在处理，可继续办理并稍后回读原请求'); return }
        await new Promise(resolve => setTimeout(resolve, 400))
        value = checkedManagementRun((await managementAI.get(value.id)).data, saved.body, saved)
      }
      saved = { ...saved, terminal: true }; writeManagementAttempt(localStorage, saved)
      if (scopeRef.current !== scope || epoch.current !== id) return
      setAttempt(saved)
      if (value.state === 'failed') { setError(`AI解释未生成（${value.error_code || '服务暂不可用'}），可继续人工办理`); return }
      setRun(value); setNotice('解释已保存，建议供管理判断')
    } catch (e) {
      if (scopeRef.current === scope && epoch.current === id) {
        setError(e instanceof Error ? e.message : '解释读取失败，请稍后回读原请求')
        if (saved) setAttempt(saved)
      }
    } finally { if (scopeRef.current === scope && epoch.current === id) setBusy(false) }
  }
  const output = run?.state === 'succeeded' ? run.output : null
  return <Paper variant="outlined" sx={{ p: 2, minWidth: 0 }} data-testid="management-ai">
    <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap"><Typography component="h2" variant="h6" sx={{ flex: 1 }}>管理解释</Typography>
      {onClear && <Button size="small" onClick={onClear}>返回项目概况解释</Button>}
    </Stack>
    <Typography variant="body2" sx={{ mb: 1 }}>{title}</Typography>
    {onOpenSource && <Button size="small" onClick={onOpenSource}>核对并办理原事项</Button>}
    {canReview && <Stack direction="row" gap={1} flexWrap="wrap">
      <Button onClick={() => generate(false)} disabled={busy || (!!attempt && !attempt.terminal)}>按需生成解释</Button>
      {attempt && <Button disabled={busy} onClick={() => generate(true)}>回读原解释请求</Button>}
      {busy && <CircularProgress size={18} />}
    </Stack>}
    {error && <Alert severity="warning">{error}</Alert>}{notice && <Alert severity="info">{notice}</Alert>}
    {output && run ? <Stack gap={1} sx={{ mt: 1 }}>
      <Typography variant="caption" color="text.secondary">发生截至 {run.selection.as_of} · 事实截至 {output.grounding.fact_cutoff} · 生成 {run.finished_at || '待核'}{run.finished_at && Date.now() - Date.parse(run.finished_at) > 300000 ? ' · 已超过5分钟，办理前请核对当前记录' : ''}</Typography>
      {(['summary', 'risks', 'next_plan'] as const).map(section => <NarrativeClaimSources key={section} claims={output.claims} section={section} returnTo={returnTo} contextLabel="管理解释" />)}
      {!!output.unknowns.length && <Typography variant="body2" color="text.secondary">待核依据：{[...new Set(output.unknowns.map(gapLabel))].join('；')}</Typography>}
      <Accordion disableGutters elevation={0}><AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="caption">查看解释出处</Typography></AccordionSummary><AccordionDetails>
        <Typography variant="caption" component="div" sx={{ overflowWrap: 'anywhere' }}>模型 {run.source_trace.model || '待核'} · {run.source_trace.provider || '待核'}<br />原运行 {run.source_trace.run_id}<br />输入摘要 {run.source_trace.input_sha256}<br />提示版本 {run.source_trace.prompt_version} · 结构版本 {run.source_trace.schema_version}<br />{run.reused_run_id ? '本次复用原结果，零新增模型调用' : `本次模型尝试 ${run.attempts}`}；原运行usage {run.source_trace.usage ? JSON.stringify(run.source_trace.usage) : '供应商未提供，保持未知'}</Typography>
      </AccordionDetails></Accordion>
    </Stack> : !busy && <Typography variant="body2" color="text.secondary">当前选择尚无已保存解释，可按原流程人工办理。</Typography>}
  </Paper>
}
