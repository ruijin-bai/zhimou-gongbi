/** AI 助手：7 个 Agent 的职责、工具、运行记录与建议处置统计（有依据、可纠正、可追踪） */
import React, { useCallback, useEffect, useState } from 'react'
import {
  Alert, Box, Button, Chip, CircularProgress, Collapse, Grid, MenuItem, Paper, Stack, TextField, Typography,
} from '@mui/material'
import { useProject } from '../store/ProjectContext'
import { useAuth } from '../hooks/useAuth'
import { ENGINE_LABEL, STATUS_LABEL, siteloopApi, type AgentInfo, type AgentRun, type Suggestion } from '../api/siteloop'
import { EngineChip, SectionTitle, SuggestionCard } from '../components/siteloop/shared'
import { actionFor } from '../components/siteloop/ActionFor'
import { TRIGGER_LABEL, toolLabel } from '../components/siteloop/labels'
import { useNavigate } from 'react-router-dom'

const RUNNABLE = new Set(['progress', 'data_audit', 'quality', 'commercial'])
const TRIGGER: Record<string, string> = { capture: '现场快报提交时自动运行', report: '生成周报/月报时运行', safety: '照片"AI找隐患"或快报提及安全时运行' }

const RunRow: React.FC<{ r: AgentRun }> = ({ r }) => {
  const [open, setOpen] = useState(false)
  return (
    <Paper variant="outlined" sx={{ p: 1 }}>
      <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap" sx={{ cursor: 'pointer' }} onClick={() => setOpen(!open)}>
        <Chip size="small" label={r.agent_name} sx={{ height: 20 }} />
        <Chip size="small" color={r.status === 'succeeded' ? 'success' : r.status === 'failed' ? 'error' : 'warning'} label={r.status === 'succeeded' ? '成功' : r.status === 'failed' ? '失败' : r.status} sx={{ height: 20 }} />
        <EngineChip engine={r.engine} />
        <Typography sx={{ fontSize: 12, color: '#5A6675' }}>{r.started_at.slice(5, 16).replace('T', ' ')}｜{TRIGGER_LABEL[r.trigger] || r.trigger}｜耗时 {r.duration_ms ?? '—'} ms</Typography>
        <Typography sx={{ fontSize: 12, ml: 'auto' }}>{r.output?.suggestions_created !== undefined ? `新建议 ${r.output.suggestions_created}` : ''}</Typography>
      </Stack>
      {r.error && <Typography sx={{ fontSize: 12, color: '#C0392B', mt: 0.5 }}>{r.error}</Typography>}
      <Collapse in={open}>
        <Typography sx={{ fontSize: 12, fontWeight: 700, mt: 1 }}>工具调用（读取了哪些业务数据）</Typography>
        {r.tool_calls.map((t, i) => (
          <Typography key={i} sx={{ fontSize: 12, fontFamily: 'monospace', color: '#334155' }}>{i + 1}. {toolLabel(t.tool)}　<span style={{ color: '#94A3B8' }}>{t.tool}({JSON.stringify(t.args)}) → {JSON.stringify(t.summary)}</span></Typography>
        ))}
        {r.output && <Typography sx={{ fontSize: 11.5, fontFamily: 'monospace', color: '#5A6675', mt: 0.5, wordBreak: 'break-all' }}>输出：{JSON.stringify(r.output).slice(0, 600)}</Typography>}
      </Collapse>
    </Paper>
  )
}

