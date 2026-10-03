/**
 * AiObservationPanel —— AI 观察确认面板（T14）
 *
 * ## 为什么必须有这个界面
 * T11 把"AI 只能建议、要人工确认、确认前不得进入实绩"做成了服务端不变量，
 * 但如果没有界面，这些不变量就只是"后端会拒绝你"，而不是"现场能按规矩干活"。
 *
 * ## 三件在界面上必须做到的事
 * 1. **证据引用可见**：每个字段能看出它来自哪张图；没有证据的字段要显示"无证据引用"，
 *    而不是让人以为模型凭空写出来的。
 * 2. **"看不清"与"填 0"分开**：未识别出来的字段要能一键标为"无法判断"，
 *    绝不能默认填 0 —— 那是最常见的隐性造假路径。
 * 3. **失败与历史都可见**：识别失败要显示失败原因；同一张图的历史尝试可以展开看，
 *    不能被"最新一条"覆盖掉。
 */
import { useAuth } from '../../hooks/useAuth'
import React, { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Alert, Box, Button, Chip, CircularProgress, Collapse, Paper, Stack, TextField, Typography,
} from '@mui/material'
import { aiObservationsApi, type AiObservation, type FieldDecision } from '../../api/aiObservations'
import {
  OBSERVATION_FIELD_LABELS, OBSERVATION_FIELD_ORDER,
  OBSERVATION_STATUS_COLORS, OBSERVATION_STATUS_LABELS,
} from '../../utils/constants'

const errText = (e: unknown, fallback: string): string => {
  const anyE = e as { response?: { data?: { message?: string } }; message?: string }
  return anyE?.response?.data?.message || anyE?.message || fallback
}

const fieldLabel = (key: string): string => OBSERVATION_FIELD_LABELS[key] || key

/** 字段展示顺序：常用确认字段在前，其余按后端出现的顺序追加 */
function orderedFields(keys: string[]): string[] {
  const known = OBSERVATION_FIELD_ORDER.filter((key) => keys.includes(key))
  const rest = keys.filter((key) => !(OBSERVATION_FIELD_ORDER as readonly string[]).includes(key))
  return [...known, ...rest]
}

