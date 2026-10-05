import { useEffect, useRef, useState } from 'react'
import { Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Checkbox, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, MenuItem, Stack, TextField, Typography } from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../../hooks/useAuth'
import { imageClues, type ImageCheck, type ImageClueRun, type ImageClueAction } from '../../api/imageClues'
import { checkedImageRun, checkedImageDecision, imageDecisionKey, readImageAttempt, readImageDecision, writeImageAttempt, writeImageDecision, type ImageClueAttempt, type ImageDecisionAttempt } from '../../utils/imageClueAttempt'
import { useUIContext } from '../../store/UIContext'

const CHECKS: [ImageCheck, string][] = [['edge_protection', '临边防护'], ['excavation', '开挖区域'], ['access', '通行区域'], ['material_surface', '材料表面'], ['visible_crack', '可见裂纹'], ['work_area', '作业区域']]
const reason = (e: unknown) => e instanceof Error ? e.message : '服务暂不可用，请回读原请求'
export default function ImageCluePanel({ projectId, imageId, readOnly }: { projectId: string; imageId: string; readOnly: boolean }) {
  const { user, token, canCreateRecords } = useAuth(), navigate = useNavigate(), { requestNavigation } = useUIContext()
  const scope = `${user?.id}:${token}:${projectId}:${imageId}:${readOnly}`, live = useRef(scope); live.current = scope
  const epoch = useRef(0)
  const [run, setRun] = useState<ImageClueRun | null>(null), [attempt, setAttempt] = useState<ImageClueAttempt | null>(null), [pending, setPending] = useState<ImageDecisionAttempt | null>(null)
  const [checks, setChecks] = useState<ImageCheck[]>(['visible_crack']), [busy, setBusy] = useState(false), [error, setError] = useState(''), [notice, setNotice] = useState('')
  const [choice, setChoice] = useState<{ index: number; mode: 'confirm' | 'reject' } | null>(null), [title, setTitle] = useState(''), [risk, setRisk] = useState<NonNullable<ImageClueAction['risk_level']>>('medium'), [note, setNote] = useState('')
  const canAct = canCreateRecords && !readOnly
  useEffect(() => {
    const id = ++epoch.current; setRun(null); setBusy(false); setError(''); setNotice(''); setChoice(null)
    const old = user ? readImageAttempt(localStorage, user.id, projectId, imageId) : null
    setAttempt(old); setChecks(old && !old.terminal ? old.body.checks : ['visible_crack'])
    setPending(user ? readImageDecision(localStorage, user.id, projectId, imageId) : null)
    // Opening an image only reads saved runs; no model request.
    void imageClues.list(projectId, imageId).then(({ data }) => {
      if (live.current !== scope || epoch.current !== id) return
      const saved = data.find(value => value.state === 'succeeded') || data[0]
      if (saved) setRun(checkedImageRun(saved, projectId, imageId))
    }).catch(e => { if (live.current === scope && epoch.current === id) setError(reason(e)) })
    return () => { epoch.current++ }
  }, [scope])
  const generate = async (recover: boolean) => {
    if (!user || !canAct || busy) return
    const id = ++epoch.current; setBusy(true); setError(''); setNotice('')
    let saved: ImageClueAttempt | null = null
    try {
      saved = recover ? readImageAttempt(localStorage, user.id, projectId, imageId) : null
      if (recover && !saved) throw new Error('原检查请求缺失')
      if (!saved) saved = { ownerId: user.id, body: { project_id: projectId, image_id: imageId, request_id: crypto.randomUUID(), checks: [...checks].sort() } }
      writeImageAttempt(localStorage, saved); setAttempt(saved)
      const deadline = Date.now() + 8000
      let value = checkedImageRun((await (saved.runId ? imageClues.get(saved.runId) : imageClues.create(saved.body))).data, projectId, imageId, saved)
      saved = { ...saved, runId: value.id }; writeImageAttempt(localStorage, saved)
      while (value.state === 'queued' || value.state === 'running') {
        if (live.current !== scope || epoch.current !== id) return
        setRun(old => old?.state === 'succeeded' ? old : value); setAttempt(saved)
        if (Date.now() >= deadline) { setNotice('检查仍在处理，可继续人工办理，稍后回读原请求'); return }
        await new Promise(resolve => setTimeout(resolve, 400))
        value = checkedImageRun((await imageClues.get(value.id)).data, projectId, imageId, saved)
      }
      saved = { ...saved, terminal: true }; writeImageAttempt(localStorage, saved)
      if (live.current !== scope || epoch.current !== id) return
      setAttempt(saved)
      if (value.state === 'failed') { setError(`图像检查未完成（${value.error_code || '暂不可用'}），可继续原人工流程`); return }
      setRun(value); setNotice(value.output?.result_label || '检查结果已保存')
    } catch (e) { if (live.current === scope && epoch.current === id) setError(reason(e)) }
    finally { if (live.current === scope && epoch.current === id) setBusy(false) }
  }
  const decide = async (recover: boolean) => {
    if (!user || !canAct || busy) return
    const id = ++epoch.current; setBusy(true); setError(''); setNotice('')
    try {
      let saved = recover ? readImageDecision(localStorage, user.id, projectId, imageId) : null
      if (recover && !saved) throw new Error('原办理请求缺失')
      if (!saved) {
        if (!choice || !run?.output || pending) return
        saved = { ownerId: user.id, projectId, imageId, runId: run.reused_run_id || run.id, index: choice.index,
          body: choice.mode === 'confirm' ? { decision: 'confirm', request_id: crypto.randomUUID(), title: title.trim(), risk_level: risk } : { decision: 'reject', request_id: crypto.randomUUID(), reason: note.trim() } }
      }
      writeImageDecision(localStorage, saved); setPending(saved)
      const result = checkedImageDecision((await imageClues.decide(saved.runId, saved.index, saved.body)).data, saved)
      if (live.current !== scope || epoch.current !== id) return
      localStorage.removeItem(imageDecisionKey(user.id, projectId, imageId)); setPending(null); setChoice(null)
      const rootId = saved.runId
      setRun(old => old && (old.reused_run_id || old.id) === rootId ? { ...old, decisions: [...old.decisions.filter(d => d.clue_index !== result.clue_index), result] } : old)
      setNotice(result.decision === 'confirm' ? '问题已登记，可进入原办理流程' : '不登记原因已保存，原观察保留')
    } catch (e) { if (live.current === scope && epoch.current === id) setError(reason(e)) }
    finally { if (live.current === scope && epoch.current === id) setBusy(false) }
  }
  const reconcile = async () => {
    if (!user || !pending || busy) return
    const id = ++epoch.current; setBusy(true); setError('')
    try {
      const value = checkedImageRun((await imageClues.get(pending.runId)).data, projectId, imageId)
      if (live.current !== scope || epoch.current !== id) return
      setRun(value)
      const done = value.decisions.find(d => d.clue_index === pending.index)
      if (!done) { setNotice('原线索尚无办理回执，请重试原请求'); return }
      // A unique completed decision cannot be applied again; readonly reconciliation unblocks old stale requests.
      localStorage.removeItem(imageDecisionKey(user.id, projectId, imageId)); setPending(null); setChoice(null)
      setNotice('已核对现有办理结果，原观察保留')
    } catch (e) { if (live.current === scope && epoch.current === id) setError(reason(e)) }
    finally { if (live.current === scope && epoch.current === id) setBusy(false) }
  }
  const output = run?.state === 'succeeded' ? run.output : null
  return <Box sx={{ mt: 2, minWidth: 0 }} data-testid="image-clue-panel">
    <Typography variant="subtitle1" fontWeight={700}>按需检查所选照片</Typography>
    <Typography variant="caption" color="text.secondary">只检查当前照片，形成待核线索；人工填报和办理照常可用。</Typography>
    {canAct && <><Stack direction="row" flexWrap="wrap">{CHECKS.map(([key, label]) => <FormControlLabel key={key} label={<Typography variant="body2">{label}</Typography>} control={<Checkbox size="small" checked={checks.includes(key)} disabled={busy || (!!attempt && !attempt.terminal)} onChange={(_, checked) => setChecks(old => checked ? [...old, key] : old.filter(v => v !== key))} />} />)}</Stack>
      <Stack direction="row" flexWrap="wrap" gap={1}><Button disabled={busy || !checks.length || (!!attempt && !attempt.terminal)} onClick={() => generate(false)}>检查这张照片</Button>{attempt && <Button disabled={busy} onClick={() => generate(true)}>回读原检查请求</Button>}{busy && <CircularProgress size={18} />}</Stack></>}
    {error && <Alert severity="warning">{error}</Alert>}{notice && <Alert severity="info">{notice}</Alert>}
    {pending && canAct && <Alert severity="info" action={<Stack><Button disabled={busy} onClick={() => decide(true)}>回读原办理请求</Button><Button disabled={busy} onClick={reconcile}>核对现有办理</Button></Stack>}>原办理请求仍待核对，保留原键和输入；请回读后再办理其他线索。</Alert>}
    {output && run && <Stack gap={1} sx={{ mt: 1 }}>
      <Typography variant="caption" color="text.secondary">本结果检查项：{run.checks.map(key => CHECKS.find(row => row[0] === key)?.[1] || key).join('、')}</Typography>
      <Typography variant="body2">{output.clues.length ? '图中观察尚未人工确认' : '未发现可判线索，不代表现场安全'}</Typography>
      {output.clues.map((clue, index) => {
        const done = run.decisions.find(d => d.clue_index === index)
        return <Box key={index} sx={{ p: 1.25, border: '1px solid #E2E8F0', overflowWrap: 'anywhere' }}>
          <Typography variant="body2" fontWeight={600}>{clue.description}</Typography><Typography variant="caption" component="div">画面观察：{clue.evidence_text}<br />局限：{clue.limitations}<br />建议核对：{clue.suggested_check}</Typography>
          {done ? <><Typography variant="caption" component="div">{done.decision === 'confirm' ? '已由岗位登记' : `不登记：${done.reason}`} · 办理人 {done.actor_id} · {done.at}</Typography>{done.issue_id && <Button size="small" onClick={() => requestNavigation(() => navigate(`/issues?focus=${encodeURIComponent(done.issue_id!)}`))}>进入问题办理</Button>}</>
            : canAct && <Stack direction="row" flexWrap="wrap"><Button size="small" disabled={!!pending || busy} onClick={() => { setChoice({ index, mode: 'confirm' }); setTitle(clue.description.slice(0, 200)); setRisk('medium') }}>核对后登记问题</Button><Button size="small" disabled={!!pending || busy} onClick={() => { setChoice({ index, mode: 'reject' }); setNote('') }}>不登记并留底</Button></Stack>}
        </Box>
      })}
      <Accordion disableGutters elevation={0}><AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="caption">查看图像检查出处</Typography></AccordionSummary><AccordionDetails><Typography variant="caption" component="div" sx={{ overflowWrap: 'anywhere' }}>所选原件 {imageId}<br />原件SHA {run.image.sha256}<br />观察 {output.observation_id}<br />原运行 {run.source_trace.run_id}<br />模型 {run.source_trace.model || '未提供'} · {run.source_trace.prompt_version} / {run.source_trace.schema_version}<br />{run.reused_run_id ? '本次复用原结果，零新增模型调用' : `本次尝试 ${run.attempts}`}；原usage {run.source_trace.usage ? JSON.stringify(run.source_trace.usage) : '未知，不补零'}<br />拍摄时间/位置元数据未经现场核实<br />{run.reservation_basis}</Typography></AccordionDetails></Accordion>
    </Stack>}
    <Dialog open={!!choice && !pending} onClose={() => { if (!busy) setChoice(null) }} fullWidth maxWidth="sm"><DialogTitle>{choice?.mode === 'confirm' ? '核对后登记问题' : '不登记并留底'}</DialogTitle><DialogContent><Stack gap={2} sx={{ mt: 1 }}>{choice?.mode === 'confirm' ? <><TextField label="问题标题" value={title} inputProps={{ maxLength: 200 }} onChange={e => setTitle(e.target.value)} /><TextField select label="风险等级" value={risk} onChange={e => setRisk(e.target.value as typeof risk)}>{[['low', '低'], ['medium', '中'], ['high', '高'], ['critical', '重大']].map(([v, label]) => <MenuItem key={v} value={v}>{label}</MenuItem>)}</TextField></> : <TextField multiline minRows={2} label="简短不登记原因" value={note} inputProps={{ maxLength: 1000 }} onChange={e => setNote(e.target.value)} />}</Stack></DialogContent><DialogActions><Button disabled={busy} onClick={() => setChoice(null)}>返回</Button><Button disabled={busy || (choice?.mode === 'confirm' ? !title.trim() : !note.trim())} onClick={() => decide(false)}>{choice?.mode === 'confirm' ? '登记并保留来源' : '保存不登记说明'}</Button></DialogActions></Dialog>
  </Box>
}
