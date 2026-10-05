/** 安全质量：照片→疑似隐患（AI）→人工确认→整改→复查 闭环。照片中的机械只作观察，不计数。 */
import React, { useCallback, useEffect, useState } from 'react'
import {
  Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Grid, MenuItem, Paper, Stack,
  TextField, Typography,
} from '@mui/material'
import { useProject } from '../store/ProjectContext'
import { useAuth } from '../hooks/useAuth'
import { imagesApi } from '../api/images'
import { issuesApi, type Issue, type IssueOwner } from '../api/issues'
import { siteloopApi, type Suggestion } from '../api/siteloop'
import { AuthImg, EngineChip, SectionTitle, SuggestionCard } from '../components/siteloop/shared'
import HazardConfirmButton from '../components/siteloop/HazardConfirmButton'
import type { SiteImage } from '../types'

const COLUMNS: { key: string; title: string; statuses: Issue['status'][] }[] = [
  { key: 'open', title: '待派发', statuses: ['open'] },
  { key: 'doing', title: '整改中', statuses: ['dispatched', 'rectifying'] },
  { key: 'review', title: '待复查', statuses: ['resolved'] },
  { key: 'closed', title: '已销项', statuses: ['closed'] },
]

const RISK_TXT: Record<string, string> = { low: '低', medium: '中', high: '高', critical: '严重' }

const StepDialog: React.FC<{ issue: Issue; mode: 'dispatch' | 'rectify' | 'review' | null; onClose: () => void; onDone: () => void }> = ({ issue, mode, onClose, onDone }) => {
  const [owners, setOwners] = useState<IssueOwner[]>([])
  const [owner, setOwner] = useState('')
  const [note, setNote] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => { if (mode === 'dispatch') issuesApi.owners(issue.project_id).then((r) => setOwners(r.data)).catch(() => undefined) }, [mode, issue.project_id])
  if (!mode) return null
  const upload = async () => {
    if (!file) throw new Error('请上传照片')
    const r = await imagesApi.uploadOne(file, issue.workpoint_id || undefined, undefined, 'phone', issue.project_id, new Date().toISOString(), `issue-${issue.id}-${issue.version}-${mode}`)
    return r.data[0].id
  }
  const submit = async (action?: 'return_review') => {
    setBusy(true); setErr('')
    try {
      if (mode === 'dispatch') {
        await issuesApi.transition(issue.id, { action: 'dispatch', expected_version: issue.version, owner_id: owner, deadline: issue.deadline || undefined })
      } else if (mode === 'rectify') {
        let cur = issue
        if (cur.status === 'dispatched') cur = (await issuesApi.transition(cur.id, { action: 'start', expected_version: cur.version })).data
        const img = await upload()
        await issuesApi.transition(cur.id, { action: 'submit_review', expected_version: cur.version, rectification_note: note, rectification_image_id: img })
      } else if (action === 'return_review') {
        await issuesApi.transition(issue.id, { action: 'return_review', expected_version: issue.version, reason: note })
      } else {
        const img = await upload()
        await issuesApi.transition(issue.id, { action: 'close', expected_version: issue.version, review_note: note, review_image_id: img })
      }
      onDone()
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  const title = { dispatch: '派发整改', rectify: '登记整改并提交复查', review: '现场复查' }[mode]
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>{title}：{issue.title}</DialogTitle>
      <DialogContent>
        <Stack gap={1.5} sx={{ mt: 1 }}>
          {mode === 'dispatch' && (
            <TextField select label="整改责任人" value={owner} onChange={(e) => setOwner(e.target.value)}>
              {owners.map((o) => <MenuItem key={o.id} value={o.id}>{o.name}</MenuItem>)}
            </TextField>
          )}
          {mode !== 'dispatch' && <>
            <Stack direction="row" gap={1}>
              {issue.discovery_image_id && <Box sx={{ width: 160 }}><Typography sx={{ fontSize: 11 }}>发现</Typography><AuthImg id={issue.discovery_image_id} height={100} /></Box>}
              {issue.rectification_image_id && <Box sx={{ width: 160 }}><Typography sx={{ fontSize: 11 }}>整改</Typography><AuthImg id={issue.rectification_image_id} height={100} /></Box>}
            </Stack>
            {issue.rectification_note && <Typography sx={{ fontSize: 13 }}>整改说明：{issue.rectification_note}</Typography>}
            <TextField label={mode === 'rectify' ? '整改说明' : '复查结论 / 退回理由'} multiline minRows={2} value={note} onChange={(e) => setNote(e.target.value)} inputProps={{ 'data-testid': 'step-note' }} />
            <Box><Typography sx={{ fontSize: 12.5, mb: 0.5 }}>{mode === 'rectify' ? '整改后照片' : '复查照片'}（必填）</Typography>
              <input type="file" accept="image/*" data-testid="step-photo" onChange={(e) => setFile(e.target.files?.[0] || null)} /></Box>
          </>}
          {err && <Alert severity="error">{err}</Alert>}
          {mode === 'review' && <Typography sx={{ fontSize: 12, color: '#7B8794' }}>复查人不能是整改提交人（系统强制）。</Typography>}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>取消</Button>
        {mode === 'review' && <Button color="error" disabled={busy || !note.trim()} onClick={() => submit('return_review')}>退回重改</Button>}
        <Button variant="contained" data-testid="step-submit" disabled={busy || (mode === 'dispatch' ? !owner : !note.trim() || !file)} onClick={() => submit()}>
          {mode === 'review' ? '复查通过并销项' : '提交'}
        </Button>
      </DialogActions>
    </Dialog>
  )
}

