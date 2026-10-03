import React, { useEffect, useRef, useState } from 'react'
import { Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Stack, TextField, Typography } from '@mui/material'
import type { AttemptStatus, EffectMeasurement, EffectMeasurementInput, EffectStudy, TimeBasis, TimeField } from '../../api/effects'

const phaseLabels: Record<TimeField, string> = { active_minutes: '主动工作', wait_minutes: '被动等待', review_minutes: '人工复核', rework_minutes: '返工' }
const fields = Object.keys(phaseLabels) as TimeField[]
const blankTimes = () => Object.fromEntries(fields.map(field => [field, ''])) as Record<TimeField, string>
const inputName = (row: EffectMeasurement) => row.note?.match(/^\[输入资料\] (.+)$/m)?.[1] || '已保存的同一资料'
const nullText = (value: string) => value.trim() || null
export const attemptLabels: Record<AttemptStatus, string> = { completed: '已完成', refused: '拒答', failed: '失败', not_run: '未执行' }
interface Props {
  study: EffectStudy; records: EffectMeasurement[]; revision: EffectMeasurement | null; busy: boolean; initialPairId?: string
  onClose: () => void; onSave: (value: EffectMeasurementInput) => Promise<void>
}
const MeasurementDialog: React.FC<Props> = ({ study, records, revision, busy, initialPairId, onClose, onSave }) => {
  const [method, setMethod] = useState<'manual' | 'system'>(revision?.method || 'manual')
  const [status, setStatus] = useState<AttemptStatus>(revision?.attempt_status || 'completed')
  const [pairId, setPairId] = useState(revision?.pair_id || initialPairId || '')
  const [inputMode, setInputMode] = useState<'file' | 'existing'>(revision ? 'existing' : 'file')
  const [inputHash, setInputHash] = useState(revision?.input_sha256 || '')
  const [fileName, setFileName] = useState(revision ? inputName(revision) : '')
  const [fileBusy, setFileBusy] = useState(false)
  const [fallbackId, setFallbackId] = useState(revision?.fallback_for_id || '')
  const [times, setTimes] = useState<Record<TimeField, string>>(() => revision ? Object.fromEntries(fields.map(field => [field, revision[field] ?? ''])) as Record<TimeField, string> : blankTimes())
  const [basis, setBasis] = useState<Partial<Record<TimeField, TimeBasis>>>(revision?.time_basis || {})
  const [phase, setPhase] = useState<TimeField>('active_minutes')
  const [running, setRunning] = useState(false)
  const [tick, setTick] = useState(0)
  const [wallStart, setWallStart] = useState(revision?.wall_started_at || '')
  const [wallEnd, setWallEnd] = useState(revision?.wall_ended_at || '')
  const [cost, setCost] = useState(revision?.actual_cost ?? '')
  const [currency, setCurrency] = useState(revision?.currency || '')
  const [bill, setBill] = useState(revision?.bill_reference || '')
  const [note, setNote] = useState(revision?.note?.replace(/^\[输入资料\].*\n?/m, '') || '')
  const [error, setError] = useState('')
  const elapsed = useRef<Partial<Record<TimeField, number>>>({})
  const started = useRef(0)
  const mounted = useRef(true)
  const fileEpoch = useRef(0)
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; fileEpoch.current += 1 } }, [])
  useEffect(() => {
    if (!running) return
    const id = window.setInterval(() => setTick(value => value + 1), 250)
    return () => window.clearInterval(id)
  }, [running])
  const locked = busy || fileBusy
  const current = records.filter(row => row.current_revision)
  const inputs = current.filter((row, index, all) => all.findIndex(item => item.input_sha256 === row.input_sha256) === index)
  const pairs = Array.from(new Set(current.map(row => row.pair_id)))
  const unsuccessful = current.filter(row => row.method === 'system' && row.attempt_status !== 'completed')
  const liveMs = (elapsed.current[phase] || 0) + (running ? performance.now() - started.current : 0)
  void tick // Drives the visible monotonic clock; no network timing is recorded.
  const startClock = () => {
    if (locked || running) return
    // A new clock cannot add elapsed time to an unrelated manually entered duration.
    if (times[phase] && basis[phase]?.kind !== 'stopwatch') { setError('该阶段已有手填工时，请先清空后再启用计时，避免相加不同依据。'); return }
    if (times[phase] && elapsed.current[phase] === undefined) { setError('历史计时不能在当前设备续计；请清空该阶段后重新测量或保留原记录。'); return }
    setError(''); started.current = performance.now(); setRunning(true)
    if (!Object.keys(elapsed.current).length) setWallStart(new Date().toISOString())
    setWallEnd('')
  }
  const pauseClock = () => {
    if (!running) return
    const milliseconds = (elapsed.current[phase] || 0) + performance.now() - started.current
    elapsed.current[phase] = milliseconds
    setTimes(old => ({ ...old, [phase]: (milliseconds / 60000).toFixed(6) }))
    setBasis(old => ({ ...old, [phase]: { kind: 'stopwatch', reference: `本机分阶段计时：${phaseLabels[phase]}，累计${Math.round(milliseconds)}毫秒`, note: 'performance.now 单调计时，暂停间隔未计入；等待与人工工作分列。' } }))
    setWallEnd(new Date().toISOString()); setRunning(false)
  }
  const pickFile = async (file?: File) => {
    const epoch = ++fileEpoch.current
    setInputHash(''); setFileName(''); setError(''); setFileBusy(false)
    if (!file) { setFileBusy(false); return }
    if (file.size > 64 * 1024 * 1024) { setError('资料超过64MiB，请选择本次工作的共用资料文件。'); return }
    setFileBusy(true)
    try {
      const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer())
      if (!mounted.current || epoch !== fileEpoch.current) return
      setInputHash(Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, '0')).join('')); setFileName(file.name)
    } catch { if (mounted.current && epoch === fileEpoch.current) setError('本机摘要计算失败，请重新选择资料。') }
    finally { if (mounted.current && epoch === fileEpoch.current) setFileBusy(false) }
  }
  const changeInputMode = (value: 'file' | 'existing') => {
    fileEpoch.current += 1; setFileBusy(false); setInputMode(value); setInputHash(''); setFileName('')
  }
  const changeFallback = (id: string) => {
    setFallbackId(id)
    const row = current.find(item => item.id === id)
    if (row) { fileEpoch.current += 1; setFileBusy(false); setMethod('manual'); setPairId(row.pair_id); setInputMode('existing'); setInputHash(row.input_sha256); setFileName(inputName(row)) }
  }
  const choosePair = (id: string) => {
    setPairId(id); setError('')
    if (!id) return
    const rows = current.filter(row => row.pair_id === id)
    const hashes = new Set(rows.map(row => row.input_sha256))
    if (hashes.size === 1) {
      fileEpoch.current += 1; setFileBusy(false); setInputMode('existing'); setInputHash(rows[0].input_sha256); setFileName(inputName(rows[0]))
    } else if (hashes.size > 1) {
      setInputHash(''); setFileName(''); setError('现有配对包含不同资料摘要，请核对实际共用资料；不同输入不能构成有效对照。')
    }
  }
  const submit = async () => {
    if (running) { setError('请暂停计时并核对各阶段记录后再保存。'); return }
    if (!pairId.trim() || !/^[0-9a-f]{64}$/.test(inputHash)) { setError('请填写配对名称，并选择本机共用资料或已保存的同一资料。'); return }
    const measured = {} as Record<TimeField, string | null>
    const measuredBasis: Partial<Record<TimeField, TimeBasis>> = {}
    for (const field of fields) {
      const value = times[field].trim()
      measured[field] = value || null
      if (value && (!/^\d+(\.\d{1,6})?$/.test(value) || !Number.isFinite(Number(value)))) { setError(`${phaseLabels[field]}分钟须为非负实测数，最多6位小数；未知请留空。`); return }
      if (value && !basis[field]?.reference.trim()) { setError(`${phaseLabels[field]}需填写实测依据，实测0也需依据。`); return }
      if (value && basis[field]) measuredBasis[field] = basis[field]
    }
    if (cost && (!/^\d+(\.\d{1,6})?$/.test(cost) || !Number.isFinite(Number(cost)))) { setError('实际费用须为非负金额；没有实际账单金额请留空。'); return }
    if (currency && !/^[A-Z]{3}$/.test(currency.trim())) { setError('币种须为三位大写代码，例如USD或NGN；未知可空。'); return }
    if (!!wallStart !== !!wallEnd || (wallStart && (!Number.isFinite(Date.parse(wallStart)) || !Number.isFinite(Date.parse(wallEnd)) || Date.parse(wallEnd) < Date.parse(wallStart)))) { setError('墙钟起止须同时填写且结束不早于开始；仅供参考。'); return }
    setError('')
    try {
      await onSave({ expected_version: study.version, pair_id: pairId.trim(), input_sha256: inputHash, method, attempt_status: status,
        ...measured, time_basis: measuredBasis, wall_started_at: wallStart ? new Date(wallStart).toISOString() : null, wall_ended_at: wallEnd ? new Date(wallEnd).toISOString() : null,
        actual_cost: nullText(cost), currency: nullText(currency), bill_reference: nullText(bill), fallback_for_id: fallbackId || null,
        output_sha256: revision?.output_sha256 || null, note: nullText([fileName ? `[输入资料] ${fileName}` : '', note.trim()].filter(Boolean).join('\n')) })
    } catch (e) { setError(e instanceof Error ? e.message : '记录保存失败') }
  }
  return <Dialog open fullWidth maxWidth="md" onClose={busy ? undefined : onClose} PaperProps={{ sx: { m: { xs: 1, sm: 3 }, width: { xs: 'calc(100% - 16px)', sm: '100%' } } }}>
    <DialogTitle>{revision ? `追加修订 · 原版本 ${revision.revision}` : '记录一次实际尝试'}</DialogTitle>
    <DialogContent dividers><Stack spacing={2}>
      {error && <Alert severity="error">{error}</Alert>}
      <Typography variant="body2" color="text.secondary">操作人由当前登录身份记录。主动、复核、返工为人工工作；被动等待单列。空白表示未知，0必须有实测依据。</Typography>
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' }, gap: 2 }}>
        <TextField id="effect-method" label="完成方法" size="small" select value={method} disabled={locked || running || !!revision || !!fallbackId} onChange={e => setMethod(e.target.value as 'manual' | 'system')}><MenuItem value="manual">人工方法</MenuItem><MenuItem value="system">使用智眸工笔</MenuItem></TextField>
        <TextField id="effect-attempt-status" label="实际结果" size="small" select value={status} disabled={locked || running} onChange={e => setStatus(e.target.value as AttemptStatus)}>{Object.entries(attemptLabels).map(([value, label]) => <MenuItem key={value} value={value}>{label}</MenuItem>)}</TextField>
        {!!pairs.length && !revision && <TextField id="effect-pair-existing" label="沿用现有配对（可选）" size="small" select value={pairs.includes(pairId) ? pairId : ''} disabled={locked || running || !!fallbackId} onChange={e => choosePair(e.target.value)}><MenuItem value="">新建配对</MenuItem>{pairs.map(pair => <MenuItem key={pair} value={pair}>{pair}</MenuItem>)}</TextField>}
        <TextField label="配对名称" size="small" value={pairId} disabled={locked || running || !!revision || !!fallbackId} inputProps={{ maxLength: 80 }} onChange={e => setPairId(e.target.value)} helperText="同一资料的人工与系统尝试使用同一名称。" required />
      </Box>
      {!!unsuccessful.length && <TextField id="effect-fallback" label="失败后人工回退（可选）" size="small" select value={fallbackId} disabled={locked || running || !!revision} onChange={e => changeFallback(e.target.value)}><MenuItem value="">本次不是人工回退</MenuItem>{unsuccessful.map(row => <MenuItem key={row.id} value={row.id}>{row.pair_id} · 系统{attemptLabels[row.attempt_status]}</MenuItem>)}</TextField>}
      <TextField id="effect-input-mode" label="共用资料依据" size="small" select value={inputMode} disabled={locked || running || !!revision || !!fallbackId} onChange={e => changeInputMode(e.target.value as 'file' | 'existing')}><MenuItem value="file">选择本机资料计算摘要</MenuItem><MenuItem value="existing">沿用已经保存的同一资料</MenuItem></TextField>
      {inputMode === 'file' ? <Box><Button component="label" variant="outlined" size="small" disabled={locked || running}>选择共用资料<input hidden type="file" onChange={e => { void pickFile(e.target.files?.[0]); e.target.value = '' }} /></Button><Typography variant="caption" display="block" sx={{ mt: 0.5 }}>仅在本机计算摘要，不上传文件，单份最多64MiB。</Typography></Box> : <TextField id="effect-input-existing" label="已保存的资料" select size="small" value={inputHash} disabled={locked || running || !!revision || !!fallbackId} onChange={e => { const row = inputs.find(item => item.input_sha256 === e.target.value); setInputHash(row?.input_sha256 || ''); setFileName(row ? inputName(row) : '') }}><MenuItem value="">请选择</MenuItem>{inputs.map(row => <MenuItem key={row.input_sha256} value={row.input_sha256} sx={{ whiteSpace: 'normal', overflowWrap: 'anywhere' }}>{row.pair_id} · {inputName(row)} · {row.input_sha256.slice(0, 10)}</MenuItem>)}</TextField>}
      {(fileName || inputHash) && <Box sx={{ minWidth: 0 }}><Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>{fileName}</Typography><Typography variant="caption" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>SHA256：{inputHash}</Typography></Box>}
      {inputHash && current.some(row => row.pair_id === pairId.trim() && row.input_sha256 !== inputHash) && <Alert severity="warning">同名配对包含不同资料摘要，本条仍保留为实际尝试，但不能形成同输入有效对照。请核对资料与配对名称。</Alert>}
      <Box sx={{ p: 1.5, bgcolor: '#F4F7FB', border: '1px solid #DDE5EF', borderRadius: 1 }}>
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} alignItems={{ sm: 'center' }}>
          <TextField id="effect-clock-phase" label="本机计时阶段" size="small" select value={phase} disabled={locked || running} onChange={e => setPhase(e.target.value as TimeField)} sx={{ minWidth: 150 }}>{fields.map(field => <MenuItem key={field} value={field}>{phaseLabels[field]}</MenuItem>)}</TextField>
          <Typography aria-live="off" sx={{ fontVariantNumeric: 'tabular-nums' }}>{(liveMs / 1000).toFixed(1)} 秒{running ? ' · 计时中' : ' · 已暂停'}</Typography>
          <Button variant="contained" size="small" disabled={locked} onClick={running ? pauseClock : startClock}>{running ? '暂停当前阶段' : '开始当前阶段'}</Button>
        </Stack>
        <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>暂停后才保存该阶段；切换阶段分别测量。没有参与的阶段仍为未知，实测没有耗时才填写0并说明依据。</Typography>
      </Box>
      {fields.map(field => <Box key={field} sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '150px 150px 1fr' }, gap: 1 }}>
        <TextField label={`${phaseLabels[field]}（分钟）`} size="small" value={times[field]} disabled={locked || running} inputProps={{ inputMode: 'decimal' }} onChange={e => { setTimes(old => ({ ...old, [field]: e.target.value })); delete elapsed.current[field]; setBasis(old => ({ ...old, [field]: { kind: 'activity_log', reference: '' } })) }} helperText="未知留空；实测0保留" />
        <TextField id={`effect-basis-${field}`} label="实测方式" size="small" select value={basis[field]?.kind || 'activity_log'} disabled={locked || running || !times[field] || basis[field]?.kind === 'stopwatch'} onChange={e => setBasis(old => ({ ...old, [field]: { kind: e.target.value as TimeBasis['kind'], reference: old[field]?.reference || '' } }))}><MenuItem value="activity_log">实际操作记录</MenuItem><MenuItem value="timesheet">工时表</MenuItem><MenuItem value="stopwatch" disabled>本机计时</MenuItem></TextField>
        <TextField label={`${phaseLabels[field]}实测依据`} size="small" value={basis[field]?.reference || ''} disabled={locked || running || !times[field] || basis[field]?.kind === 'stopwatch'} inputProps={{ maxLength: 500 }} onChange={e => setBasis(old => ({ ...old, [field]: { kind: old[field]?.kind || 'activity_log', reference: e.target.value } }))} />
      </Box>)}
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' }, gap: 2 }}>
        <TextField label="墙钟开始（UTC参考）" type="datetime-local" size="small" value={wallStart ? new Date(wallStart).toISOString().slice(0, 16) : ''} disabled={locked || running} InputLabelProps={{ shrink: true }} onChange={e => setWallStart(e.target.value ? new Date(`${e.target.value}Z`).toISOString() : '')} helperText="仅起止参考，不替代实测工时；输入与显示均为UTC。" />
        <TextField label="墙钟结束（UTC参考）" type="datetime-local" size="small" value={wallEnd ? new Date(wallEnd).toISOString().slice(0, 16) : ''} disabled={locked || running} InputLabelProps={{ shrink: true }} onChange={e => setWallEnd(e.target.value ? new Date(`${e.target.value}Z`).toISOString() : '')} helperText="以UTC保存；可同时留空。" />
      </Box>
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 120px' }, gap: 2 }}>
        <TextField label="实际费用声明（未知留空）" size="small" value={cost} disabled={locked || running} inputProps={{ inputMode: 'decimal' }} onChange={e => setCost(e.target.value)} />
        <TextField label="账单币种" size="small" value={currency} disabled={locked || running} inputProps={{ maxLength: 3 }} onChange={e => setCurrency(e.target.value.toUpperCase())} />
      </Box>
      <TextField label="实际账单引用（可空）" size="small" value={bill} disabled={locked || running} inputProps={{ maxLength: 500 }} onChange={e => setBill(e.target.value)} helperText="当前为声明，未经费用附件核对；币种未知不默认人民币，不同币种不相加。" />
      <TextField label="实际操作与失败说明" size="small" multiline minRows={2} value={note} disabled={locked || running} inputProps={{ maxLength: 2500 }} onChange={e => setNote(e.target.value)} helperText="拒答、失败、未执行也需保留；回退人工工作另记。" />
      {revision && <Alert severity="info">本次会追加新版本；旧版本和原复核保留，新版本需重新独立复核。</Alert>}
    </Stack></DialogContent>
    <DialogActions><Button disabled={busy} onClick={onClose}>取消</Button><Button variant="contained" disabled={locked || running} onClick={submit}>{busy ? '保存中…' : revision ? '追加修订记录' : '保存实际尝试'}</Button></DialogActions>
  </Dialog>
}
export default MeasurementDialog
