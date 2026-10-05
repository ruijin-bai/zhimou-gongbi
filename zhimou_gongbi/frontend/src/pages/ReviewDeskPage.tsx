/**
 * ReviewDeskPage — 审核台（收件箱式复核）
 *
 * ## 为什么单独做一个页面，而不是继续用列表 + 勾选
 * 复核是**逐条判断**的工作：看影像、核对工程量、判断能不能进数据资产。
 * 列表页的形态（一行摘要 + 勾选框）逼着复核人在「列表」和「详情」之间反复跳转，
 * 每审一条都要点进去、看完、返回、再找下一条 —— 动作全耗在导航上。
 *
 * 收件箱形态解决这个问题：一次只呈现一条的**全部证据**，通过后自动顶上一条，
 * 复核人不需要回到列表。键盘也能操作（A 通过 / R 退回 / ←→ 切换）。
 *
 * ## 排序为什么按"卡点优先"
 * 证据不全的必须排在前面 —— 拖到最后的往往是这些，而它们恰恰是过不了门禁、
 * 进不了数据资产的。先把问题清掉，剩下的顺手通过。
 */
import ReviewAuditHints from '../components/siteloop/ReviewAuditHints'
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent,
  DialogTitle, IconButton, Paper, Stack, TextField, Typography,
} from '@mui/material'
import { useNavigate, useSearchParams } from 'react-router-dom'
import PageHeader from '../components/common/PageHeader'
import CheckCircleIcon from '@mui/icons-material/CheckCircle'
import UndoIcon from '@mui/icons-material/Undo'
import ChevronLeftIcon from '@mui/icons-material/ChevronLeft'
import ChevronRightIcon from '@mui/icons-material/ChevronRight'
import ImageNotSupportedOutlinedIcon from '@mui/icons-material/ImageNotSupportedOutlined'
import CloseIcon from '@mui/icons-material/Close'
import { dailyLogsApi } from '../api/dailyLogs'
import { getImageApiUrl, getImageObjectUrl } from '../api/images'
import { useProject } from '../store/ProjectContext'
import { useUIContext } from '../store/UIContext'
import { DAILY_LOG_SECTIONS } from '../utils/constants'
import { formatYuan } from '../utils/formatMoney'
import {
  clampIndex, indexAfterReload, nextIndexAfterRemoval, reviewActionBlockReason,
} from '../utils/reviewQueue'
import type { DailyLog, DailyLogDetail, PaginatedResponse } from '../types'

/** 等待时长短标签：复核队列要能回答"为什么这条排前面"（白总 §三） */
function _waitLabel(submittedAt: string): string {
  try {
    const ms = Date.now() - new Date(submittedAt).getTime()
    if (ms < 0) return '刚刚'
    const h = Math.floor(ms / 3600000)
    if (h < 1) return '刚提交'
    if (h < 24) return `${h}h`
    return `${Math.floor(h / 24)}d`
  } catch { return '—' }
}

/** 退回原因快选（与日报编辑器保持同一套说法，避免同一问题两种措辞） */
const RETURN_REASON_PRESETS = [
  '工程量与现场不符',
  '缺现场影像或影像不清晰',
  '完成情况描述不具体',
  '人员/机械数量有误',
  '工序或部位填写有误',
  '当日产值需核实',
]

const errText = (e: unknown, fallback: string): string => {
  const anyE = e as { response?: { data?: { message?: string } }; message?: string }
  return anyE?.response?.data?.message || anyE?.message || fallback
}

const shortDate = (iso: string | null | undefined): string => {
  if (!iso) return '—'
  const m = iso.match(/(\d{4})-(\d{2})-(\d{2})/)
  return m ? `${m[1]}-${m[2]}-${m[3]}` : iso
}

/** 结构化字段：产值与周月报汇总的数据源，复核时必须逐项可见 */
const STRUCTURED_FIELDS: { key: keyof DailyLog; label: string; suffix?: string; money?: boolean }[] = [
  { key: 'personnel_count', label: '现场人数', suffix: '人' },
  { key: 'machinery_count', label: '机械台数', suffix: '台' },
  { key: 'quantity_done', label: '完成工程量' },
  { key: 'completion_percent', label: '完成度', suffix: '%' },
  { key: 'daily_output_value', label: '当日产值', money: true },
]

