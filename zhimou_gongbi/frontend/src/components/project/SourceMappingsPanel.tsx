/** 人工来源身份关联：同一出处版本追加治理修订，保留历史，不分配实绩。 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Alert, Box, Button, Checkbox, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, Divider, FormControlLabel, MenuItem, Pagination, Paper, Stack, TextField, Typography } from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import { provenanceApi, type SourceMapping, type SourceTarget, type SourceTargetType } from '../../api/provenance'
import { useAuth } from '../../hooks/useAuth'
import { useProject } from '../../store/ProjectContext'
import { useUIContext } from '../../store/UIContext'

const TYPES: { value: SourceTargetType; label: string }[] = [{ value: 'work_task', label: '计量任务' }, { value: 'workpoint', label: '工程分项' }, { value: 'p6_task', label: 'P6 作业' }]
const label = (type: SourceTargetType) => TYPES.find(item => item.value === type)?.label || type
const identity = (row: { source_system: string; external_id: string; source_version: string }) => JSON.stringify([row.source_system.trim(), row.external_id.trim(), row.source_version.trim()])
const targetLabel = (row: SourceTarget) => `${row.code || '无编号'} · ${row.name || '未命名'}${row.unit ? ` · ${row.unit}` : ''} · ID ${row.id.slice(0, 8)}${row.import_id ? ` · 计划批次 ${row.import_id.slice(0, 8)}` : ''}`
type Draft = { source_system: string; external_id: string; source_version: string; target_type: SourceTargetType; target_id: string; note: string; confirmed: boolean; expected_revision: number; expected_mapping_id: string | null }
const blank = (): Draft => ({ source_system: '', external_id: '', source_version: '', target_type: 'work_task', target_id: '', note: '', confirmed: false, expected_revision: 0, expected_mapping_id: null })
const PAGE_SIZE = 10

const SourceMappingsPanel: React.FC = () => {
  const { currentProject, projectKey } = useProject()
  const { user, token } = useAuth()
  const { showSnackbar, setUnsavedChanges } = useUIContext()
  const projectId = currentProject?.id || ''
  const contextScope = JSON.stringify([user?.id || '', token || '', projectKey, projectId, user?.role || ''])
  const canManage = ['manager', 'admin'].includes(user?.role || '')
  const [rows, setRows] = useState<SourceMapping[]>([])
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState('')
  const [search, setSearch] = useState('')
  const [history, setHistory] = useState(false)
  const [page, setPage] = useState(1)
  const [detail, setDetail] = useState<SourceMapping | null>(null)
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState<Draft>(blank)
  const [baseline, setBaseline] = useState('')
  const [targets, setTargets] = useState<SourceTarget[]>([])
  const [targetSearch, setTargetSearch] = useState('')
  const [targetQuery, setTargetQuery] = useState('')
  const [targetLoading, setTargetLoading] = useState(false)
  const [targetError, setTargetError] = useState('')
  const [truncated, setTruncated] = useState(false)
  const [targetRetry, setTargetRetry] = useState(0)
  const [saving, setSaving] = useState(false)
  const [formError, setFormError] = useState('')
  const [conflict, setConflict] = useState(false)
  const [reviewNotice, setReviewNotice] = useState('')
  const [discard, setDiscard] = useState(false)
  const scope = useRef(contextScope), alive = useRef(false), readEpoch = useRef(0), writeEpoch = useRef(0), targetEpoch = useRef(0), busy = useRef(false)
  const targetScope = useRef('')
  const loadedScope = useRef(''), draftScope = useRef(''), detailScope = useRef('')
  scope.current = contextScope
  targetScope.current = JSON.stringify([contextScope, open, draft.target_type, targetQuery])
  const inContext = useCallback((key: string) => scope.current === key && !!token && localStorage.getItem('token') === token, [token])

  const load = useCallback(async (): Promise<SourceMapping[] | null> => {
    if (!projectId || !inContext(contextScope)) return null
    const pid = projectId, key = contextScope, epoch = ++readEpoch.current
    const fresh = () => alive.current && inContext(key) && readEpoch.current === epoch
    setLoading(true); setLoadError('')
    try {
      const res = await provenanceApi.sources(pid)
      if (res.data?.project_id !== pid || res.data?.scope !== 'source_identity_only' || !Array.isArray(res.data.items)
        || res.data.items.some(row => row.project_id !== pid || !Number.isInteger(row.governance_revision) || row.governance_revision < 1)) throw new Error('来源关联范围或版本信息不完整，请重试。')
      if (!fresh()) return null
      loadedScope.current = key
      setRows(res.data.items); return res.data.items
    } catch (error: any) {
      if (fresh()) setLoadError(error?.message || '来源关联加载失败，请重试。')
      return null
    } finally { if (fresh()) setLoading(false) }
  }, [projectId, contextScope, inContext])
  useEffect(() => {
    alive.current = true; scope.current = contextScope; busy.current = false
    loadedScope.current = ''; draftScope.current = ''; detailScope.current = ''
    setRows([]); setLoadError(''); setOpen(false); setDetail(null); setDraft(blank()); setBaseline(''); setConflict(false); setFormError(''); setReviewNotice(''); setSaving(false); setDiscard(false); setSearch(''); setPage(1); setHistory(false)
    void load()
    return () => { alive.current = false; readEpoch.current += 1; writeEpoch.current += 1; targetEpoch.current += 1; busy.current = false }
  }, [contextScope, load])
  useEffect(() => {
    const epoch = ++targetEpoch.current
    setTargets([]); setTargetError(''); setTruncated(false); setTargetLoading(false)
    if (!open || !projectId || !inContext(contextScope)) return
    const key = targetScope.current, contextKey = contextScope, pid = projectId, type = draft.target_type
    const fresh = () => alive.current && inContext(contextKey) && targetScope.current === key && epoch === targetEpoch.current
    setTargetLoading(true)
    void provenanceApi.sourceTargets(pid, type, targetQuery).then(res => {
      if (res.data?.project_id !== pid || res.data?.target_type !== type || !Array.isArray(res.data.items)) throw new Error('候选对象范围不一致，请重试。')
      if (fresh()) { setTargets(res.data.items); setTruncated(!!res.data.truncated) }
    }).catch((error: any) => { if (fresh()) setTargetError(error?.message || '候选对象加载失败。') })
      .finally(() => { if (fresh()) setTargetLoading(false) })
    return () => { targetEpoch.current += 1 }
  }, [projectId, contextScope, inContext, open, draft.target_type, targetQuery, targetRetry])

  const dirty = open && JSON.stringify(draft) !== baseline
  useEffect(() => {
    setUnsavedChanges(dirty || saving, undefined, saving ? { blocked: true, message: '来源关联正在保存，请等待结果后再切换项目或离开。' } : { message: '来源关联输入尚未保存。离开后本次输入将丢失。' })
    return () => setUnsavedChanges(false)
  }, [dirty, saving, setUnsavedChanges])
  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => { if (dirty || busy.current) { event.preventDefault(); event.returnValue = '' } }
    window.addEventListener('beforeunload', warn); return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  const scopedRows = loadedScope.current === contextScope && inContext(contextScope) ? rows : []
  const heads = useMemo(() => {
    const result = new Map<string, SourceMapping>()
    scopedRows.forEach(row => { const old = result.get(identity(row)); if (!old || old.governance_revision < row.governance_revision) result.set(identity(row), row) })
    return result
  }, [scopedRows])
  const filtered = scopedRows.filter(row => (history || heads.get(identity(row))?.id === row.id) && [row.source_system, row.external_id, row.source_version, row.note, row.target_id].some(text => (text || '').toLocaleLowerCase().includes(search.trim().toLocaleLowerCase())))
  const pages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const visible = filtered.slice((Math.min(page, pages) - 1) * PAGE_SIZE, Math.min(page, pages) * PAGE_SIZE)
  const ready = !loading && !loadError && !!projectId && inContext(contextScope) && loadedScope.current === contextScope
  const discardDraft = () => { if (busy.current || !inContext(contextScope)) return; setOpen(false); setDiscard(false); setConflict(false); setDraft(blank()); setFormError(''); setReviewNotice('') }
  const close = () => { if (busy.current || !inContext(contextScope)) return; if (dirty) setDiscard(true); else discardDraft() }
  const edit = (row?: SourceMapping) => {
    if (!canManage || !ready || busy.current || !inContext(contextScope)) return
    draftScope.current = contextScope
    const next: Draft = row ? { source_system: row.source_system, external_id: row.external_id, source_version: row.source_version, target_type: row.target_type, target_id: row.target_id, note: row.note || '', confirmed: false, expected_revision: row.governance_revision, expected_mapping_id: row.id } : blank()
    setDraft(next); setBaseline(JSON.stringify(next)); setTargetSearch(''); setTargetQuery(''); setOpen(true); setDetail(null); setFormError(''); setConflict(false); setReviewNotice(''); setDiscard(false)
  }
  const update = (patch: Partial<Draft>) => {
    if (busy.current || !inContext(contextScope)) return
    setDraft(previous => ({ ...previous, ...patch, ...(!('confirmed' in patch) ? { confirmed: false } : {}) }))
    if (!conflict) setFormError('')
  }
  const save = async () => {
    if (!canManage || busy.current || !ready || conflict || targetLoading || targetError || !draft.confirmed || !targets.some(item => item.id === draft.target_id) || !inContext(contextScope)) return
    const input = { ...draft, source_system: draft.source_system.trim(), external_id: draft.external_id.trim(), source_version: draft.source_version.trim(), note: draft.note.trim(), confirmed: true as const }
    if (!input.source_system || !input.external_id || !input.source_version || !input.note) { setFormError('请完整填写来源身份、出处版本和人工核对说明。'); return }
    const pid = projectId, key = contextScope, epoch = ++writeEpoch.current
    const fresh = () => alive.current && inContext(key) && epoch === writeEpoch.current
    busy.current = true; setSaving(true); setFormError('')
    try {
      const res = await provenanceApi.appendSource(pid, input)
      if (!fresh()) return
      if (res.data?.scope !== 'source_identity_only' || res.data?.mapping?.project_id !== pid || res.data.mapping.governance_revision !== input.expected_revision + 1) throw new Error('保存结果缺少有效治理版本，请刷新核对。')
      setOpen(false); setDraft(blank()); setConflict(false); showSnackbar('来源关联已记录，旧修订保留；实绩和价格未更改', 'success')
      await load()
    } catch (error: any) {
      if (fresh()) { setFormError(error?.message || '保存失败，输入已保留。'); if (error?.code === 409 || error?.response?.status === 409) { setConflict(true); setDraft(previous => ({ ...previous, confirmed: false })) } }
    } finally { if (fresh()) { busy.current = false; setSaving(false) } }
  }
  const refreshConflict = async () => {
    if (busy.current || !inContext(contextScope)) return
    const key = contextScope, requested = identity(draft)
    const latest = await load()
    if (!latest || !alive.current || !inContext(key)) return
    const head = latest.filter(row => identity(row) === requested).sort((a, b) => b.governance_revision - a.governance_revision)[0]
    setDraft(previous => ({ ...previous, expected_revision: head?.governance_revision || 0, expected_mapping_id: head?.id || null, confirmed: false }))
    setConflict(false); setFormError(''); setReviewNotice(head ? `最新治理修订为 ${head.governance_revision}，指向${label(head.target_type)} ${head.target_id}。你的目标和说明已保留，请核对后再次确认；保存将追加修订。` : '此来源版本暂无关联，输入已保留。请核对后再次确认。')
  }

  if (!projectId) return <Alert severity="info">请先选择项目，再查看来源关联。</Alert>
  return <Paper variant="outlined" sx={{ minWidth: 0 }}>
    <Box sx={{ p: 2 }}>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} alignItems={{ xs: 'stretch', sm: 'center' }}>
        <Box sx={{ flex: 1, minWidth: 0 }}><Typography variant="h6" fontWeight={700}>来源关联</Typography><Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>把外部编号与当前项目内部对象明确关联，每次变更保留修订历史。</Typography></Box>
        {canManage && <Button variant="contained" startIcon={<AddIcon />} disabled={!ready || saving} onClick={() => edit()}>登记来源关联</Button>}
      </Stack>
      <Alert severity="info" sx={{ mt: 1.5 }}>仅关联出处身份，不修改工程量、单价或已批准资料。P6 来源关联不等同于计量任务分配；未知来源不会因关联就成为真实采集。</Alert>
      {!canManage && <Typography variant="caption" color="text.secondary" sx={{ mt: 1, display: 'block' }}>当前角色可核对关联与历史；由区域管理员或系统管理员登记修订。</Typography>}
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} alignItems={{ xs: 'stretch', sm: 'center' }} sx={{ mt: 2 }}><TextField size="small" label="搜索外部编号、版本或核对说明" value={search} onChange={event => { setSearch(event.target.value); setPage(1) }} disabled={saving} sx={{ flex: 1 }} /><FormControlLabel control={<Checkbox checked={history} disabled={saving} onChange={event => { setHistory(event.target.checked); setPage(1) }} />} label="显示历史修订" /></Stack>
      {loadError && <Alert severity="error" sx={{ mt: 1.5 }} action={<Button color="inherit" disabled={loading || saving} onClick={() => void load()}>重试来源关联</Button>}>{loadError}{rows.length ? ' 当前显示上次结果，重试前不能修订。' : ''}</Alert>}
      {loading && <Stack direction="row" spacing={1} alignItems="center" sx={{ py: 2 }}><CircularProgress size={20} /><Typography variant="body2">正在加载来源关联…</Typography></Stack>}
      {ready && !scopedRows.length && <Typography variant="body2" color="text.secondary" sx={{ py: 3 }}>尚未登记来源关联。不会按相同名称自动匹配内部对象。</Typography>}
      {!!scopedRows.length && <><Typography variant="caption" color="text.secondary" sx={{ mt: 1.5, display: 'block' }}>匹配 {filtered.length} 项 · 每个外部来源版本独立管理修订</Typography><Box component="ul" aria-label="来源关联列表" sx={{ listStyle: 'none', p: 0, m: 0, mt: 1, border: 1, borderColor: 'divider', borderRadius: 1 }}>
        {visible.map((row, index) => <Box component="li" key={row.id}>
          {index > 0 && <Divider />}
          <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} alignItems={{ xs: 'stretch', sm: 'center' }} sx={{ p: 1.5 }}>
            <Box sx={{ flex: 1, minWidth: 0 }}><Typography variant="body2" fontWeight={700} sx={{ overflowWrap: 'anywhere' }}>{row.source_system} · {row.external_id}</Typography><Typography variant="caption" color="text.secondary" sx={{ display: 'block', overflowWrap: 'anywhere', mt: 0.5 }}>出处版本 {row.source_version} · {label(row.target_type)} · {row.target_id}</Typography><Stack direction="row" spacing={0.75} flexWrap="wrap" useFlexGap sx={{ mt: 0.75 }}><Chip size="small" variant="outlined" label={`治理修订 ${row.governance_revision}`} /><Chip size="small" color={row.is_active ? 'primary' : 'default'} variant="outlined" label={row.is_active ? '当前关联' : '历史修订'} /><Chip size="small" variant="outlined" color={row.confirmation_status === 'confirmed' ? 'default' : 'warning'} label={row.confirmation_status === 'confirmed' ? '已人工确认关联' : '历史确认记录缺失'} /></Stack></Box>
            <Stack direction="row" spacing={0.5}><Button size="small" disabled={saving} onClick={() => { if (inContext(contextScope)) { detailScope.current = contextScope; setDetail(row) } }}>核对记录</Button>{canManage && heads.get(identity(row))?.id === row.id && <Button size="small" disabled={!ready || saving} onClick={() => edit(row)}>追加修订</Button>}</Stack>
          </Stack>
        </Box>)}
        {!visible.length && <Typography component="li" variant="body2" color="text.secondary" sx={{ p: 2 }}>未匹配到来源记录。</Typography>}
      </Box>{pages > 1 && <Pagination count={pages} page={Math.min(page, pages)} disabled={saving} onChange={(_, next) => setPage(next)} size="small" sx={{ mt: 1.5 }} />}</>}
    </Box>
    <Dialog open={!!detail && detailScope.current === contextScope && inContext(contextScope)} onClose={() => setDetail(null)} maxWidth="sm" fullWidth><DialogTitle>来源关联记录</DialogTitle><DialogContent dividers>{detail && <Stack spacing={1.5}><Typography variant="body1" fontWeight={700} sx={{ overflowWrap: 'anywhere' }}>{detail.source_system} · {detail.external_id}</Typography><Typography variant="body2">出处版本：{detail.source_version} · 治理修订：{detail.governance_revision}</Typography><Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>关联对象：{label(detail.target_type)} · {detail.target_id}</Typography><Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>人工核对说明：{detail.note || '未记录'}</Typography><Divider /><Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>确认人 ID：{detail.confirmed_by || '历史记录未保存确认人'}</Typography><Typography variant="body2">确认时间：{detail.confirmed_at ? `${detail.confirmed_at} UTC` : '未保存，不补作已确认'}</Typography><Typography variant="caption" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>记录 ID：{detail.id}{detail.supersedes_id && ` · 前一修订：${detail.supersedes_id}`}</Typography></Stack>}</DialogContent><DialogActions><Button onClick={() => setDetail(null)}>关闭记录</Button></DialogActions></Dialog>
    <Dialog open={open && draftScope.current === contextScope && inContext(contextScope)} onClose={close} disableEscapeKeyDown={saving} maxWidth="sm" fullWidth>
      <DialogTitle>{draft.expected_mapping_id ? '追加来源关联修订' : '登记来源关联'}</DialogTitle>
      <DialogContent dividers><Stack spacing={2}>
        <Typography variant="body2" color="text.secondary">{currentProject?.name} · {draft.expected_mapping_id ? `当前治理修订 ${draft.expected_revision}，保存后追加新修订` : '新来源版本，首条治理修订为 1'}</Typography>
        {formError && <Alert severity="error">{formError}</Alert>}
        {conflict && <Alert severity="warning" action={<Button color="inherit" disabled={loading || saving} onClick={() => void refreshConflict()}>刷新关联并保留输入</Button>}>此来源版本已被修订，本次未保存。刷新后需重新核对目标和说明。</Alert>}
        {reviewNotice && <Alert severity="info" sx={{ overflowWrap: 'anywhere' }}>{reviewNotice}</Alert>}
        {loadError && <Alert severity="error">{loadError}</Alert>}
        <TextField label="来源系统" value={draft.source_system} onChange={event => update({ source_system: event.target.value })} disabled={saving || !!draft.expected_mapping_id} fullWidth inputProps={{ maxLength: 32 }} helperText="例如 BOQ、P6 或外部系统标识；保持出处中的身份，不按名称猜测。" />
        <TextField label="外部编号" value={draft.external_id} onChange={event => update({ external_id: event.target.value })} disabled={saving || !!draft.expected_mapping_id} fullWidth inputProps={{ maxLength: 128 }} helperText="BOQ 填清单编号；P6 填导出作业编号，不使用内部对象 ID 代替。" />
        <TextField label="出处版本" value={draft.source_version} onChange={event => update({ source_version: event.target.value })} disabled={saving || !!draft.expected_mapping_id} fullWidth inputProps={{ maxLength: 64 }} helperText="填写可回查的合同/清单版本或计划批次。不同出处版本独立登记。" />
        <Divider />
        <TextField id="source-association-target-type" select label="关联对象类型" value={draft.target_type} onChange={event => { update({ target_type: event.target.value as SourceTargetType, target_id: '' }); setTargetSearch(''); setTargetQuery('') }} disabled={saving || conflict} fullWidth>{TYPES.map(item => <MenuItem key={item.value} value={item.value}>{item.label}</MenuItem>)}</TextField>
        <Stack direction="row" spacing={1}><TextField size="small" label="搜索内部对象名称或编号" value={targetSearch} onChange={event => setTargetSearch(event.target.value)} disabled={saving || conflict} sx={{ flex: 1, minWidth: 0 }} /><Button disabled={saving || conflict || targetLoading} onClick={() => { setTargetQuery(targetSearch); setTargetRetry(value => value + 1) }}>查找对象</Button></Stack>
        {targetError && <Alert severity="error" action={<Button color="inherit" disabled={saving || targetLoading} onClick={() => setTargetRetry(value => value + 1)}>重试候选</Button>}>{targetError}</Alert>}
        <TextField id="source-association-target-id" select label="当前项目内部对象" value={draft.target_id} onChange={event => update({ target_id: event.target.value })} disabled={saving || conflict || targetLoading || !!targetError} fullWidth helperText={targetLoading ? '正在加载当前项目候选…' : truncated ? '仅显示前 200 项，请缩小搜索范围；需人工选择。' : '需人工选择；不会自动修改数量、价格或计划任务分配。'}>
          <MenuItem value="">请选择对象</MenuItem>{draft.target_id && !targets.some(item => item.id === draft.target_id) && <MenuItem value={draft.target_id} disabled>{draft.target_id}（当前候选未核对，请查找）</MenuItem>}{targets.map(item => <MenuItem key={item.id} value={item.id} sx={{ whiteSpace: 'normal', overflowWrap: 'anywhere' }}>{targetLabel(item)}</MenuItem>)}
        </TextField>
        <TextField label="人工核对说明与依据" value={draft.note} onChange={event => update({ note: event.target.value })} disabled={saving || conflict} fullWidth multiline minRows={3} maxRows={8} inputProps={{ maxLength: 8000 }} helperText="说明编号、出处版本和所选对象的对应依据。历史记录缺少确认人时，应重新核对，不补造过去的确认。" />
        <FormControlLabel control={<Checkbox checked={draft.confirmed} disabled={saving || conflict || loading || targetLoading || !!targetError} onChange={event => update({ confirmed: event.target.checked })} />} label="我已核对来源编号、出处版本和对象身份；仅确认关联，不认定真实采集、合同价格或计量认证。" />
      </Stack></DialogContent>
      <DialogActions><Button disabled={saving} onClick={close}>取消</Button><Button variant="contained" disabled={saving || conflict || !ready || !draft.confirmed || targetLoading || !!targetError || !targets.some(item => item.id === draft.target_id) || !draft.source_system.trim() || !draft.external_id.trim() || !draft.source_version.trim() || !draft.note.trim()} onClick={() => void save()}>{saving ? '保存修订中…' : '确认并保存关联'}</Button></DialogActions>
    </Dialog>
    <Dialog open={discard && draftScope.current === contextScope && inContext(contextScope)} onClose={() => setDiscard(false)} maxWidth="xs" fullWidth><DialogTitle>来源关联输入尚未保存</DialogTitle><DialogContent><Typography variant="body2">放弃后，本次输入将丢失；既有来源关联及历史修订不变。</Typography></DialogContent><DialogActions><Button onClick={() => setDiscard(false)}>继续核对</Button><Button color="error" onClick={discardDraft}>放弃输入</Button></DialogActions></Dialog>
  </Paper>
}
export default SourceMappingsPanel
