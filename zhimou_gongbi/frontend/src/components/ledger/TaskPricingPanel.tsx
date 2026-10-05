/** Explicit management pricing; shares and missing values stay distinct. */
import React, { useEffect, useRef, useState } from 'react'
import { Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, MenuItem, Stack, TextField, Typography } from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { factLedgerApi, type ConstructionTask, type PriceComponent, type PriceVersion, type PriceVersionInput } from '../../api/factLedger'

const emptyPart = (unit: string | null): PriceComponent => ({ boq_code: '', source_ref: '', source_version: '', unit: unit || '', share: null, rate: null, currency: null })
const errorText = (e: unknown) => (e as { response?: { data?: { message?: string } }; message?: string }).response?.data?.message || (e as Error).message || '量价版本读取失败'

const TaskPricingPanel: React.FC<{ task: ConstructionTask; validScope: boolean; onConfigured: (exists: boolean) => void; onChanged: () => void }> = ({ task, validScope, onConfigured, onChanged }) => {
  const [versions, setVersions] = useState<PriceVersion[]>([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [start, setStart] = useState('')
  const [end, setEnd] = useState('')
  const [supersedes, setSupersedes] = useState('')
  const [note, setNote] = useState('')
  const [parts, setParts] = useState<PriceComponent[]>([emptyPart(task.unit)])
  const alive = useRef(false)
  const scope = useRef(validScope)
  scope.current = validScope
  const pending = useRef<PriceVersionInput | null>(null)
  const busyRef = useRef(false)
  useEffect(() => {
    alive.current = true
    let cancelled = false
    setLoading(true)
    factLedgerApi.priceVersions(task.id).then(res => {
      if (cancelled || !scope.current) return
      if (res.data.items.some(v => v.work_task_id !== task.id)) throw new Error('价格版本与当前任务不一致')
      setVersions(res.data.items); onConfigured(res.data.items.length > 0)
    }).catch(e => { if (!cancelled && scope.current) setError(errorText(e)) })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true; alive.current = false }
  }, [task.id])
  const editPart = (index: number, field: keyof PriceComponent, value: string) => {
    pending.current = null
    setParts(rows => rows.map((row, i) => i === index ? { ...row, [field]: value.trim() ? value : null } : row))
  }
  const replace = (id: string) => {
    pending.current = null; setSupersedes(id)
    const version = versions.find(v => v.id === id)
    if (version) {
      setStart(version.effective_from); setEnd(version.effective_to || '')
      setParts(version.basis.components.map(c => ({ boq_code: c.boq_code, source_ref: c.source_ref, source_version: c.source_version,
        unit: c.unit, share: c.share, rate: c.rate, currency: c.currency, source_mapping_id: c.source_mapping_id })))
    }
  }
  const save = async () => {
    if (!validScope || busyRef.current || loading) return
    setError(''); setNotice('')
    if (!start || !note.trim() || !task.unit) { setError('请填写价格起始日和依据说明，并先配置任务单位'); return }
    if (end && end < start) { setError('结束日不得早于起始日'); return }
    for (const row of parts) {
      if (![row.boq_code, row.source_ref, row.source_version, row.unit].every(v => !!v?.trim())) { setError('每项构成须填写清单编码、来源、版本及单位'); return }
      for (const field of ['share', 'rate'] as const) {
        if (row[field] !== null && !/^\d*\.?\d{1,6}$|^\d+$/.test(row[field]!)) { setError('份额和单价须为不超过6位小数的非负数；未知请留空'); return }
      }
      if (row.currency && !/^[A-Z]{3}$/.test(row.currency)) { setError('币种请填写三字母大写代码'); return }
    }
    // Preserve the exact body/key after an uncertain response; server checks request digest.
    const body = pending.current || { request_id: crypto.randomUUID(), effective_from: start, effective_to: end || null,
      supersedes_id: supersedes || null, note: note.trim(), components: parts }
    pending.current = body; busyRef.current = true; setBusy(true)
    try {
      const res = await factLedgerApi.createPriceVersion(task.id, body)
      if (!alive.current || !scope.current) return
      if (res.data.work_task_id !== task.id) throw new Error('保存结果与当前任务不一致')
      const read = await factLedgerApi.priceVersions(task.id)
      if (!alive.current || !scope.current) return
      setVersions(read.data.items); onConfigured(true); onChanged(); pending.current = null; setSupersedes('')
      setNotice(res.data.effective_unit_price === null ? '价格缺口版本已保存，工程量可继续复核，完整产值保持未知。' : `价格版本 ${res.data.version_number} 已保存，有效单价 ${res.data.effective_unit_price} ${res.data.currency}。既有实绩保留原价格。`)
    } catch (e) { if (alive.current && scope.current) setError(`${errorText(e)}；可按原输入重试保存，改动输入后会使用新请求。`) }
    finally { busyRef.current = false; if (alive.current) setBusy(false) }
  }
  const disabled = busy || loading || !validScope
  return <Accordion defaultExpanded={versions.length > 0} disableGutters sx={{ border: '1px solid #E2E8F0', boxShadow: 'none' }}>
    <AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="subtitle2">量价版本 · {loading ? '读取中' : `${versions.length} 个版本`}</Typography></AccordionSummary>
    <AccordionDetails>
      {error && <Alert severity="error" sx={{ mb: 1 }}>{error}</Alert>}
      {notice && <Alert severity="success" sx={{ mb: 1 }}>{notice}</Alert>}
      <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>清单构成采用互斥份额，合计1时可完整计价。同维度单位使用精确换算；缺价或份额不完整保留未知。</Typography>
      {versions.map(v => <Box key={v.id} sx={{ borderBottom: '1px solid #E2E8F0', py: 1 }}>
        <Typography variant="body2">版本 {v.version_number} · {v.effective_from} 至 {v.effective_to || '持续有效'} · {v.superseded_at ? '已修订，保留历史' : '当前有效'} · 单价 {v.effective_unit_price ?? '未知'} {v.currency || ''}</Typography>
        <Typography variant="caption" color="text.secondary">{v.note} · 确认 {v.confirmed_at} · 确认人 {v.confirmed_by}</Typography>
        {v.gaps.length > 0 && <Typography variant="body2" color="text.secondary">构成不完整：份额合计 {v.basis.share_total}；缺项 {v.gaps.join('、')}</Typography>}
        {v.basis.components.map((c, i) => <Typography key={i} variant="body2">{c.boq_code} · {c.source_ref} · 来源版本 {c.source_version} · 份额 {c.share ?? '未知'} · 单价 {c.rate ?? '未知'} {c.currency || ''}/{c.unit}</Typography>)}
      </Box>)}
      <Stack spacing={1.5} sx={{ mt: 2 }}>
        <TextField select label="保存方式" value={supersedes} onChange={e => replace(e.target.value)} disabled={disabled}>
          <MenuItem value="">新增独立价格期间</MenuItem>{versions.filter(v => !v.superseded_at).map(v => <MenuItem key={v.id} value={v.id}>修订版本 {v.version_number} 的完整期间</MenuItem>)}
        </TextField>
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5}>
          <TextField fullWidth label="价格起始日" type="date" value={start} onChange={e => { pending.current = null; setStart(e.target.value) }} InputLabelProps={{ shrink: true }} disabled={disabled || !!supersedes} />
          <TextField fullWidth label="价格结束日（可留空）" type="date" value={end} onChange={e => { pending.current = null; setEnd(e.target.value) }} InputLabelProps={{ shrink: true }} disabled={disabled || !!supersedes} />
        </Stack>
        {parts.map((row, index) => <Box key={index} sx={{ border: '1px solid #E2E8F0', p: 1.5 }}>
          <Typography variant="subtitle2" sx={{ mb: 1 }}>构成 {index + 1}</Typography>
          <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' }, gap: 1.5 }}>
            <TextField label="清单编码" value={row.boq_code || ''} onChange={e => editPart(index, 'boq_code', e.target.value)} disabled={disabled} />
            <TextField label="清单来源（文件/单元格/认价单）" value={row.source_ref || ''} onChange={e => editPart(index, 'source_ref', e.target.value)} disabled={disabled} />
            <TextField label="来源版本" value={row.source_version || ''} onChange={e => editPart(index, 'source_version', e.target.value)} disabled={disabled} />
            <TextField label="清单计量单位" value={row.unit || ''} onChange={e => editPart(index, 'unit', e.target.value)} disabled={disabled} />
            <TextField label="互斥份额（0至1，未知留空）" value={row.share ?? ''} onChange={e => editPart(index, 'share', e.target.value)} disabled={disabled} inputProps={{ inputMode: 'decimal' }} />
            <TextField label="构成单价（未知留空）" value={row.rate ?? ''} onChange={e => editPart(index, 'rate', e.target.value)} disabled={disabled} inputProps={{ inputMode: 'decimal' }} />
            <TextField label="构成币种（不默认）" value={row.currency || ''} onChange={e => editPart(index, 'currency', e.target.value.toUpperCase())} disabled={disabled} />
          </Box>
          {parts.length > 1 && <Button size="small" disabled={disabled} onClick={() => { pending.current = null; setParts(rows => rows.filter((_, i) => i !== index)) }}>删除该构成</Button>}
        </Box>)}
        <Button disabled={disabled || parts.length >= 50} onClick={() => { pending.current = null; setParts(rows => [...rows, emptyPart(task.unit)]) }}>添加价格构成</Button>
        <TextField label="本次价格依据与确认说明" value={note} onChange={e => { pending.current = null; setNote(e.target.value) }} disabled={disabled} multiline minRows={2} />
        <Button variant="contained" disabled={disabled || !task.unit} onClick={save}>{busy ? '保存中…' : '确认保存量价版本'}</Button>
      </Stack>
    </AccordionDetails>
  </Accordion>
}
export default TaskPricingPanel
