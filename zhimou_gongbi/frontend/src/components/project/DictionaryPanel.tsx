/** DictionaryPanel — 当前项目词表维护；不直接改写历史日报。 */
import React, { useCallback, useEffect, useRef, useState } from 'react'
import {
  Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent,
  DialogTitle, Divider, MenuItem, Pagination, Paper, Stack, Tab, Tabs, TextField, Typography,
} from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import { dictionariesApi, type DictionaryConfig } from '../../api/dictionaries'
import { useAuth } from '../../hooks/useAuth'
import { useProject } from '../../store/ProjectContext'
import { useUIContext } from '../../store/UIContext'

type Category = 'crew' | 'unit' | 'process'
type Dictionary = Record<Category, string[]>
type Action = 'add' | 'delete' | 'replace'
const CATEGORIES: { key: Category; label: string; description: string }[] = [
  { key: 'crew', label: '分包队伍', description: '维护项目词表中的队伍名称。' },
  { key: 'unit', label: '工程量单位', description: '维护单位的文字写法；词表维护不换算工程量。' },
  { key: 'process', label: '工序名称', description: '维护项目词表中的工序名称。' },
]
const PAGE_SIZE = 12
const verify = (value: DictionaryConfig, projectId: string) => {
  if (value?.project_id !== projectId || value?.scope !== 'project_dictionary_only'
    || CATEGORIES.some(({ key }) => !Array.isArray(value.categories?.[key]?.values)
      || value.categories[key].values.some(word => typeof word !== 'string')
      || !Number.isInteger(value.categories[key].revision) || value.categories[key].revision < 0)) {
    throw new Error('词表版本信息不完整，未开放修改。请重试或联系管理员。')
  }
  return value
}