const AgentsPage: React.FC = () => {
  const { currentProject } = useProject()
  const { canReview } = useAuth()
  const [agents, setAgents] = useState<AgentInfo[]>([])
  const [llm, setLlm] = useState<{ configured: boolean; note: string } | null>(null)
  const [runs, setRuns] = useState<AgentRun[]>([])
  const [sugs, setSugs] = useState<Suggestion[]>([])
  const [filter, setFilter] = useState({ agent: '', status: 'open' })
  const [running, setRunning] = useState('')
  const [showAll, setShowAll] = useState(false)
  const navigate = useNavigate()
  const [err, setErr] = useState('')
  const load = useCallback(() => {
    if (!currentProject) return
    const pid = currentProject.id
    siteloopApi.agents(pid).then((r) => { setAgents(r.data.agents); setLlm({ configured: r.data.llm_configured, note: r.data.engine_note }) }).catch((e) => setErr(e.message))
    siteloopApi.runs(pid).then((r) => setRuns(r.data)).catch(() => undefined)
  }, [currentProject?.id])
  const loadSugs = useCallback(() => {
    if (!currentProject) return
    siteloopApi.suggestions({ project_id: currentProject.id, status: filter.status, agent_code: filter.agent || undefined, limit: 60 }).then((r) => setSugs(r.data)).catch(() => undefined)
  }, [currentProject?.id, filter])
  useEffect(load, [load])
  useEffect(loadSugs, [loadSugs])
  if (!currentProject) return <Alert severity="info">请先选择项目</Alert>
  const run = async (code: string) => {
    setRunning(code)
    try { await siteloopApi.runAgent(code, { project_id: currentProject.id }); load(); loadSugs() } catch (e) { setErr((e as Error).message) } finally { setRunning('') }
  }
  return (
    <Box>
      <Stack direction="row" alignItems="center" gap={1} sx={{ mb: 1.5 }}>
        <Typography sx={{ fontSize: 20, fontWeight: 800 }}>AI 助手</Typography>
        <Typography sx={{ fontSize: 12.5, color: '#5A6675' }}>每个 Agent 读取业务数据、给出带依据的建议；采纳/驳回/修正都留痕，不直接改动审批或计量。</Typography>
      </Stack>
      {llm && <Alert severity={llm.configured ? 'success' : 'info'} sx={{ mb: 2 }}>{llm.configured ? '已接入语言/视觉模型：解释文字与照片识别调用模型，输出经数字校验后才采用。' : '当前未接入语言/视觉模型：数值计算与规则检查照常运行，解释文字使用规则模板；照片隐患识别只对仿真照片读取预置标注。每条输出都标明引擎。'}</Alert>}
      {err && <Alert severity="error" sx={{ mb: 1 }}>{err}</Alert>}
      <Grid container spacing={1.5}>
        {agents.map((a) => {
          const st = a.suggestion_stats
          const decided = (st.accepted || 0) + (st.corrected || 0) + (st.rejected || 0) + (st.resolved || 0)
          return (
            <Grid item xs={12} sm={6} md={3} key={a.code}>
              <Paper variant="outlined" sx={{ p: 1.5, height: '100%' }} data-testid={`agent-${a.code}`}>
                <Stack direction="row" alignItems="center" gap={1}><Typography sx={{ fontWeight: 800 }}>{a.name}</Typography><Chip size="small" label={a.domain} sx={{ height: 20 }} /></Stack>
                <Typography sx={{ fontSize: 12.5, color: '#475569', mt: 0.5, minHeight: 54 }}>{a.duty}</Typography>
                <Typography sx={{ fontSize: 11, color: '#7B8794', mt: 0.5 }}>读取：{a.tools.map(toolLabel).join('、')}</Typography>
                <Typography sx={{ fontSize: 12, mt: 0.75 }}>待处置 {st.open || 0}｜采纳 {(st.accepted || 0) + (st.resolved || 0)}｜修正 {st.corrected || 0}｜驳回 {st.rejected || 0}{decided ? `｜采纳率 ${Math.round((((st.accepted || 0) + (st.corrected || 0) + (st.resolved || 0)) / decided) * 100)}%` : ''}</Typography>
                <Typography sx={{ fontSize: 11, color: '#7B8794' }}>最近运行：{a.last_run ? `${a.last_run.started_at.slice(5, 16).replace('T', ' ')}｜${ENGINE_LABEL(a.last_run.engine)}` : '尚未运行'}</Typography>
                {RUNNABLE.has(a.code) && canReview
                  ? <Button size="small" sx={{ mt: 1 }} variant="outlined" disabled={!!running} onClick={() => run(a.code)} data-testid={`run-${a.code}`}>{running === a.code ? <CircularProgress size={16} /> : '立即运行'}</Button>
                  : <Typography sx={{ fontSize: 11, color: '#7B8794', mt: 1 }}>{TRIGGER[a.code] || ''}</Typography>}
              </Paper>
            </Grid>
          )
        })}
      </Grid>
      <Grid container spacing={2} sx={{ mt: 1 }}>
        <Grid item xs={12} md={7}>
          <SectionTitle action={<Stack direction="row" gap={1}>
            <TextField select size="small" value={filter.agent} onChange={(e) => setFilter({ ...filter, agent: e.target.value })} sx={{ minWidth: 130 }} SelectProps={{ displayEmpty: true }}>
              <MenuItem value="">全部Agent</MenuItem>{agents.map((a) => <MenuItem key={a.code} value={a.code}>{a.name}</MenuItem>)}
            </TextField>
            <TextField select size="small" value={filter.status} onChange={(e) => setFilter({ ...filter, status: e.target.value })} sx={{ minWidth: 110 }}>
              {['open', 'accepted', 'corrected', 'rejected', 'all'].map((s) => <MenuItem key={s} value={s}>{s === 'all' ? '全部' : STATUS_LABEL[s]}</MenuItem>)}
            </TextField></Stack>}>建议</SectionTitle>
          <Stack gap={1}>
            {sugs.map((s) => <SuggestionCard key={s.id} s={s} compact onChanged={() => { loadSugs(); load() }}
              primary={actionFor(s, () => { loadSugs(); load() }, navigate)} />)}
            {sugs.length === 0 && <Typography sx={{ fontSize: 13, color: '#7B8794' }}>无</Typography>}
          </Stack>
        </Grid>
        <Grid item xs={12} md={5}>
          <SectionTitle hint="点开看工具调用">运行记录</SectionTitle>
          <Stack gap={0.75}>{runs.slice(0, showAll ? runs.length : 10).map((r) => <RunRow key={r.id} r={r} />)}
            {runs.length > 10 && !showAll && <Button size="small" onClick={() => setShowAll(true)}>显示全部 {runs.length} 条</Button>}</Stack>
        </Grid>
      </Grid>
    </Box>
  )
}

export default AgentsPage