const AiObservationPanel: React.FC<{ imageId?: string | null; readOnly?: boolean }> = ({ imageId, readOnly = false }) => {
  const { canCreateRecords } = useAuth()
  const [observations, setObservations] = useState<AiObservation[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [expanded, setExpanded] = useState<string>('')
  const [drafts, setDrafts] = useState<Record<string, Record<string, string>>>({})
  const [unknowns, setUnknowns] = useState<Record<string, Record<string, boolean>>>({})
  const [busy, setBusy] = useState('')

  const load = useCallback(async () => {
    if (!imageId) { setObservations([]); return }
    setLoading(true)
    setError('')
    try {
      const res = await aiObservationsApi.byImage(imageId)
      setObservations(res.data || [])
    } catch (e) {
      setError(errText(e, 'AI 观察加载失败'))
      setObservations([])
    } finally {
      setLoading(false)
    }
  }, [imageId])

  useEffect(() => { load() }, [load])

  const latest = observations[0] || null
  const canConfirm = !readOnly && canCreateRecords && latest?.status === 'pending' && !latest?.is_referenced
  const history = useMemo(() => observations.slice(1), [observations])

  const setDraft = (obsId: string, key: string, value: string) =>
    setDrafts((cur) => ({ ...cur, [obsId]: { ...(cur[obsId] || {}), [key]: value } }))

  const toggleUnknown = (obsId: string, key: string) =>
    setUnknowns((cur) => ({ ...cur, [obsId]: { ...(cur[obsId] || {}), [key]: !(cur[obsId]?.[key]) } }))

  const confirm = async (observation: AiObservation) => {
    if (!canConfirm) return
    const draft = drafts[observation.id] || {}
    const unknown = unknowns[observation.id] || {}
    const decisions: FieldDecision[] = []
    for (const key of orderedFields(Object.keys(observation.fields))) {
      if (unknown[key]) {
        decisions.push({ field_key: key, unknown: true })
        continue
      }
      const value = draft[key] ?? String(observation.fields[key] ?? '')
      if (value.trim() === '') continue
      decisions.push({ field_key: key, confirmed_value: value })
    }
    // 允许补充 AI 没提过的字段（现场补充是常态）
    for (const [key, value] of Object.entries(draft)) {
      if (Object.prototype.hasOwnProperty.call(observation.fields, key)) continue
      if (!value.trim()) continue
      decisions.push({ field_key: key, confirmed_value: value })
    }
    if (decisions.length === 0) {
      setError('没有可确认的字段：请至少填写或标记一个字段')
      return
    }
    setBusy(observation.id)
    try {
      await aiObservationsApi.confirm(observation.id, decisions)
      setError('')
      await load()
    } catch (e) {
      setError(errText(e, '确认失败'))
    } finally {
      setBusy('')
    }
  }

  const reject = async (observation: AiObservation) => {
    if (!canConfirm) return
    const reason = (drafts[observation.id]?.__reject || '').trim()
    if (!reason) { setError('判定不可用必须写明原因'); return }
    setBusy(observation.id)
    try {
      await aiObservationsApi.reject(observation.id, reason)
      setError('')
      await load()
    } catch (e) {
      setError(errText(e, '标记失败'))
    } finally {
      setBusy('')
    }
  }

  if (!imageId) {
    return (
      <Alert severity="info" sx={{ py: 0.5 }}>
        选择一张影像后可查看它的 AI 观察与人工确认（含历史尝试与失败记录）。
      </Alert>
    )
  }

  if (loading) {
    return (
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, p: 3, color: '#5A6675' }}>
        <CircularProgress size={18} /> 正在加载 AI 观察…
      </Box>
    )
  }

  return (
    <Box>
      {error && <Alert severity="error" sx={{ mb: 1.5 }} onClose={() => setError('')}>{error}</Alert>}

      {!latest && (
        <Paper sx={{ p: 4, textAlign: 'center', color: '#5A6675', borderRadius: 2 }}>
          这张影像还没有 AI 观察记录（未识别或识别失败未留痕）
        </Paper>
      )}

      {latest && (
        <Paper sx={{ p: 2, borderRadius: 2, boxShadow: '0 1px 3px rgba(16,24,40,0.06)' }}>
          <Stack direction="row" alignItems="center" spacing={1} sx={{ flexWrap: 'wrap', rowGap: 0.5 }}>
            <Chip
              label={OBSERVATION_STATUS_LABELS[latest.status] || latest.status}
              size="small"
              sx={{
                height: 21, fontSize: 11.5, fontWeight: 700,
                bgcolor: `${OBSERVATION_STATUS_COLORS[latest.status]}16`,
                color: OBSERVATION_STATUS_COLORS[latest.status],
              }}
            />
            <Typography sx={{ fontSize: 11.5, color: '#9AA5B1' }}>
              第 {latest.attempt} 次尝试 · {latest.provider || '未知供应商'}/{latest.model_name || '未知模型'}
              {latest.prompt_version ? ` · 提示词 ${latest.prompt_version}` : ''}
              {latest.is_referenced ? ' · 已被正式记录引用（不可改）' : ''}
            </Typography>
          </Stack>

          {latest.status === 'failed' && (
            <Alert severity="error" sx={{ mt: 1.5 }}>
              识别失败：{latest.failure_reason || latest.failure_code || '未提供原因'}
              （失败已留痕，人工通路不受影响，可手工填写）
            </Alert>
          )}

          {latest.sufficiency && (
            <Alert severity="info" sx={{ mt: 1.5, py: 0.4, bgcolor: '#F2F7FC', color: '#0F5A99' }}>
              <Typography sx={{ fontSize: 12 }}>
                证据充分性建议：{latest.sufficiency.level || '未给出'}
                {latest.sufficiency.missing?.length ? ` · 缺 ${latest.sufficiency.missing.map(fieldLabel).join('、')}` : ''}
                {latest.sufficiency.note ? ` · ${latest.sufficiency.note}` : ''}（**仅为建议，需人工确认**）
              </Typography>
            </Alert>
          )}

          {latest.contradictions.length > 0 && (
            <Alert severity="warning" sx={{ mt: 1, py: 0.4 }}>
              {latest.contradictions.map((item, index) => (
                <Typography key={index} sx={{ fontSize: 12 }}>
                  · 矛盾提示：{item.note || item.kind || '未说明'}（仅为建议）
                </Typography>
              ))}
            </Alert>
          )}

          {/* 字段级确认：AI 值 / 证据引用 / 人工确认值 / 无法判断 */}
          <Box sx={{ mt: 2 }}>
            {orderedFields(Object.keys(latest.fields)).map((key) => {
              const citations = latest.field_citations[key] || []
              const confirmation = latest.confirmations[key]
              const unknown = unknowns[latest.id]?.[key] ?? false
              const value = drafts[latest.id]?.[key] ?? String(latest.fields[key] ?? '')
              return (
                <Box key={key} sx={{
                  p: 1.25, mb: 1, borderRadius: 1.5,
                  border: '1px solid #EDF1F5', bgcolor: confirmation ? '#F7FAFC' : '#FFFFFF',
                }}>
                  <Stack direction="row" alignItems="center" spacing={1} sx={{ flexWrap: 'wrap', rowGap: 0.5 }}>
                    <Typography sx={{ fontSize: 12, fontWeight: 700, color: '#1F2933' }}>
                      {fieldLabel(key)}
                    </Typography>
                    {citations.length === 0 ? (
                      <Chip
                        label="无证据引用"
                        size="small"
                        sx={{ height: 20, fontSize: 10.5, bgcolor: '#FDF2F1', color: '#C0392B' }}
                      />
                    ) : (
                      <Chip
                        label={`证据 ${citations.length} 张`}
                        size="small"
                        title={citations.join(', ')}
                        sx={{ height: 20, fontSize: 10.5, bgcolor: '#EAF2F9', color: '#1565A0' }}
                      />
                    )}
                    {confirmation?.is_modified && (
                      <Chip label="人工改过" size="small" sx={{ height: 20, fontSize: 10.5, bgcolor: '#FEF1E6', color: '#B85E22' }} />
                    )}
                    {confirmation?.unknown && (
                      <Chip label="已确认为无法判断" size="small" sx={{ height: 20, fontSize: 10.5, bgcolor: '#EEF2F6', color: '#5A6675' }} />
                    )}
                  </Stack>

                  <Stack direction="row" spacing={1} alignItems="center" sx={{ mt: 0.75, flexWrap: 'wrap', rowGap: 0.75 }}>
                    <Typography sx={{ fontSize: 12, color: '#7B8794', minWidth: 96 }}>
                      AI：{String(latest.fields[key] ?? '—')}
                    </Typography>
                    {readOnly ? <Typography variant="body2">人工确认：{confirmation?.unknown ? '无法判断' : confirmation?.confirmed_value ?? '未确认'}</Typography> : <><TextField
                      size="small"
                      placeholder="人工确认值"
                      value={unknown ? '' : value}
                      disabled={unknown || !canConfirm}
                      onChange={(e) => setDraft(latest.id, key, e.target.value)}
                      sx={{ minWidth: 200 }}
                    />
                    <Button
                      size="small"
                      variant={unknown ? 'contained' : 'outlined'}
                      disabled={!canConfirm}
                      onClick={() => toggleUnknown(latest.id, key)}
                    >
                      {unknown ? '已标为无法判断' : '标为无法判断'}
                    </Button></>}
                  </Stack>
                  {unknown && (
                    <Typography sx={{ fontSize: 11, color: '#B85E22', mt: 0.5 }}>
                      无法判断不会被当成 0；该字段不会进入实绩统计。
                    </Typography>
                  )}
                </Box>
              )
            })}
          </Box>

          {!readOnly && latest.status !== 'failed' && latest.status !== 'rejected' && (
            <>
              <TextField
                size="small"
                fullWidth
                placeholder="判定不可用的原因（点右侧按钮前需填写）"
                value={drafts[latest.id]?.__reject || ''}
                onChange={(e) => setDraft(latest.id, '__reject', e.target.value)}
                sx={{ mt: 1 }}
              />
              <Stack direction="row" spacing={1} sx={{ mt: 1.25, flexWrap: 'wrap', rowGap: 1 }}>
                <Button
                  variant="contained"
                  size="small"
                  disabled={busy === latest.id || !canConfirm}
                  onClick={() => confirm(latest)}
                >
                  {busy === latest.id ? '提交中…' : '确认所填字段'}
                </Button>
                <Button
                  variant="outlined"
                  color="warning"
                  size="small"
                  disabled={busy === latest.id || !canConfirm}
                  onClick={() => reject(latest)}
                >
                  判定该识别不可用
                </Button>
              </Stack>
            </>
          )}
        </Paper>
      )}

      {history.length > 0 && (
        <Box sx={{ mt: 2 }}>
          <Button size="small" onClick={() => setExpanded((cur) => (cur ? '' : 'history'))}>
            {expanded ? '收起历史尝试' : `查看历史尝试（${history.length}）`}
          </Button>
          <Collapse in={!!expanded}>
            <Stack spacing={1} sx={{ mt: 1 }}>
              {history.map((item) => (
                <Paper key={item.id} sx={{ p: 1.5, borderRadius: 1.5, bgcolor: '#F8FAFC' }}>
                  <Typography sx={{ fontSize: 12, color: '#5A6675' }}>
                    第 {item.attempt} 次 · {OBSERVATION_STATUS_LABELS[item.status] || item.status} ·{' '}
                    {item.created_at?.slice(0, 19).replace('T', ' ') || '—'}
                    {item.failure_reason ? ` · ${item.failure_reason}` : ''}
                  </Typography>
                  <Typography sx={{ fontSize: 11.5, color: '#7B8794', mt: 0.25 }}>
                    字段：{Object.keys(item.fields).map(fieldLabel).join('、') || '无'}
                  </Typography>
                </Paper>
              ))}
            </Stack>
          </Collapse>
        </Box>
      )}
    </Box>
  )
}

export default AiObservationPanel
