/** AINarrativePanel — AI 归纳（本期综述 / 风险提示 / 下期计划建议）
 *
 * 项目经理真正花时间的是判断这一周干得怎么样、风险在哪、下周抓什么——这是模型的主场。
 * 去降级原则：无 Key / 调用失败时明确报错，绝不展示模板文本冒充 AI 输出。
 * 生成结果可人工修改；「下周计划建议」可一键写入下周计划栏（仍可再编辑）。
 */
import React, { useState, useEffect, useRef } from 'react'
import { Alert, Box, Button, Card, CardContent, Chip, CircularProgress, Typography } from '@mui/material'
import AutoAwesomeIcon from '@mui/icons-material/AutoAwesome'
import RefreshIcon from '@mui/icons-material/Refresh'
import PlaylistAddCheckIcon from '@mui/icons-material/PlaylistAddCheck'
import { reportsApi } from '../../api/reports'
import type { AINarrative } from '../../types'
import NarrativeClaimSources from './NarrativeClaimSources'
import { canApplyNarrative } from '../../utils/narrativeGrounding'
import { useClosureContext } from '../issue-warning/closureContext'
import { useAuth } from '../../hooks/useAuth'
import { reportAIRunApi } from '../../api/reportAIRuns'
import { checkedReportRun, readReportAttempt, writeReportAttempt, type ReportAIAttempt } from '../../utils/reportAIAttempt'

interface Props {
  reportId: string
  type: 'weekly' | 'monthly'
  narrative?: AINarrative | null
  sourceReturnTo?: string
  disabled?: boolean
  /** 把 AI 建议写入计划栏（父组件负责保存） */
  onApplyNextPlan?: (text: string) => void
  onApplySummary?: (text: string) => void
  onBusyChange?: (busy: boolean) => void
}