const DictionaryPanel: React.FC = () => {
  const { currentProject, projectKey } = useProject()
  const { isAdmin, user, token } = useAuth()
  const { showSnackbar, setUnsavedChanges } = useUIContext()
  const projectId = currentProject?.id || ''
  const contextScope = JSON.stringify([user?.id || '', token || '', projectKey, projectId, user?.role || ''])
  const [data, setData] = useState<Dictionary | null>(null)
  const [revisions, setRevisions] = useState<Record<Category, number>>({ crew: 0, unit: 0, process: 0 })
  const [conflict, setConflict] = useState(false)
  const [category, setCategory] = useState<Category>('crew')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState('')
  const [dialog, setDialog] = useState<Action | null>(null)
  const [source, setSource] = useState('')
  const [target, setTarget] = useState('')
  const [preview, setPreview] = useState(false)
  const [formError, setFormError] = useState('')
  const [saving, setSaving] = useState(false)
  const [discardOpen, setDiscardOpen] = useState(false)
  const scope = useRef(contextScope)
  const alive = useRef(false)
  const readEpoch = useRef(0)
  const writeEpoch = useRef(0)
  const busy = useRef(false)
  const loadedScope = useRef('')
  const draftScope = useRef('')
  scope.current = contextScope
  const inContext = useCallback((key: string) => scope.current === key && !!token && localStorage.getItem('token') === token, [token])

  const load = useCallback(async () => {
    if (!projectId || !inContext(contextScope)) return false
    const pid = projectId, key = contextScope, epoch = ++readEpoch.current
    const fresh = () => alive.current && inContext(key) && epoch === readEpoch.current
    setLoading(true)
    setLoadError('')
    try {
      const res = await dictionariesApi.config(pid)
      const config = verify(res.data, pid)
      if (!fresh()) return false
      loadedScope.current = key
      setData({ crew: config.categories.crew.values, unit: config.categories.unit.values, process: config.categories.process.values })
      setRevisions({ crew: config.categories.crew.revision, unit: config.categories.unit.revision, process: config.categories.process.revision })
      return true
    } catch (err: any) {
      if (fresh()) setLoadError(err?.response?.data?.message || err?.message || '词表加载失败，请重试。')
      return false
    } finally {
      if (fresh()) setLoading(false)
    }
  }, [projectId, contextScope, inContext])

  useEffect(() => {
    alive.current = true
    scope.current = contextScope
    busy.current = false
    loadedScope.current = ''; draftScope.current = ''
    setData(null); setLoadError(''); setLoading(false)
    setDialog(null); setSource(''); setTarget(''); setPreview(false); setFormError(''); setSaving(false); setDiscardOpen(false); setConflict(false)
    setSearch(''); setPage(1); setCategory('crew'); setRevisions({ crew: 0, unit: 0, process: 0 })
    void load()
    return () => {
      alive.current = false
      readEpoch.current += 1
      writeEpoch.current += 1
      busy.current = false
    }
  }, [contextScope, load])

  const dirty = !!dialog && dialog !== 'delete' && (!!source || !!target)
  useEffect(() => {
    setUnsavedChanges(dirty || saving, undefined, saving
      ? { message: '词表正在保存，请等待结果后再离开或切换项目。', blocked: true }
      : { message: '此词条操作尚未保存。离开后输入内容将丢失。' })
    return () => setUnsavedChanges(false)
  }, [dirty, saving, setUnsavedChanges])
  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => {
      if (dirty || busy.current) { event.preventDefault(); event.returnValue = '' }
    }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  const current = CATEGORIES.find(item => item.key === category)!
  const scopedData = loadedScope.current === contextScope && inContext(contextScope) ? data : null
  const values = scopedData?.[category] || []
  const filtered = values.filter(value => value.toLocaleLowerCase().includes(search.trim().toLocaleLowerCase()))
  const pageCount = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const visible = filtered.slice((Math.min(page, pageCount) - 1) * PAGE_SIZE, Math.min(page, pageCount) * PAGE_SIZE)
  const ready = !!scopedData && !loading && !loadError
  const openAction = (action: Action, word = '') => {
    if (!isAdmin || !ready || busy.current || !inContext(contextScope)) return
    draftScope.current = contextScope
    setDialog(action); setSource(word); setTarget(''); setPreview(false); setFormError(''); setConflict(false)
  }
  const discardDraft = () => {
    if (busy.current || !inContext(contextScope)) return
    setDialog(null); setSource(''); setTarget(''); setPreview(false); setFormError(''); setDiscardOpen(false); setConflict(false)
  }
  const closeDialog = () => {
    if (busy.current || !inContext(contextScope)) return
    if (dirty) setDiscardOpen(true)
    else discardDraft()
  }

  const saveValues = async (action: Action) => {
    if (!isAdmin || !projectId || !data || busy.current || dialog !== action || !ready || conflict || !inContext(contextScope)) return
    const destination = target.trim(), original = source.trim()
    if (action === 'add' && (!destination || values.includes(destination))) {
      setFormError(!destination ? '请输入词条名称。' : '该词条已存在，请使用其他名称。')
      return
    }
    if (action === 'replace' && (!preview || !values.includes(original) || !destination || original === destination)) return
    if (action === 'delete' && !values.includes(original)) return
    const next = action === 'add' ? [...values, destination]
      : action === 'delete' ? values.filter(value => value !== original)
        : [...new Set(values.filter(value => value !== original).concat(destination))]
    const pid = projectId, key = contextScope, selectedCategory = category, epoch = ++writeEpoch.current
    const fresh = () => alive.current && inContext(key) && epoch === writeEpoch.current
    busy.current = true; setSaving(true); setFormError('')
    try {
      const res = await dictionariesApi.update(pid, selectedCategory, next, revisions[selectedCategory])
      if (!fresh()) return
      if (res.data?.category !== selectedCategory || !Array.isArray(res.data.values) || !Number.isInteger(res.data.revision)) throw new Error('保存结果缺少词表版本，请刷新核对。')
      setData(previous => previous ? { ...previous, [selectedCategory]: res.data.values } : previous)
      setRevisions(previous => ({ ...previous, [selectedCategory]: res.data.revision }))
      setDialog(null); setSource(''); setTarget(''); setPreview(false)
      showSnackbar(action === 'delete' ? '词条已从词表移除' : action === 'replace' ? '词表已替换，历史日报保持原样' : '词条已加入词表', 'success')
      await load()
    } catch (err: any) {
      if (fresh()) {
        setFormError(err?.message || '词表保存失败，输入已保留，请重试。')
        if (err?.code === 409 || err?.response?.status === 409) { setConflict(true); setPreview(false) }
      }
    } finally {
      if (fresh()) { busy.current = false; setSaving(false) }
    }
  }
  const refreshConflict = async () => {
    if (busy.current || !inContext(contextScope)) return
    const key = contextScope
    const ok = await load()
    if (ok && alive.current && inContext(key)) {
      setConflict(false); setPreview(false); setFormError('最新词表已加载，输入已保留。请核对词条后重新确认本次操作。')
    }
  }
  const previewReplacement = () => {
    if (!ready || conflict || busy.current || !inContext(contextScope)) return
    if (!values.includes(source.trim())) { setFormError('请从当前词表中选择待替换词条。'); return }
    if (!target.trim() || source.trim() === target.trim()) { setFormError('请输入与原值不同的目标词条。'); return }
    setFormError(''); setPreview(true)
  }

  if (!projectId) return <Alert severity="info">请先选择项目，再维护词表。</Alert>
  return <Paper variant="outlined" sx={{ minWidth: 0 }}>
    <Box sx={{ p: 2 }}>
      <Typography variant="h6" fontWeight={700}>数据字典</Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>维护 {currentProject?.name} 的分类词表。所有操作只修改词表，已保存日报和报告保持原样。</Typography>
    </Box>
    <Tabs value={category} onChange={(_, next: Category) => { if (!busy.current) { setCategory(next); setSearch(''); setPage(1) } }} aria-label="词表类别" variant="scrollable" scrollButtons="auto" sx={{ px: 1, borderBottom: 1, borderColor: 'divider' }}>
      {CATEGORIES.map(item => <Tab key={item.key} value={item.key} label={item.label} disabled={saving} />)}
    </Tabs>
    <Box sx={{ p: 2 }}>
      <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 1.5 }}><Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>{current.description}</Typography>{scopedData && <Chip size="small" variant="outlined" label={`词表版本 ${revisions[category]}`} />}</Stack>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} sx={{ mb: 1.5 }}>
        <TextField size="small" label={`搜索${current.label}词条`} value={search} onChange={event => { setSearch(event.target.value); setPage(1) }} disabled={!data || saving} sx={{ flex: 1, minWidth: 0 }} />
        {isAdmin && <Button variant="contained" startIcon={<AddIcon />} onClick={() => openAction('add')} disabled={!ready || saving} sx={{ flexShrink: 0 }}>新增词条</Button>}
        {isAdmin && <Button variant="outlined" onClick={() => openAction('replace')} disabled={!ready || saving || !values.length} sx={{ flexShrink: 0 }}>替换词条</Button>}
      </Stack>
      {loadError && <Alert severity="error" action={<Button color="inherit" disabled={loading || saving} onClick={() => void load()}>重试加载</Button>} sx={{ mb: 1.5 }}>{loadError}{data && ' 当前仍显示上一次加载结果，请重试后再维护。'}</Alert>}
      {loading && <Stack direction="row" spacing={1} alignItems="center" sx={{ py: 2 }}><CircularProgress size={20} /><Typography variant="body2">正在加载词表…</Typography></Stack>}
      {scopedData && <>
        <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 1 }}>匹配 {filtered.length} 项 / 共 {values.length} 项</Typography>
        <Box component="ul" aria-label={`${current.label}词条列表`} sx={{ listStyle: 'none', p: 0, m: 0, border: 1, borderColor: 'divider', borderRadius: 1, maxHeight: 480, overflowY: 'auto' }}>
          {visible.map((value, index) => <Box component="li" key={value}>
            {index > 0 && <Divider />}
            <Stack direction="row" spacing={1} alignItems="center" sx={{ px: 1.5, py: 0.75, minWidth: 0 }}>
              <Typography variant="body2" sx={{ flex: 1, minWidth: 0, overflowWrap: 'anywhere' }}>{value}</Typography>
              {isAdmin && <Button size="small" color="error" aria-label={`删除词条 ${value}`} disabled={!ready || saving} onClick={() => openAction('delete', value)} sx={{ flexShrink: 0 }}>删除</Button>}
            </Stack>
          </Box>)}
          {!filtered.length && <Typography component="li" variant="body2" color="text.secondary" sx={{ p: 2 }}>{search.trim() ? '没有匹配词条，请调整搜索条件。' : '此类别暂无词条。'}</Typography>}
        </Box>
        {pageCount > 1 && <Pagination aria-label="词条分页" count={pageCount} page={Math.min(page, pageCount)} onChange={(_, next) => setPage(next)} disabled={saving} size="small" sx={{ mt: 1.5 }} />}
      </>}
    </Box>
    <Dialog open={!!dialog && draftScope.current === contextScope && inContext(contextScope)} onClose={closeDialog} disableEscapeKeyDown={saving} maxWidth="sm" fullWidth>
      <DialogTitle>{dialog === 'add' ? '新增词条' : dialog === 'delete' ? '删除词条' : preview ? '确认词表替换范围' : '替换词条'}</DialogTitle>
      <DialogContent dividers>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>{currentProject?.name} · {current.label} · 词表版本 {revisions[category]}</Typography>
        {formError && <Alert severity="error" sx={{ mb: 2 }}>{formError}</Alert>}
        {conflict && <Alert severity="warning" action={<Button color="inherit" disabled={loading || saving} onClick={() => void refreshConflict()}>刷新版本并保留输入</Button>} sx={{ mb: 2 }}>其他人已修改此类别。为防止覆盖，本次尚未保存；刷新后需重新核对。</Alert>}
        {loadError && dialog && <Alert severity="error" sx={{ mb: 2 }}>{loadError}</Alert>}
        {dialog === 'add' && <TextField autoFocus fullWidth label="词条名称" value={target} onChange={event => { setTarget(event.target.value); if (!conflict) setFormError('') }} disabled={saving || loading} helperText="只加入当前项目词表，不修改已保存日报。" />}
        {dialog === 'delete' && <><Typography variant="body1" fontWeight={700} sx={{ overflowWrap: 'anywhere', mb: 2 }}>{source}</Typography><Alert severity="warning">将此词条从当前项目词表移除。已保存日报中的原值和报告保持原样。</Alert></>}
        {dialog === 'replace' && !preview && <Stack spacing={2}>
          <TextField select fullWidth label="待替换词条" value={source} onChange={event => { setSource(event.target.value); if (!conflict) setFormError('') }} disabled={saving || loading}>{source && !values.includes(source) && <MenuItem value={source} disabled>{source}（已不在最新词表）</MenuItem>}{values.map(value => <MenuItem key={value} value={value}>{value}</MenuItem>)}</TextField>
          <TextField fullWidth label="目标词条" value={target} onChange={event => { setTarget(event.target.value); if (!conflict) setFormError('') }} disabled={saving || loading} helperText="可以使用已有词条；确认后会去重。" />
          <Typography variant="body2" color="text.secondary">下一步预览词表的变化，预览不会保存。</Typography>
        </Stack>}
        {dialog === 'replace' && preview && <Stack spacing={2}>
          <Box sx={{ p: 1.5, bgcolor: 'action.hover', overflowWrap: 'anywhere' }}><Typography variant="body2">从词表移除：<strong>{source.trim()}</strong></Typography><Typography variant="body2" sx={{ mt: 0.75 }}>词表保留或加入：<strong>{target.trim()}</strong></Typography></Box>
          <Alert severity="info">只修改当前项目的{current.label}词表；已保存日报和报告保持原样，不进行单位换算。</Alert>
          {values.includes(target.trim()) && <Typography variant="body2" color="text.secondary">目标词条已存在，确认后保留一项，不重复添加。</Typography>}
        </Stack>}
      </DialogContent>
      <DialogActions sx={{ flexWrap: 'wrap', gap: 0.5 }}>
        <Button disabled={saving} onClick={closeDialog}>取消</Button>
        {dialog === 'replace' && preview && <Button disabled={saving} onClick={() => setPreview(false)}>返回修改</Button>}
        {dialog === 'replace' && !preview ? <Button variant="contained" onClick={previewReplacement} disabled={saving || !ready || conflict || !values.includes(source.trim()) || !target.trim()}>预览替换</Button>
          : <Button variant="contained" color={dialog === 'delete' ? 'error' : 'primary'} disabled={saving || !ready || conflict || (dialog === 'add' && !target.trim()) || (dialog === 'delete' && !values.includes(source.trim()))} onClick={() => dialog && void saveValues(dialog)}>{saving ? '保存中…' : dialog === 'delete' ? '确认删除词条' : dialog === 'replace' ? '确认替换词条' : '保存词条'}</Button>}
      </DialogActions>
    </Dialog>
    <Dialog open={discardOpen && draftScope.current === contextScope && inContext(contextScope)} onClose={() => setDiscardOpen(false)} maxWidth="xs" fullWidth>
      <DialogTitle>词条输入尚未保存</DialogTitle>
      <DialogContent><Typography variant="body2">关闭后，本次新增或替换的输入将丢失。当前项目词表尚未因此修改。</Typography></DialogContent>
      <DialogActions><Button onClick={() => setDiscardOpen(false)}>继续编辑</Button><Button color="error" onClick={discardDraft}>放弃输入</Button></DialogActions>
    </Dialog>
  </Paper>
}
export default DictionaryPanel
