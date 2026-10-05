/** 安全/质量建议 → 人工确认 → 生成整改单并派发（可修改标题、等级、责任人、期限） */
import React, { useEffect, useState } from 'react'
import { Button, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Stack, TextField, Typography } from '@mui/material'
import { issuesApi, type IssueOwner } from '../../api/issues'
import { siteloopApi, type Suggestion } from '../../api/siteloop'

const HazardConfirmButton: React.FC<{ s: Suggestion; onDone?: () => void }> = ({ s, onDone }) => {
  const action = s.proposed_action || {}
  const [open, setOpen] = useState(false)
  const [owners, setOwners] = useState<IssueOwner[]>([])
  const [form, setForm] = useState({
    title: String(action.title || s.title), risk_level: String(action.risk_level || (s.severity === 'info' ? 'low' : s.severity) || 'medium'),
    owner_id: '', deadline: new Date(Date.now() + 86400000 * Number(action.deadline_days ?? (s.kind === 'schedule_risk' ? 7 : 3))).toISOString().slice(0, 10),
    control_measures: String(action.control_measures || (Array.isArray(action.actions) ? action.actions.join('；') : '')),
  })
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => {
    if (open) issuesApi.owners(s.project_id).then((r) => setOwners(r.data)).catch(() => setOwners([]))
  }, [open, s.project_id])
  const submit = async () => {
    setBusy(true); setErr('')
    try {
      await siteloopApi.confirmIssue(s.id, { ...form, owner_id: form.owner_id || undefined })
      setOpen(false)
      onDone?.()
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  const label = s.kind === 'schedule_risk' ? '采纳并派发跟进' : action.category === '质量' ? '确认为质量问题' : '确认隐患并派发整改'
  return (
    <>
      <Button size="small" variant="contained" color={s.kind === 'schedule_risk' ? 'primary' : 'warning'} onClick={() => setOpen(true)} data-testid="confirm-hazard">{label}</Button>
      <Dialog open={open} onClose={() => setOpen(false)} fullWidth maxWidth="sm">
        <DialogTitle>{label}</DialogTitle>
        <DialogContent>
          <Typography sx={{ fontSize: 12.5, color: '#5A6675', mb: 1 }}>AI 只给出疑似判断；由你现场核实后确认。修改内容会记录为"修正采纳"，用于评估误报。</Typography>
          <Stack gap={1.5} sx={{ mt: 1 }}>
            <TextField label="问题描述" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} fullWidth />
            <Stack direction="row" gap={1.5}>
              <TextField select label="风险等级" value={form.risk_level} onChange={(e) => setForm({ ...form, risk_level: e.target.value })} sx={{ flex: 1 }}>
                {[['low', '低'], ['medium', '中'], ['high', '高'], ['critical', '严重']].map(([v, l]) => <MenuItem key={v} value={v}>{l}</MenuItem>)}
              </TextField>
              <TextField type="date" label="整改期限" value={form.deadline} onChange={(e) => setForm({ ...form, deadline: e.target.value })} sx={{ flex: 1 }} InputLabelProps={{ shrink: true }} />
            </Stack>
            <TextField select label="整改责任人（选填，选了即派发）" value={form.owner_id} onChange={(e) => setForm({ ...form, owner_id: e.target.value })} inputProps={{ 'data-testid': 'owner-select' }}>
              <MenuItem value="">暂不派发</MenuItem>
              {owners.map((o) => <MenuItem key={o.id} value={o.id}>{o.name}</MenuItem>)}
            </TextField>
            <TextField label="管控措施" multiline minRows={2} value={form.control_measures} onChange={(e) => setForm({ ...form, control_measures: e.target.value })} />
          </Stack>
          {err && <Typography color="error" sx={{ fontSize: 12.5, mt: 1 }}>{err}</Typography>}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpen(false)}>取消</Button>
          <Button variant="contained" disabled={busy || !form.title.trim()} onClick={submit} data-testid="confirm-hazard-submit">确认生成整改单</Button>
        </DialogActions>
      </Dialog>
    </>
  )
}

export default HazardConfirmButton