const AINarrativePanel: React.FC<Props> = ({ reportId, type, narrative, sourceReturnTo, disabled, onApplyNextPlan, onApplySummary, onBusyChange }) => {
  const { key, isCurrent } = useClosureContext()
  const { user } = useAuth()
  const scopeKey = `${user?.id}:${key}:${type}:${reportId}`
  const [riskExpanded, setRiskExpanded] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [attempt, setAttempt] = useState<ReportAIAttempt | null>(null)
  const [runMessage, setRunMessage] = useState('')
  const [stored, setStored] = useState<{ key: string; value: AINarrative | null }>({ key: scopeKey, value: narrative || null })
  const current = stored.key === scopeKey ? stored.value : null
  const setCurrent = (value: AINarrative | null) => setStored({ key: scopeKey, value })

  const scope = useRef(scopeKey)
  scope.current = scopeKey
  const running = useRef(false)
  const alive = useRef(false)
  const generation = useRef(0)
  const busyCallback = useRef(onBusyChange)
  busyCallback.current = onBusyChange
  useEffect(() => { setStored({ key: scopeKey, value: narrative || null }) }, [scopeKey, narrative])
  useEffect(() => {
    // StrictMode 会重放 setup / cleanup；每次 setup 都恢复当前作用域。
    alive.current = true
    scope.current = scopeKey
    running.current = false
    setLoading(false)
    setError(null)
    setRiskExpanded(false)
    setAttempt(user ? readReportAttempt(localStorage, user.id, type, reportId) : null)
    setRunMessage('')
    busyCallback.current?.(false)
    return () => {
      alive.current = false
      generation.current += 1
      running.current = false
      busyCallback.current?.(false)
    }
  }, [scopeKey])

  const periodLabel = type === 'weekly' ? '本周' : '本月'

  const handleGenerate = async (readBack = false) => {
    if (!user || disabled || running.current || !alive.current || !isCurrent(key)) return
    const requestScope = scope.current
    const epoch = ++generation.current
    const fresh = () => alive.current && requestScope === scope.current && epoch === generation.current && isCurrent(key)
    running.current = true
    busyCallback.current?.(true)
    setLoading(true)
    setError(null)
    try {
      let active = attempt
      if (!active || (active.terminal && !readBack)) {
        const report = (type === 'weekly' ? await reportsApi.getWeekly(reportId) : await reportsApi.getMonthly(reportId)).data
        if (!fresh()) return
        if (!report.project_id || report.id !== reportId) throw new Error('报告项目或标识不一致，AI请求未创建')
        active = { ownerId: user.id, body: { project_id: report.project_id, report_id: reportId, report_kind: type,
          expected_version: report.version, request_id: crypto.randomUUID() } }
        writeReportAttempt(localStorage, active) // durable key before any paid request
        setAttempt(active)
      }
      if (!active) throw new Error('AI请求尚未安全保存，仍可人工编辑')
      const started = Date.now()
      let run = checkedReportRun((active.runId ? await reportAIRunApi.get(active.runId) : await reportAIRunApi.create(active.body)).data, active)
      if (!fresh()) return
      active = { ...active, runId: run.id }
      writeReportAttempt(localStorage, active); setAttempt(active)
      while (run.state === 'queued' || run.state === 'running') {
        if (!fresh()) return
        setRunMessage(run.state === 'queued' ? 'AI请求已排队，仍可人工编辑正文' : 'AI正在处理，仍可人工编辑正文')
        if (Date.now() - started >= 8000) { setRunMessage('AI仍在处理，可回读同一运行；人工正文仍可保存或提交'); return }
        await new Promise(resolve => setTimeout(resolve, 400))
        if (!fresh()) return
        run = checkedReportRun((await reportAIRunApi.get(run.id)).data, active)
      }
      if (!fresh()) return
      active = { ...active, terminal: true }
      writeReportAttempt(localStorage, active); setAttempt(active)
      if (run.state === 'failed') throw new Error(`AI未完成（${run.error_code || '服务不可用'}）；旧AI与人工正文保留，可重新生成或继续人工办理`)
      const attached = await reportAIRunApi.attach(run.id, active.body.expected_version)
      if (fresh()) { setCurrent(attached.data.narrative); setRunMessage('AI建议已生成，正文仍由你选择采纳') }
    } catch (e: any) {
      if (fresh()) setError(e?.message || 'AI 综述生成失败')
    } finally {
      if (fresh()) { running.current = false; setLoading(false); busyCallback.current?.(false) }
    }
  }
  const canApply = !disabled && !loading && !error && canApplyNarrative(current, reportId) && isCurrent(key)
  const hasClaims = !!current?.claims?.length
  const sourceClaims = (section: 'summary' | 'risks' | 'next_plan') => current?.claims ? <NarrativeClaimSources key={`${scopeKey}:${current.grounding?.context_sha256 || ''}:${section}`} claims={current.claims} section={section} returnTo={sourceReturnTo} /> : null
  const apply = async (section: 'summary' | 'next_plan') => {
    if (!canApply || !current || running.current) return
    const requestScope = scope.current, originalHash = current.grounding?.context_sha256
    const epoch = ++generation.current
    const fresh = () => alive.current && requestScope === scope.current && epoch === generation.current && isCurrent(key)
    running.current = true; setLoading(true); setError(null); busyCallback.current?.(true)
    try {
      const res = type === 'weekly' ? await reportsApi.getWeekly(reportId) : await reportsApi.getMonthly(reportId)
      if (!fresh()) return
      const latest = res.data.ai_narrative
      setCurrent(latest || null)
      if (!canApplyNarrative(latest, reportId) || latest?.grounding?.context_sha256 !== originalHash) {
        setError('报告依据已变化，请核对最新建议后再采纳。'); return
      }
      if (section === 'summary') onApplySummary?.(latest!.summary)
      else onApplyNextPlan?.(latest!.next_plan)
    } catch (e: unknown) {
      if (fresh()) setError((e as { message?: string })?.message || '来源核对失败，建议未写入草稿。')
    } finally {
      if (fresh()) { running.current = false; setLoading(false); busyCallback.current?.(false) }
    }
  }

  return (
    <Card sx={{ bgcolor: '#FFFFFF', mb: 2, border: '1px solid #E3E8EF' }}>
      <CardContent>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1.5, flexWrap: 'wrap' }}>
          <Typography variant="subtitle1" sx={{ color: '#1F2933', fontWeight: 600 }}>
            AI 报告研判 · 事实与建议分开核对
          </Typography>
          {current?.model && (
            <Chip size="small" label={current.model} sx={{ bgcolor: '#E8F1F8', color: '#1565A0', height: 22, fontSize: 11 }} />
          )}
          <Box sx={{ flexGrow: 1 }} />
          <Button
            size="small"
            variant={current ? 'outlined' : 'contained'}
            startIcon={loading ? <CircularProgress size={14} color="inherit" /> : (current ? <RefreshIcon /> : <AutoAwesomeIcon />)}
            onClick={() => void handleGenerate()}
            disabled={disabled || loading}
          >
            {loading ? '正在处理…' : attempt && !attempt.terminal ? '回读AI请求' : current ? '重新生成' : `用 AI 写${periodLabel}综述`}
          </Button>
        </Box>
        {runMessage && <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 1 }}>{runMessage}</Typography>}
        {attempt?.runId && <Button size="small" disabled={disabled || loading} onClick={() => void handleGenerate(true)}>回读原运行</Button>}

        {error && (
          <Alert severity="warning" sx={{ mb: 1.5, fontSize: 13 }}>
            {error}
            <Typography variant="caption" sx={{ display: 'block', color: '#7A4B00' }}>
              建议未自动写入已确认事实。请按提示核对来源或重新生成。
            </Typography>
          </Alert>
        )}

        {!current && !error && (
          <Typography variant="body2" sx={{ color: '#5A6675' }}>
            量化事实沿用本报告的冻结依据，AI 提出风险和措施。对象、期间和数值分别可查，采用前由你判断。
          </Typography>
        )}

        {current && (
          <Box>
            {!canApplyNarrative(current, reportId) && <Alert severity="warning" sx={{ mb: 1.5 }}>此版本只供历史查看，数值口径或当前依据尚未核定，请重新生成后再采纳。{current.grounding?.stale_reasons?.length ? ` ${current.grounding.stale_reasons.join('；')}` : ''}</Alert>}
            {canApplyNarrative(current, reportId) && <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 1.5 }}>数量、单位和范围已与冻结依据绑定；AI 判断和措施仍需你核对。</Typography>}
            <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 0.5 }}><Typography variant="body2" sx={{ color: '#5A6675', fontWeight: 600 }}>{periodLabel}综述</Typography>{onApplySummary && <Button size="small" disabled={!canApply} onClick={() => void apply('summary')}>采纳到进展草稿</Button>}</Box>
            <Box sx={{ mb: 1.5 }}>{hasClaims ? sourceClaims('summary') : <Typography variant="body2" sx={{ color: '#1F2933', whiteSpace: 'pre-wrap' }}>{current.summary}</Typography>}</Box>

            {current.risks?.length > 0 && (
              <>
                <Typography variant="body2" sx={{ color: '#5A6675', fontWeight: 600, mb: 0.5 }}>
                  风险提示{current.risks.length > 5 ? `（前 5 条，共 ${current.risks.length} 条）` : ''}
                </Typography>
                {hasClaims ? <Box sx={{ mb: 1.5 }}>{sourceClaims('risks')}</Box> : <Box component="ol" sx={{ pl: 2.5, m: 0, mb: 1.5 }}>
                  {(riskExpanded ? current.risks : current.risks.slice(0, 5)).map((r, i) => (
                    <li key={i}>
                      <Typography variant="body2" sx={{ color: '#1F2933' }}>{r}</Typography>
                    </li>
                  ))}
                </Box>}
                {current.risks.length > 5 && (
                  <Button size="small" sx={{ mb: 1 }} onClick={() => setRiskExpanded((v) => !v)}>
                    {riskExpanded ? '收起风险清单' : `展开全部 ${current.risks.length} 条`}
                  </Button>
                )}
              </>
            )}

            {current.next_plan && (
              <>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 0.5 }}>
                  <Typography variant="body2" sx={{ color: '#5A6675', fontWeight: 600 }}>
                    {type === 'weekly' ? '下周' : '下月'}计划建议
                  </Typography>
                  {onApplyNextPlan && (
                    <Button
                      size="small"
                      startIcon={<PlaylistAddCheckIcon />}
                      onClick={() => void apply('next_plan')}
                      disabled={!canApply}
                    >
                      采纳到计划草稿
                    </Button>
                  )}
                </Box>
                {hasClaims ? sourceClaims('next_plan') : <Typography variant="body2" sx={{ color: '#1F2933', whiteSpace: 'pre-wrap' }}>{current.next_plan}</Typography>}
              </>
            )}

            <Typography variant="caption" sx={{ color: '#5A6675', display: 'block', mt: 1.5 }}>
              生成于 {current.generated_at?.replace('T', ' ').slice(0, 19)} · 依据本报告冻结目录 ·
              量化事实来自冻结依据，AI 解释和措施采用前请人工核对
            </Typography>
          </Box>
        )}
      </CardContent>
    </Card>
  )
}

export default AINarrativePanel
