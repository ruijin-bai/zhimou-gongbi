import { useEffect, useRef, useState } from 'react'
import { Alert, Box, Button, Checkbox, FormControlLabel, Stack, TextField, Typography } from '@mui/material'
import { useNavigate } from 'react-router-dom'
import client from '../../api/client'
import { useAuthContext } from '../../store/AuthContext'
import { useUIContext } from '../../store/UIContext'

type Payload = { recognition_enabled: boolean; daily_draft_enabled: boolean; report_ai_enabled: boolean; scheduler_enabled: boolean; arrival_enabled: boolean; scheduled_reports_enabled: boolean; batch_limit: number; max_attempts: number }
type Reference = { id: string | null; version: number | null; payload: Payload }
type Policy = { id: string; author_id: string; version: number; status: string; payload: Payload; events: { action: string; note: string; at: string }[] }
type Job = { id: string; image_id: string; status: string; attempt: number; model_name: string | null; latency_ms: number | null; cost_cents: number | null; failure_reason: string | null; automation_reference: Reference | null }
type Data = { automation_unresolved_total?: number; automation_job_total?: number; active: Reference; changes: Policy[]; service: { available: boolean }; jobs: Job[]; connection_tested: boolean; scheduler?: { enabled: boolean; last_run: { error: string | null } | null }; automation_jobs?: { id: string; kind: string; status: string; attempts: number; failure_code: string | null }[] }
const defaults: Payload = { recognition_enabled: true, daily_draft_enabled: true, report_ai_enabled: true, scheduler_enabled: false, arrival_enabled: false, scheduled_reports_enabled: false, batch_limit: 20, max_attempts: 5 }
const capabilities = [['recognition_enabled', '影像AI观察'], ['daily_draft_enabled', '日报草稿整理'], ['report_ai_enabled', '周／月报AI建议'], ['scheduler_enabled', '后台自动调度（另需部署启用）'], ['arrival_enabled', '资料到达整理日报草稿'], ['scheduled_reports_enabled', '截止时间生成已结束周／月草稿']] as const
const labels: Record<string, string> = { draft: '草稿', submitted: '待独立审批', rejected: '已驳回', applied: '已生效', failed: '失败', succeeded: '完成 · 待人工使用', running: '执行中', queued: '等待执行', create: '创建', edit: '修订', submit: '提交', approve: '批准', reject: '驳回' }
const failureLabels: Record<string, string> = { heartbeat_failed_requires_review: '任务心跳失败，已暂停自动重试，请核查已有结果', source_changed_requires_review: '来源版本无法确认一致，请核查内容、日期与分项；原排队来源保留', approved_batch_limit_exceeded: '超过当前已审批批量上限，来源已保留；请人工分批整理或申请调整规则', no_approved_sources: '本周期没有已审批日报，请人工核对', existing_draft_requires_review: '已有人工稿，请人工合并来源', interrupted_requires_review: '运行中断，请核查已有结果', execution_failed_review_evidence: '执行失败，达到3次后停止重试', policy_paused: '策略已暂停', arrival_paused: '资料到达触发已暂停', source_requires_manual_context: '需补齐分项与拍摄时间', project_access_revoked: '执行人项目权限已撤回', actor_unavailable: '执行账号不可用', recognition_paused: 'AI识别已暂停', daily_permission_or_policy: '日报权限或策略不满足', report_permission_or_policy: '报告权限或策略不满足', mixed_source_context: '来源日期或分项不一致' }
const summary = (p: Payload) => `${capabilities.map(([key, name]) => `${name}${p[key] ? '启用' : '暂停'}`).join('；')}；批量上限${p.batch_limit}；单影像总尝试上限${p.max_attempts}`