const ReviewDeskPage: React.FC = () => {
  const navigate = useNavigate()
  const { currentProject, projectKey } = useProject()
  const { showSnackbar } = useUIContext()
  const projectId = currentProject?.id

  const [queue, setQueue] = useState<DailyLog[]>([])
  const [loadingQueue, setLoadingQueue] = useState(true)
  const [queueError, setQueueError] = useState('')
  const [searchParams] = useSearchParams()
  const focus = searchParams.get('focus')
  const [index, setIndex] = useState(0)
  const [detail, setDetail] = useState<DailyLogDetail | null>(null)
  const [loadingDetail, setLoadingDetail] = useState(false)
  const [detailReload, setDetailReload] = useState(0)
  const [busy, setBusy] = useState(false)
  const [thumbs, setThumbs] = useState<Record<string, string>>({})
  const [preview, setPreview] = useState<string>('')
  const [returnOpen, setReturnOpen] = useState(false)
  const [reason, setReason] = useState('')

  const current = queue[index] || null
  /** 当前条目 id：队列刷新时用它找回原来那一条，避免刷新把人换到别的日报 */
  const currentIdRef = useRef<string | null>(null)

  /* ---------------- 队列加载 ---------------- */
  const loadQueue = useCallback(async () => {
    if (!projectId) {
      setQueue([]); setLoadingQueue(false); return
    }
    setLoadingQueue(true)
    setQueueError('')
    try {
      const res = await dailyLogsApi.list({
        status: 'pending_review', sort: 'attention', project_id: projectId, page_size: 100,
      })
      const items = (res.data as PaginatedResponse<DailyLog>)?.items || []
      // 刷新后按 id 找回当前条：不能只夹取旧下标，否则队列变化会把人换到别的日报上
      setQueue(items)
      setDetailReload(value => value + 1)
      setIndex((i) => indexAfterReload(items.map((it) => it.id), currentIdRef.current, i))
    } catch (e) {
      setQueueError(errText(e, '待复核队列加载失败'))
      setQueue([])
    } finally {
      setLoadingQueue(false)
    }
  }, [projectId])

  useEffect(() => { loadQueue() }, [loadQueue, projectKey])

  useEffect(() => {
    if (!focus) return
    const focused = queue.findIndex(log => log.id === focus)
    if (focused >= 0) setIndex(focused)
  }, [focus, queue])

  /* ---------------- 当前条详情 ---------------- */
  // 用 loadToken 标记"当前展示的详情是哪一次请求的结果"，配合 alive 标志丢弃过期响应。
  const detailLoadToken = useRef(0)
  useEffect(() => {
    const token = ++detailLoadToken.current
    currentIdRef.current = current?.id || null
    if (!current) { setDetail(null); setLoadingDetail(false); return }
    setLoadingDetail(true)
    // 切换条目立即清空上一条详情：避免"详情加载中仍显示上一条内容"
    setDetail(null)
    let alive = true
    dailyLogsApi.getDetail(current.id)
      .then((res) => { if (alive && token === detailLoadToken.current) setDetail(res.data) })
      .catch(() => { if (alive && token === detailLoadToken.current) setDetail(null) })
      .finally(() => { if (alive && token === detailLoadToken.current) setLoadingDetail(false) })
    return () => { alive = false }
  }, [current?.id, detailReload])

  /* ---------------- 影像缩略图（鉴权图需换取 Blob URL） ---------------- */
  const detailImages = detail?.images || []
  const imagesKey = detailImages.map((i) => i.id).join(',')
  useEffect(() => {
    if (!detailImages.length) { setThumbs({}); return }
    let alive = true
    const created: string[] = []
    Promise.all(detailImages.map(async (img) => {
      try {
        const url = await getImageObjectUrl(getImageApiUrl(img.id, 'thumbnail'))
        created.push(url)
        return [img.id, url] as const
      } catch {
        return null
      }
    })).then((rows) => {
      if (!alive) return
      const map: Record<string, string> = {}
      rows.forEach((r) => { if (r) map[r[0]] = r[1] })
      setThumbs(map)
    })
    return () => {
      alive = false
      created.forEach((u) => URL.revokeObjectURL(u))
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [imagesKey])

  /* ---------------- 操作 ---------------- */
  /**
   * 动作可用性：详情没加载完（或加载失败）一律不许批准/退回。
   * 这是"切第二条后只审批第二条"的前端一侧保证：批准的永远是当前已展示完成的那一条。
   */
  const blockReason = reviewActionBlockReason({
    hasCurrent: !!current,
    loadingDetail,
    hasDetail: !!detail && detail.id === current?.id,
    busy,
    dialogOpen: returnOpen,
  })
  const canDecide = blockReason === null

  /** 处理完一条：从队列移除，index 保持在原位（后一条自然顶上）；到头则回退一格 */
  const removeCurrent = () => {
    setQueue((prev) => {
      const next = prev.filter((_, i) => i !== index)
      setIndex((i) => nextIndexAfterRemoval(i, next.length))
      return next
    })
  }

  const handleApprove = async () => {
    // 批准绑定"当前已加载完成的这一条"：每次都重新判定，不用旧闭包里的值
    if (!current || reviewActionBlockReason({ hasCurrent: true, loadingDetail, hasDetail: !!detail && detail.id === current?.id, busy })) return
    const targetId = current.id
    const targetVersion = detail?.version
    setBusy(true)
    try {
      await dailyLogsApi.approve(targetId, targetVersion)
      showSnackbar('日报已批准', 'success')
      removeCurrent()
    } catch (e) {
      showSnackbar(errText(e, '通过失败'), 'error')
      // 版本冲突说明这条在复核期间已被别人改过：重新拉队列与详情，不用旧内容继续批
      setDetail(null)
      setLoadingDetail(true)
      await loadQueue()
    } finally {
      setBusy(false)
    }
  }

  const handleReturn = async () => {
    if (!current || reviewActionBlockReason({ hasCurrent: true, loadingDetail, hasDetail: !!detail && detail.id === current.id, busy })) return
    const text = reason.trim()
    if (!text) { showSnackbar('请填写退回原因', 'warning'); return }
    const targetId = current.id
    const targetVersion = detail?.version
    setBusy(true)
    try {
      await dailyLogsApi.return(targetId, text, targetVersion)
      showSnackbar('已退回，技术员会看到退回说明', 'success')
      setReturnOpen(false)
      setReason('')
      removeCurrent()
    } catch (e) {
      showSnackbar(errText(e, '退回失败'), 'error')
      setDetail(null)
      setLoadingDetail(true)
      await loadQueue()
    } finally {
      setBusy(false)
    }
  }

  /* ---------------- 键盘快捷键 ---------------- */
  /**
   * 快捷键必须作用在"当前这一刻"的状态上。
   * 旧实现只依赖 [queue.length, returnOpen]，处理器闭包捕获的是注册时的 current/handleApprove，
   * 于是切到第二条后按 A 仍可能批到第一条。这里用 ref 保存最新状态与动作，监听只注册一次。
   */
  const shortcutStateRef = useRef({
    queueLength: 0,
    canDecide: false,
    returnOpen: false,
    approve: () => {},
    openReturn: () => {},
    move: (_delta: number) => {},
  })

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.isContentEditable)) return
      const s = shortcutStateRef.current
      if (s.returnOpen) return
      // 快捷键必须 preventDefault：否则按 R 打开退回对话框后，
      // 同一个按键的字符会落进对话框刚 autoFocus 的原因输入框（走查实测出现 "r；工程量与现场不符"）
      if (e.key === 'ArrowLeft') { e.preventDefault(); s.move(-1) }
      else if (e.key === 'ArrowRight') { e.preventDefault(); s.move(1) }
      else if (e.key === 'a' || e.key === 'A') { e.preventDefault(); if (s.canDecide) void s.approve() }
      else if (e.key === 'r' || e.key === 'R') { e.preventDefault(); if (s.canDecide) s.openReturn() }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  // 每次渲染后刷新快照：处理器读到的永远是本次渲染的状态与动作
  useEffect(() => {
    shortcutStateRef.current = {
      queueLength: queue.length,
      canDecide,
      returnOpen,
      approve: handleApprove,
      openReturn: () => { setReason(''); setReturnOpen(true) },
      move: (delta: number) => { if (!busy && !returnOpen) setIndex((i) => clampIndex(i + delta, queue.length)) },
    }
  })

  const missing = useMemo(() => current?.missing || [], [current])
  const textSections = useMemo(() => {
    if (!detail) return []
    return DAILY_LOG_SECTIONS
      .map((s) => ({ key: s.key, label: s.label, value: (detail as unknown as Record<string, unknown>)[s.key] }))
      .filter((s) => typeof s.value === 'string' && s.value.trim())
  }, [detail])

  /* ---------------- 渲染 ---------------- */
  if (loadingQueue) {
    return (
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, p: 4, color: '#5A6675' }}>
        <CircularProgress size={18} /> 正在加载待复核队列…
      </Box>
    )
  }

  if (queueError) {
    return (
      <Box sx={{ p: 2 }}>
        <Alert severity="error" action={<Button color="inherit" size="small" onClick={loadQueue}>重试</Button>}>
          {queueError}
        </Alert>
      </Box>
    )
  }

  if (queue.length === 0) {
    return <Box>
      <PageHeader title="证据复核" subtitle="对照施工事实与现场影像，逐条批准或退回" />
      <Paper variant="outlined" sx={{ p: 3 }}>
        <Stack direction="row" spacing={1.5} alignItems="flex-start">
          <CheckCircleIcon sx={{ fontSize: 26, color: '#2E7D5B' }} />
          <Box>
            <Typography variant="subtitle1" sx={{ fontWeight: 700 }}>待复核队列已清空</Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>当前没有待处理日报。新的施工日报提交后，可刷新查看。</Typography>
            <Stack direction="row" spacing={1} sx={{ mt: 2 }}><Button variant="outlined" onClick={loadQueue}>刷新队列</Button><Button onClick={() => navigate('/daily-logs')}>查看施工日报</Button></Stack>
          </Box>
        </Stack>
      </Paper>
    </Box>
  }

  return (
    <Box>
      <PageHeader title="证据复核" subtitle="对照施工事实与现场影像，逐条批准或退回" />
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: '240px minmax(0, 1fr)' }, gap: 2, alignItems: 'start' }}>
        <Paper variant="outlined" sx={{ overflow: 'hidden', position: { md: 'sticky' }, top: 16 }}>
          <Box sx={{ px: 1.5, py: 1.25, borderBottom: '1px solid #E2E8F0' }}>
            <Stack direction="row" justifyContent="space-between" alignItems="center" spacing={1}>
              <Typography variant="subtitle2" sx={{ fontWeight: 700 }}>待复核 · {queue.length} 条</Typography>
              <Typography variant="caption" color="text.secondary">{index + 1} / {queue.length}</Typography>
            </Stack>
            <Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>证据缺项优先</Typography>
            <Typography variant="caption" color="text.secondary" sx={{ display: { xs: 'none', md: 'block' }, mt: 0.5 }}>← → 切换 · A 批准 · R 退回</Typography>
          </Box>
          <Box sx={{ maxHeight: { xs: 168, md: 'calc(100vh - 280px)' }, overflowY: 'auto' }}>
            {queue.map((log, i) => {
              const gaps = log.missing?.length || 0
              const active = i === index
              return <Box key={log.id} component="button" type="button" data-testid={`review-queue-item-${log.id}`} disabled={busy || returnOpen} onClick={() => setIndex(i)}
                sx={{ width: '100%', textAlign: 'left', fontFamily: 'inherit', border: 0, px: 1.5, py: 1.25, cursor: 'pointer', borderBottom: '1px solid #EDF1F5', bgcolor: active ? '#EEF5FB' : '#FFFFFF', borderLeft: '3px solid', borderLeftColor: active ? '#1565A0' : 'transparent', '&:hover': { bgcolor: '#F4F8FC' } }}>
                <Stack direction="row" justifyContent="space-between" spacing={1}>
                  <Typography variant="caption" color="text.secondary">{shortDate(log.date)}</Typography>
                  {gaps > 0 && <Typography variant="caption" sx={{ color: '#B85E22' }}>缺 {gaps} 项</Typography>}
                </Stack>
                <Typography variant="body2" sx={{ fontWeight: active ? 700 : 500, color: active ? '#1565A0' : '#1F2933', mt: 0.5, display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden', lineHeight: 1.5 }}>{log.construction_part || log.workpoint_name || '未填写分项'}</Typography>
                <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.5 }}>
                  {log.quantity_done != null ? `${log.quantity_done} ${log.quantity_unit || ''}` : '工程量待补'} · 影像 {log.image_count ?? 0} 张
                  {log.submitted_at ? ` · ${_waitLabel(log.submitted_at)}` : ''}
                </Typography>
              </Box>
            })}
          </Box>
        </Paper>
        <Paper variant="outlined" sx={{ p: { xs: 2, md: 2.5 }, minWidth: 0 }}>
          {loadingDetail ? <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 1.5, py: 8, color: '#5A6675' }}><CircularProgress size={18} /> 加载日报内容…</Box>
            : !detail ? <Alert severity="warning" action={<Button onClick={() => { setDetail(null); setLoadingDetail(true); setDetailReload(value => value + 1) }}>重新加载</Button>}>日报内容加载失败，可能已被删除或网络异常。</Alert>
            : <>
              <Stack direction="row" alignItems="flex-start" justifyContent="space-between" spacing={2}>
                <Box sx={{ minWidth: 0 }}>
                  <Typography component="h2" sx={{ fontSize: 18, fontWeight: 700, lineHeight: 1.5 }}>{detail.construction_part || detail.workpoint_name || '未填写分项'}</Typography>
                  <Typography variant="body2" color="text.secondary" sx={{ mt: 0.75 }}>{shortDate(detail.date)}{detail.weather ? ` · ${detail.weather}` : ''} · 影像 {detail.images?.length || 0} 张</Typography>
                </Box>
                {detail.ai_generated && <Chip label="含 AI 辅助内容" size="small" variant="outlined" />}
              </Stack>
              {missing.length > 0 && <Alert severity="warning" sx={{ mt: 2 }}>还需补充：<b>{missing.join('、')}</b>。请退回并说明需要修改的内容。</Alert>}
              {detail.last_return && <Box sx={{ mt: 2, px: 1.5, py: 1.25, bgcolor: '#FFFBF3', borderLeft: '2px solid #D49528' }}>
                <Typography variant="caption" sx={{ fontWeight: 700, color: '#8A5A00' }}>重新提交 · 上次退回意见</Typography>
                <Typography variant="body2" sx={{ mt: 0.5, whiteSpace: 'pre-wrap' }}>{detail.last_return.reason}</Typography>
                <Typography variant="caption" color="text.secondary">{detail.last_return.operator_name || '退回人未记录'}{detail.last_return.returned_at ? ` · ${detail.last_return.returned_at.slice(0, 16).replace('T', ' ')}` : ''}</Typography>
              </Box>}
              <Box sx={{ mt: 2.5, pb: 2.5, borderBottom: '1px solid #E2E8F0' }}>
                <Stack direction="row" justifyContent="space-between" alignItems="center" spacing={1} sx={{ mb: 1.5, flexWrap: 'wrap', rowGap: 0.5 }}>
                  <Typography variant="subtitle2" sx={{ fontWeight: 700 }}>本次申报数量与投入</Typography>
                  <Typography variant="caption" sx={{ color: '#8A5A00' }}>待复核，尚未成为审核实绩</Typography>
                </Stack>
                <Box sx={{ display: 'grid', gap: 1, gridTemplateColumns: { xs: 'repeat(2, minmax(0, 1fr))', lg: 'repeat(5, minmax(0, 1fr))' } }}>
                  {STRUCTURED_FIELDS.map(f => {
                    const raw = (detail as unknown as Record<string, unknown>)[f.key]
                    const empty = raw === null || raw === undefined || raw === ''
                    const currency = (detail as unknown as { value_currency?: string | null }).value_currency
                    const shown = empty ? '—' : f.money ? (currency && currency !== 'CNY' ? `${currency} ${Number(raw).toLocaleString('zh-CN', { maximumFractionDigits: 2 })}` : formatYuan(Number(raw))) : f.key === 'quantity_done' ? `${raw} ${detail.quantity_unit || ''}` : `${raw} ${f.suffix || ''}`
                    return <Box key={String(f.key)} sx={{ p: 1.25, bgcolor: '#F5F8FB', borderLeft: empty ? '2px solid #D49528' : '2px solid transparent' }}>
                      <Typography variant="caption" color="text.secondary">{f.label}</Typography>
                      <Typography sx={{ fontSize: 16, fontWeight: 700, mt: 0.5, color: empty ? '#B85E22' : '#1F2933', overflowWrap: 'anywhere', fontVariantNumeric: 'tabular-nums' }}>{shown}</Typography>
                    </Box>
                  })}
                </Box>
              </Box>
              <ReviewAuditHints logId={detail.id} projectId={String(detail.project_id || '')} snapshot={(detail as unknown as { ai_draft_snapshot?: Record<string, unknown> | null }).ai_draft_snapshot} />
              <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', xl: 'minmax(0, 1.1fr) minmax(0, 1fr)' }, gap: 2.5, mt: 2.5 }}>
                <Box sx={{ minWidth: 0 }}>
                  <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 1.5 }}>施工事实</Typography>
                  <Stack spacing={1.5}>
                    {(['completion', 'process', 'issues'] as const).map(key => {
                      const section = textSections.find(item => item.key === key)
                      const label = DAILY_LOG_SECTIONS.find(item => item.key === key)?.label
                      return <Box key={key}>
                        <Typography variant="caption" color="text.secondary">{label}</Typography>
                        <Typography variant="body2" sx={{ mt: 0.25, lineHeight: 1.75, whiteSpace: 'pre-wrap', color: section ? '#1F2933' : '#8A5A00' }}>{section?.value as string || '未填写'}</Typography>
                      </Box>
                    })}
                  </Stack>
                  <Box component="details" sx={{ mt: 2, borderTop: '1px solid #E2E8F0', pt: 1.5, '& summary': { cursor: 'pointer', fontSize: 13, fontWeight: 600, color: '#5A6675' } }}>
                    <summary>人员、机械、材料与次日计划</summary>
                    <Stack spacing={1.5} sx={{ mt: 1.5 }}>{textSections.filter(section => !['weather', 'construction_part', 'completion', 'process', 'issues'].includes(section.key)).map(section => <Box key={section.key}><Typography variant="caption" color="text.secondary">{section.label}</Typography><Typography variant="body2" sx={{ mt: 0.25, whiteSpace: 'pre-wrap', lineHeight: 1.75 }}>{section.value as string}</Typography></Box>)}</Stack>
                  </Box>
                </Box>
                <Box sx={{ minWidth: 0 }}>
                  <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 1.5 }}>现场影像 · {detailImages.length} 张</Typography>
                  {detailImages.length === 0 ? <Alert severity="warning" icon={<ImageNotSupportedOutlinedIcon fontSize="inherit" />}>未绑定现场影像，请核实并要求补充。</Alert>
                    : <Box sx={{ display: 'grid', gap: 1, gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }}>{detailImages.map(img => <Box key={img.id} component="button" type="button" onClick={() => thumbs[img.id] && setPreview(thumbs[img.id])}
                      aria-label={`查看影像 ${img.original_filename || img.id}`} sx={{ position: 'relative', paddingTop: '75%', overflow: 'hidden', border: '1px solid #E2E8F0', bgcolor: '#F4F6F9', cursor: thumbs[img.id] ? 'zoom-in' : 'default' }}>
                      {thumbs[img.id] ? <Box component="img" src={thumbs[img.id]} alt={img.original_filename || '现场影像'} sx={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover' }} /> : <Box sx={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center' }}><CircularProgress size={14} /></Box>}
                    </Box>)}</Box>}
                  <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>点击放大，核对部位、工序与完成情况。影像辅助判断，数量仍需结合现场记录确认。</Typography>
                </Box>
              </Box>
            </>}
        </Paper>
      </Box>
      <Paper variant="outlined" sx={{ position: 'sticky', bottom: 0, zIndex: 5, mt: 2, p: 1.5, display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap', boxShadow: '0 -2px 8px rgba(16,24,40,0.06)' }}>
        <Box sx={{ flex: 1, minWidth: 180 }}>
          <Typography variant="caption" color="text.secondary">当前处理 · {index + 1} / {queue.length}</Typography>
          <Typography variant="body2" sx={{ fontWeight: 600 }}>{detail?.construction_part || current?.workpoint_name || '正在加载'}</Typography>
        </Box>
        <Stack direction="row" alignItems="center" spacing={0.5}>
          <IconButton aria-label="上一条待复核日报" size="small" disabled={index === 0 || busy || returnOpen} onClick={() => setIndex(i => clampIndex(i - 1, queue.length))}><ChevronLeftIcon /></IconButton>
          <IconButton aria-label="下一条待复核日报" size="small" disabled={index >= queue.length - 1 || busy || returnOpen} onClick={() => setIndex(i => clampIndex(i + 1, queue.length))}><ChevronRightIcon /></IconButton>
        </Stack>
        <Button variant="outlined" color="warning" startIcon={<UndoIcon />} disabled={!canDecide} onClick={() => { setReason(''); setReturnOpen(true) }}>退回修改</Button>
        <Button variant="contained" startIcon={<CheckCircleIcon />} disabled={!canDecide} onClick={handleApprove}>{busy ? '处理中…' : loadingDetail ? '内容加载中…' : '批准，下一条'}</Button>
      </Paper>
      {/* 退回原因对话框 */}
      <Dialog open={returnOpen} onClose={() => setReturnOpen(false)} maxWidth="sm" fullWidth>
        <DialogTitle sx={{ fontSize: 16, fontWeight: 700 }}>退回日报修改</DialogTitle>
        <DialogContent>
          <Typography sx={{ fontSize: 12.5, color: '#5A6675', mb: 1.5 }}>
            技术员会收到这条说明。点下方的常见原因可以快速填入。
          </Typography>
          <Stack direction="row" spacing={0.75} sx={{ flexWrap: 'wrap', rowGap: 0.75, mb: 2 }}>
            {RETURN_REASON_PRESETS.map((preset) => (
              <Chip
                key={preset}
                label={preset}
                size="small"
                onClick={() => setReason((cur) => {
                  const text = cur.trim()
                  if (!text) return preset
                  if (text.includes(preset)) return text
                  return `${text}；${preset}`
                })}
                sx={{ height: 24, fontSize: 11.5, cursor: 'pointer' }}
              />
            ))}
          </Stack>
          <TextField
            autoFocus
            fullWidth
            multiline
            rows={3}
            label="退回原因"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="请写清楚需要修改什么，技术员才知道怎么改"
          />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setReturnOpen(false)}>取消</Button>
          <Button
            variant="contained"
            color="warning"
            disabled={busy || loadingDetail || !detail || detail.id !== current?.id || !reason.trim()}
            onClick={handleReturn}
          >
            {busy ? '处理中…' : '确认退回'}
          </Button>
        </DialogActions>
      </Dialog>

      {/* 影像大图 */}
      <Dialog open={!!preview} onClose={() => setPreview('')} maxWidth="lg">
        <Box sx={{ position: 'relative' }}>
          <IconButton
            onClick={() => setPreview('')}
            sx={{ position: 'absolute', top: 8, right: 8, bgcolor: 'rgba(0,0,0,0.45)', color: '#fff', '&:hover': { bgcolor: 'rgba(0,0,0,0.65)' } }}
          >
            <CloseIcon />
          </IconButton>
          {preview && (
            <Box component="img" src={preview} alt="现场影像" sx={{ display: 'block', maxWidth: '88vw', maxHeight: '86vh' }} />
          )}
        </Box>
      </Dialog>
    </Box>
  )
}

export default ReviewDeskPage