const SafetyPage: React.FC = () => {
  const { currentProject } = useProject()
  const { user } = useAuth()
  const [hazards, setHazards] = useState<Suggestion[]>([])
  const [issues, setIssues] = useState<Issue[]>([])
  const [images, setImages] = useState<SiteImage[]>([])
  const [analyzing, setAnalyzing] = useState<string | null>(null)
  const [result, setResult] = useState<any>(null)
  const [step, setStep] = useState<{ issue: Issue; mode: 'dispatch' | 'rectify' | 'review' } | null>(null)
  const [err, setErr] = useState('')
  const [morePhotos, setMorePhotos] = useState(false)
  const load = useCallback(() => {
    if (!currentProject) return
    const pid = currentProject.id
    Promise.all([
      siteloopApi.suggestions({ project_id: pid, status: 'open', agent_code: 'safety', limit: 50 }),
      siteloopApi.suggestions({ project_id: pid, status: 'open', agent_code: 'quality', limit: 50 }),
      issuesApi.list({ project_id: pid }),
      imagesApi.list({ project_id: pid, page_size: 12 }),
    ]).then(([a, b, c, d]) => {
      setHazards([...a.data, ...b.data])
      setIssues(c.data.filter((i) => i.category === '安全' || i.category === '质量'))
      setImages(d.data.items)
    }).catch((e) => setErr(e.message))
  }, [currentProject?.id])
  useEffect(load, [load])
  if (!currentProject) return <Alert severity="info">请先选择项目</Alert>
  const analyze = async (imageId: string) => {
    setAnalyzing(imageId); setResult(null)
    try {
      const r = await siteloopApi.runAgent('safety', { project_id: currentProject.id, image_id: imageId })
      setResult(r.data); load()
    } catch (e) { setResult({ error: (e as Error).message }) } finally { setAnalyzing(null) }
  }
  const runQuality = async () => {
    await siteloopApi.runAgent('quality', { project_id: currentProject.id }); load()
  }
  return (
    <Box>
      <Stack direction="row" alignItems="center" gap={1} sx={{ mb: 1.5 }} flexWrap="wrap">
        <Typography sx={{ fontSize: 20, fontWeight: 800, whiteSpace: 'nowrap' }}>安全质量</Typography>
        <Typography sx={{ fontSize: 12.5, color: '#5A6675', display: { xs: 'none', md: 'block' } }}>照片用于发现疑似隐患、记录整改与复查；照片中的机械只作观察，不计入机械台数。</Typography>
        <Button sx={{ ml: 'auto' }} size="small" variant="outlined" onClick={runQuality}>运行质量检查员</Button>
      </Stack>
      {err && <Alert severity="error">{err}</Alert>}
      <Grid container spacing={2}>
        <Grid item xs={12} md={5}>
          <SectionTitle hint="选择照片交安全巡检员分析">最近照片</SectionTitle>
          <Grid container spacing={1}>
            {images.slice(0, morePhotos ? images.length : 6).map((img) => (
              <Grid item xs={6} sm={4} key={img.id}>
                <Paper variant="outlined" sx={{ p: 0.5 }}>
                  <AuthImg id={img.id} height={90} />
                  <Typography sx={{ fontSize: 10.5, color: '#5A6675' }} noWrap>{img.capture_time?.slice(0, 16).replace('T', ' ')}</Typography>
                  <Box sx={{ height: 18 }}>{(img as any).source_kind === 'synthetic' && <Chip size="small" label="仿真照片" color="warning" sx={{ height: 16, fontSize: 10 }} />}</Box>
                  <Button size="small" fullWidth disabled={!!analyzing} onClick={() => analyze(img.id)} data-testid="analyze-photo">
                    {analyzing === img.id ? <CircularProgress size={14} /> : 'AI找隐患'}
                  </Button>
                </Paper>
              </Grid>
            ))}
          </Grid>
          {images.length > 6 && !morePhotos && <Button size="small" sx={{ mt: 1 }} onClick={() => setMorePhotos(true)}>显示更多照片（{images.length}）</Button>}
          {images.length === 0 && <Typography sx={{ fontSize: 13, color: '#7B8794' }}>本项目暂无照片</Typography>}
          {result && (
            <Paper variant="outlined" sx={{ p: 1.5, mt: 1.5 }} data-testid="safety-result">
              {result.error ? <Alert severity="error">{result.error}</Alert> : <>
                <Stack direction="row" gap={1} alignItems="center"><Typography sx={{ fontWeight: 700 }}>安全巡检员结果</Typography><EngineChip engine={result.run?.engine} /></Stack>
                {result.run?.status === 'failed' && <Alert severity="warning" sx={{ mt: 1 }}>{result.run.error}</Alert>}
                <Typography sx={{ fontSize: 13, mt: 1 }}>疑似隐患 {result.hazards?.length ?? 0} 项（已进入待确认列表）</Typography>
                {result.equipment_observed?.length > 0 && <Typography sx={{ fontSize: 12.5, color: '#5A6675' }}>观察到的机械（仅本照片、仅观察，不累计）：{result.equipment_observed.map((e: any) => `${e.name}${e.count_in_this_photo ?? ''}`).join('、')}</Typography>}
              </>}
            </Paper>
          )}
        </Grid>
        <Grid item xs={12} md={7}>
          <SectionTitle hint={`${hazards.length} 项`}>待确认：AI 发现的疑似问题</SectionTitle>
          <Stack gap={1}>
            {hazards.map((s) => <SuggestionCard key={s.id} s={s} onChanged={load} primary={<HazardConfirmButton s={s} onDone={load} />} />)}
            {hazards.length === 0 && <Typography sx={{ fontSize: 13, color: '#7B8794' }}>暂无待确认项</Typography>}
          </Stack>
        </Grid>
      </Grid>
      <SectionTitle hint="派发 → 整改（照片）→ 独立复查（照片）→ 销项">整改闭环</SectionTitle>
      <Grid container spacing={1.5}>
        {COLUMNS.map((col) => {
          const rows = issues.filter((i) => col.statuses.includes(i.status)).slice(0, col.key === 'closed' ? 8 : 30)
          return (
            <Grid item xs={12} sm={6} md={3} key={col.key}>
              <Paper variant="outlined" sx={{ p: 1, bgcolor: '#F8FAFC', minHeight: { xs: 0, md: 200 } }} data-testid={`col-${col.key}`}>
                <Typography sx={{ fontWeight: 800, fontSize: 13.5, mb: 1 }}>{col.title}（{issues.filter((i) => col.statuses.includes(i.status)).length}）</Typography>
                <Stack gap={1}>
                  {rows.length === 0 && <Typography sx={{ fontSize: 12.5, color: '#9AA5B1' }}>无</Typography>}
                  {rows.map((i) => (
                    <Paper key={i.id} variant="outlined" sx={{ p: 1 }} data-testid="issue-card">
                      <Stack direction="row" gap={0.5} alignItems="center">
                        <Chip size="small" label={i.category} sx={{ height: 18, fontSize: 10.5 }} />
                        <Chip size="small" label={RISK_TXT[i.risk_level]} color={i.risk_level === 'high' || i.risk_level === 'critical' ? 'error' : 'default'} sx={{ height: 18, fontSize: 10.5 }} />
                        {i.overdue && <Chip size="small" label="逾期" color="error" variant="outlined" sx={{ height: 18, fontSize: 10.5 }} />}
                      </Stack>
                      <Typography sx={{ fontSize: 13, fontWeight: 600, mt: 0.5 }}>{i.title}</Typography>
                      <Typography sx={{ fontSize: 11.5, color: '#7B8794' }}>期限 {i.deadline || '—'}</Typography>
                      {i.status === 'open' && <Button size="small" onClick={() => setStep({ issue: i, mode: 'dispatch' })}>派发</Button>}
                      {(i.status === 'dispatched' || i.status === 'rectifying') && i.owner_id === user?.id && <Button size="small" onClick={() => setStep({ issue: i, mode: 'rectify' })} data-testid="rectify-btn">登记整改</Button>}
                      {i.status === 'resolved' && i.review_submitted_by !== user?.id && <Button size="small" onClick={() => setStep({ issue: i, mode: 'review' })} data-testid="review-btn">复查</Button>}
                    </Paper>
                  ))}
                </Stack>
              </Paper>
            </Grid>
          )
        })}
      </Grid>
      {step && <StepDialog issue={step.issue} mode={step.mode} onClose={() => setStep(null)} onDone={() => { setStep(null); load() }} />}
    </Box>
  )
}

export default SafetyPage