export default function ApprovedAutomation({ projectId, onDirty }: { projectId: string; onDirty: (dirty: boolean) => void }) {
  const { user } = useAuthContext()
  const navigate = useNavigate()
  const { requestNavigation } = useUIContext()
  const go = (path: string) => requestNavigation(() => navigate(path))
  const [data, setData] = useState<Data | null>(null)
  const [payload, setPayload] = useState(defaults)
  const [baseline, setBaseline] = useState(JSON.stringify(defaults))
  const [editing, setEditing] = useState<Policy | null>(null)
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [revision, setRevision] = useState(0)
  const [jobPage, setJobPage] = useState(1), [unresolvedOnly, setUnresolvedOnly] = useState(false)
  const lock = useRef(false), mounted = useRef(true)
  const canManage = !!user && ['admin', 'manager', 'project_manager'].includes(user.role)
  const dirty = baseline !== JSON.stringify(payload) || !!note.trim()
  useEffect(() => { onDirty(dirty) }, [dirty, onDirty])
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; onDirty(false) } }, [onDirty])
  useEffect(() => {
    let live = true
    setData(null); setError('')
    client.get(`/ai-automation/${projectId}`, { params: { job_page: jobPage, job_unresolved: unresolvedOnly } }).then(r => { if (live) setData(r.data as Data) })
      .catch(() => { if (live) setError('正式AI策略服务未就绪或无权限，保存、审批和重试已禁用。需后台代码及当前迁移就绪。') })
    return () => { live = false }
  }, [projectId, revision, jobPage, unresolvedOnly])
  const act = async (action: string, row?: Policy) => {
    if (!data || !canManage || lock.current) return
    lock.current = true; setBusy(true); setError(''); setNotice('')
    try {
      if (!row) await client.post(`/ai-automation/${projectId}`, { payload, note })
      else await client.post(`/ai-automation/changes/${row.id}/transition`, { expected_version: row.version, action, note, ...(action === 'edit' ? { payload } : {}) })
      if (mounted.current) { if (action === 'create' || action === 'edit') { setEditing(null); setBaseline(JSON.stringify(payload)) } setNote(''); setRevision(v => v + 1); setNotice(action === 'approve' ? '策略已批准生效；不重跑历史资料。' : '操作已保存服务端；草稿和提交均不生效。') }
    } catch (e) {
      if (mounted.current) setError((e as { response?: { data?: { message?: string } } }).response?.data?.message || '操作失败，请刷新核对版本。')
    } finally { lock.current = false; if (mounted.current) setBusy(false) }
  }
  const retry = async (job: Job) => {
    if (!data || lock.current || !window.confirm('将使用当前生效策略和模型新增一次真实识别尝试，可能产生供应商费用。继续？')) return
    lock.current = true; setBusy(true); setError('')
    try { await client.post(`/recognition/jobs/${job.id}/retry`); if (mounted.current) setNotice('新尝试已完成；原失败记录保留，结果仍需人工核对。') }
    catch (e) { if (mounted.current) setError((e as { response?: { data?: { message?: string } } }).response?.data?.message || '重试失败，请查看更新后的任务记录。') }
    finally { lock.current = false; if (mounted.current) { setBusy(false); setRevision(v => v + 1) } }
  }
  const disabled = !data || !canManage || busy
  return <Stack spacing={2} sx={{ p: 3 }}>
    <Typography variant="h6">正式AI与自动化</Typography>
    <Alert severity="info">项目策略保存服务端草稿，独立审批后约束后续请求。后台调度与项目策略双重启用后，按采集规则时区和截止时间整理草稿。已有人工稿保留，自动任务不审批实绩。模型密钥仍由平台管理员在模型配置中管理。</Alert>
    {error && <Alert severity="error">{error}</Alert>}{notice && <Alert severity="success">{notice}</Alert>}
    <Button disabled={busy} onClick={() => setRevision(v => v + 1)}>刷新策略与运行记录</Button>
    <Typography>当前策略：{data ? data.active.id ? `已批准 · 修订 ${data.active.version}` : '沿用既有手动流程（未批准项目限制）' : '待读取'}</Typography>
    {data && <Typography variant="body2">{data.active.id ? summary(data.active.payload) : '项目级次数与批量限制尚未生效；继续沿用系统既有接口限制。下方数值仅作为新草稿默认值。'}</Typography>}
    <Alert severity={data?.service.available ? 'info' : 'warning'}>{data?.service.available ? '模型配置字段已提供，尚未执行连接测试；不代表调用成功。' : '模型配置未就绪或尚未读取。不得用模拟结果代替真实结果。'}</Alert>
    {user?.role === 'admin' && <Button onClick={() => go('/settings/ai-model')}>进入平台模型配置 →</Button>}
    <Typography variant="subtitle1">{editing ? `修订草稿 · ${editing.version}` : '新策略草稿'}</Typography>
    {capabilities.map(([key, name]) => <FormControlLabel key={key} label={name} control={<Checkbox checked={payload[key]} disabled={disabled} onChange={e => setPayload(p => ({ ...p, [key]: e.target.checked }))} />} />)}
    <Stack direction="row" spacing={1}>
      <TextField label="批量影像上限（1—20）" type="number" value={payload.batch_limit} disabled={disabled} onChange={e => setPayload(p => ({ ...p, batch_limit: Number(e.target.value) }))} inputProps={{ min: 1, max: 20 }} />
      <TextField label="单影像总尝试上限（1—10）" type="number" value={payload.max_attempts} disabled={disabled} onChange={e => setPayload(p => ({ ...p, max_attempts: Number(e.target.value) }))} inputProps={{ min: 1, max: 10 }} />
    </Stack>
    <Typography variant="caption">尝试上限包含历史成功及失败调用；暂停不撤回已运行结果。人工确认、人工稿保护保持强制，AI不能审批实绩。</Typography>
    <TextField label="变更原因／审批意见（驳回必填）" value={note} disabled={disabled} onChange={e => setNote(e.target.value)} inputProps={{ maxLength: 500 }} />
    <Button variant="contained" disabled={disabled || !note.trim() || payload.batch_limit < 1 || payload.batch_limit > 20 || payload.max_attempts < 1 || payload.max_attempts > 10} onClick={() => void act(editing ? 'edit' : 'create', editing || undefined)}>保存AI策略服务端草稿</Button>
    {data?.changes.map(row => <Box key={row.id} sx={{ p: 2, border: '1px solid #D8E7F4', borderRadius: 1 }}>
      <Typography variant="subtitle2">{labels[row.status]} · 修订 {row.version} · {row.author_id === user?.id ? '我编制' : '其他编制人'}</Typography>
      <Typography variant="body2">{summary(row.payload)}</Typography>
      {row.status === 'submitted' && <Typography variant="body2" sx={{ color: '#956000' }}>差异：{Object.keys(defaults).filter(k => row.payload[k as keyof Payload] !== data.active.payload[k as keyof Payload]).map(k => capabilities.find(([key]) => key === k)?.[1] || (k === 'batch_limit' ? '批量上限' : '尝试上限')).join('、') || '无字段变化'}；审批时再次检查基线与版本。</Typography>}
      <Typography variant="caption">{row.events.map(e => `${labels[e.action]} ${e.at} ${e.note}`).join('；')}</Typography>
      <Stack direction="row" spacing={1}>
        {row.author_id === user?.id && ['draft', 'rejected'].includes(row.status) && <Button disabled={disabled} onClick={() => { setEditing(row); setPayload({ ...defaults, ...row.payload }); setBaseline(JSON.stringify({ ...defaults, ...row.payload })); setNote('') }}>修订策略</Button>}
        {row.author_id === user?.id && row.status === 'draft' && <Button disabled={disabled} onClick={() => void act('submit', row)}>提交AI策略审批</Button>}
        {row.author_id !== user?.id && row.status === 'submitted' && <><Button disabled={disabled} onClick={() => void act('approve', row)}>批准AI策略并生效</Button><Button disabled={disabled || !note.trim()} onClick={() => void act('reject', row)}>驳回AI策略</Button></>}
      </Stack>
    </Box>)}
    <Typography variant="h6">自动调度记录 · 每页100条</Typography>
    <Typography variant="body2">部署调度：{data?.scheduler ? data.scheduler.enabled ? '已启用' : '未启用，自动任务不执行' : '待读取'}；失败最多尝试3次，执行中断转人工检查。</Typography>
    {data?.scheduler?.last_run?.error && <Alert severity="error">调度运行失败，请管理员检查服务运行记录。</Alert>}
    {(data?.automation_unresolved_total || data?.automation_jobs?.filter(j => ['failed', 'blocked'].includes(j.status)).length || 0) > 0 && <Alert severity="warning">有自动任务失败或需人工处理（全项目{data?.automation_unresolved_total ?? '待读取'}条），请核对资料与策略；正式报告和人工稿不会被自动覆盖。</Alert>}
    {data?.automation_jobs?.map(j => <Box key={j.id} sx={{ p: 1, borderBottom: '1px solid #D8E7F4' }}><Typography variant="body2">{{ arrival: '资料到达', daily: '截止日报整理', weekly: '周报草稿', monthly: '月报草稿' }[j.kind] || j.kind} · {labels[j.status] || (j.status === 'blocked' ? '需人工处理' : j.status)} · 已尝试{j.attempts}次{j.failure_code ? ` · ${failureLabels[j.failure_code] || '请核对任务上下文'}` : ''}</Typography></Box>)}
    <Stack direction="row" spacing={1}><Button onClick={() => { setUnresolvedOnly(v => !v); setJobPage(1) }}>{unresolvedOnly ? '查看全部任务' : '只看未处理任务'}</Button><Button disabled={busy || jobPage === 1} onClick={() => setJobPage(v => v - 1)}>上一页</Button><Typography>第{jobPage}页 · 共{data?.automation_job_total ?? '—'}条</Typography><Button disabled={busy || jobPage * 100 >= (data?.automation_job_total ?? 0)} onClick={() => setJobPage(v => v + 1)}>下一页</Button></Stack>
    <Typography variant="h6">实际影像识别记录 · 最近20条</Typography>
    {data && !data.jobs.length && <Typography>暂无识别尝试；未注入模拟记录。</Typography>}
    {data?.jobs.map(job => <Box key={job.id} sx={{ p: 2, border: '1px solid #D8E7F4', borderRadius: 1 }}>
      <Typography variant="subtitle2">{labels[job.status] || job.status} · 第{job.attempt}次 · {job.model_name || '模型未知'}</Typography>
      <Typography variant="body2">影像 {job.image_id} · 策略 {job.automation_reference?.id ? `${job.automation_reference.id.slice(0, 8)} · 修订 ${job.automation_reference.version}` : '历史未留存／既有流程'} · 耗时 {job.latency_ms === null ? '未知' : `${job.latency_ms}ms`} · 费用 {job.cost_cents === null ? '未报告' : `${job.cost_cents}供应商计费分单位（币种未提供）`}</Typography>
      {job.failure_reason && <Typography variant="body2">{job.failure_reason}</Typography>}
      {job.status === 'failed' && <Button disabled={disabled || !data.service.available || !data.active.payload.recognition_enabled} onClick={() => void retry(job)}>新增真实重试</Button>}
    </Box>)}
    <Stack direction="row" spacing={1}><Button onClick={() => go('/images?mode=real')}>现场识别与人工核对 →</Button><Button onClick={() => go('/daily-logs?mode=real')}>正式报告与AI建议 →</Button></Stack>
  </Stack>
}
