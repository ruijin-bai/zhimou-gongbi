/** 原始影像、工程用途与人工确认在同一上下文中呈现。 */
import React, { useEffect, useState } from 'react'
import { Alert, Box, Button, Chip, Divider, Drawer, IconButton, Stack, Typography } from '@mui/material'
import CloseIcon from '@mui/icons-material/Close'
import VisibilityIcon from '@mui/icons-material/Visibility'
import LockIcon from '@mui/icons-material/Lock'
import { useNavigate } from 'react-router-dom'
import type { ImageDetail, SiteImage } from '../../types'
import { useAuth } from '../../hooks/useAuth'
import { getImageApiUrl, getImageObjectUrl, imagesApi } from '../../api/images'
import AuthImage from './AuthImage'
import AiObservationPanel from '../ai/AiObservationPanel'
import { CAPTURE_METHOD_LABELS, RECOGNITION_SOURCE_LABELS, RECOGNITION_STATUS_LABELS } from '../../utils/constants'
import { formatDateTime } from '../../utils/dateUtils'
import { formatConfidenceWithCaveat } from '../../utils/confidence'
import { useUIContext } from '../../store/UIContext'
import { imageFailure } from '../../utils/imageAvailability'

export interface ImageSourceContext { entryId: string; from: string; sourceLogId: string | null; sourceRevision: number | null; asOf: string; factCutoff: string }
interface Props { open: boolean; image: ImageDetail | null; onClose: () => void; sourceContext?: ImageSourceContext; returnTo?: string; onObserve?: () => void; previousImage?: SiteImage; nextImage?: SiteImage; onNavigateImage?: (image: SiteImage) => void }
const STATUS_LABEL: Record<string, string> = { draft: '草稿', pending_review: '待复核', submitted: '已批准', returned: '已退回' }

const ImageDrawer: React.FC<Props> = ({ open, image, onClose, sourceContext, returnTo, onObserve, previousImage, nextImage, onNavigateImage }) => {
  const navigate = useNavigate()
  const { canCreateRecords } = useAuth()
  const { requestNavigation } = useUIContext()
  const [relatedLogs, setRelatedLogs] = useState<{ id: string; date: string; status: string }[]>([])
  const [referenceError, setReferenceError] = useState(false)
  const [referencesLoading, setReferencesLoading] = useState(true)
  const [originalError, setOriginalError] = useState('')
  const [reload, setReload] = useState(0)
  const [imageReload, setImageReload] = useState(0)
  useEffect(() => {
    setRelatedLogs([]); setReferenceError(false); setOriginalError(''); setReferencesLoading(true)
    if (!open || !image) return
    let alive = true
    imagesApi.relatedLogs(image.id).then(res => { if (alive) setRelatedLogs(res.data || []) }).catch(() => { if (alive) setReferenceError(true) }).finally(() => { if (alive) setReferencesLoading(false) })
    return () => { alive = false }
  }, [open, image?.id, reload])

  const lockLevel = relatedLogs.reduce<string | null>((level, log) => log.status === 'submitted' ? 'submitted' : log.status === 'pending_review' && level !== 'submitted' ? 'pending_review' : level, null)
  const handleViewOriginal = async () => {
    if (!image) return
    setOriginalError('')
    try {
      const url = await getImageObjectUrl(getImageApiUrl(image.id, 'file'))
      const opened = window.open(url, '_blank')
      if (opened) setTimeout(() => URL.revokeObjectURL(url), 60000)
      else { URL.revokeObjectURL(url); setOriginalError('浏览器未能打开原图，请允许本页弹窗后重试。') }
    } catch (error) { setOriginalError(imageFailure(error).message) }
  }
  if (!image) return null
  const isVideo = /\.(mp4|mov)$/i.test(image.original_filename || '') || ['mp4', 'mov'].includes((image.file_type || '').toLowerCase())
  const rec = image.recognition_result
  const metadata = [
    ['拍摄时间', image.capture_time ? formatDateTime(image.capture_time) : '未知，请结合现场记录核对'],
    ['上传时间', formatDateTime(image.created_at)],
    ['上传人', image.uploader_name || '未记录'],
    ['采集方式', CAPTURE_METHOD_LABELS[image.capture_method] || image.capture_method],
    ['文件大小', image.file_size || '未记录'],
  ]
  return <Drawer anchor="right" open={open} onClose={onClose} sx={{ zIndex: sourceContext ? theme => theme.zIndex.modal + 1 : undefined, '& .MuiDrawer-paper': { width: { xs: '100%', md: 'min(1080px, 94vw)' }, bgcolor: '#FFFFFF' } }}>
    <Box sx={{ px: { xs: 2, md: 2.5 }, py: 1.75, display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 2, borderBottom: '1px solid #E2E8F0' }}>
      <Box sx={{ minWidth: 0 }}><Typography component="h2" sx={{ fontSize: 19, fontWeight: 700 }}>影像详情</Typography><Typography variant="body2" color="text.secondary" sx={{ mt: 0.5, overflowWrap: 'anywhere' }}>{image.original_filename || '未命名影像'}</Typography></Box>
      {sourceContext ? <Button sx={{ flexShrink: 0 }} onClick={onClose}>返回实绩核对</Button> : <IconButton aria-label="关闭影像详情" onClick={onClose}><CloseIcon /></IconButton>}
    </Box>
    {!sourceContext && onNavigateImage && <Stack direction="row" spacing={1} alignItems="center" sx={{ px: 2.5, py: 1, borderBottom: '1px solid #E2E8F0' }}><Typography variant="caption" sx={{ flex: 1 }}>浏览当前页影像</Typography><Button size="small" disabled={!previousImage} onClick={() => previousImage && requestNavigation(() => onNavigateImage(previousImage))}>上一张</Button><Button size="small" disabled={!nextImage} onClick={() => nextImage && requestNavigation(() => onNavigateImage(nextImage))}>下一张</Button></Stack>}
    {sourceContext && <Alert severity="info" sx={{ mx: 2, mt: 2, overflowWrap: 'anywhere' }}>发布引用回查 · 施工日期截至 {sourceContext.asOf || '不限'} · 入账截至 {sourceContext.factCutoff ? `${sourceContext.factCutoff} UTC` : '不限'}。账本 {sourceContext.entryId} 冻结的是影像标识；此处显示当前可访问文件及当前AI观察，不证明文件内容与发布时完全相同。本入口只读。</Alert>}
    <Box sx={{ p: { xs: 2, md: 2.5 }, display: 'grid', gridTemplateColumns: { xs: '1fr', md: 'minmax(0, 1.25fr) minmax(300px, 1fr)' }, gap: 2.5, alignItems: 'start' }}>
      <Box sx={{ minWidth: 0, position: { md: 'sticky' }, top: 20 }}>
        <Box sx={{ width: '100%', height: { xs: '42vh', md: 'min(65vh, 650px)' }, minHeight: 240, bgcolor: '#F2F5F8', border: '1px solid #E2E8F0', overflow: 'hidden' }}>
          <AuthImage key={`${image.id}:${imageReload}`} imageId={image.id} kind="file" media={isVideo ? 'video' : 'image'} alt={image.original_filename || '原始现场影像'} style={{ width: '100%', height: '100%', objectFit: 'contain' }} errorFallback={failure => <Alert severity="warning" action={<Button sx={{ whiteSpace: 'nowrap' }} onClick={() => setImageReload(x => x + 1)}>重读文件</Button>}>{failure.message}。{sourceContext && '引用文件加载失败；'}影像标识存在不代表原件可访问，未展示替代图片。请核对存储或联系资料管理员，工程归属与日报引用仍可查看。</Alert>} />
        </Box>
        <Stack direction="row" justifyContent="space-between" alignItems="center" spacing={1} sx={{ mt: 1.25 }}><Typography variant="caption" color="text.secondary">原始现场影像</Typography><Button size="small" startIcon={<VisibilityIcon />} onClick={handleViewOriginal}>查看原图</Button></Stack>
        {originalError && <Alert severity="warning" sx={{ mt: 1 }}>{originalError}</Alert>}
        {image.source_kind_label && <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>来源：{image.source_kind_label}</Typography>}
        {image.counts_as_real === false && <Alert severity="info" sx={{ mt: 1 }}>本影像不计为真实现场实证，使用时须保留来源说明。</Alert>}
      </Box>
      <Box sx={{ minWidth: 0 }}>
        {!sourceContext && <Box sx={{ mb: 2.5, p: 1.75, bgcolor: '#eff7f6', borderRadius: 2 }}><Typography variant="subtitle2" sx={{ fontWeight: 700 }}>下一步 · {referencesLoading ? '查询日报引用' : referenceError ? '重试引用查询' : relatedLogs.length ? '回到关联日报核对' : !image.workpoint_id ? '补充分项并记录施工事实' : '核对事实并填写日报'}</Typography><Typography variant="body2" sx={{ my: 1, color: '#426763', lineHeight: 1.7 }}>采集信息 → AI 观察（按需）→ 人工核对 → 日报引用。影像和识别成功均不等于日报已确认或已批准。</Typography><Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>{canCreateRecords && !referencesLoading && !referenceError && !relatedLogs.length && <Button size="small" variant="contained" onClick={() => requestNavigation(() => { const query = new URLSearchParams({ images: image.id }); if (image.project_id) query.set('project_id', image.project_id); if (image.workpoint_id) query.set('workpoint', image.workpoint_id); if (image.capture_time) query.set('date', image.capture_time.slice(0, 10)); if (returnTo) query.set('from', returnTo); onClose(); navigate(`/daily-logs/new?${query}`) })}>{image.workpoint_id ? '核对并填写日报' : '补充分项并填写日报'}</Button>}{onObserve && <Button size="small" onClick={() => requestNavigation(onObserve)}>{image.recognition_status === 'failed' ? '重新选择 AI 识别' : '选用 AI 辅助'}</Button>}</Stack></Box>}
        <Typography variant="subtitle1" sx={{ fontWeight: 700 }}>工程归属与日报用途</Typography>
        <Typography variant="body2" sx={{ mt: 1, lineHeight: 1.7, overflowWrap: 'anywhere' }}>{image.workpoint_name || (image.workpoint_id ? '已指定分项，名称暂未返回' : '尚未指定施工分项')}</Typography>
        {!image.workpoint_id && <Typography variant="caption" sx={{ color: '#8A5A00', display: 'block', mt: 0.5 }}>归属尚未明确，引用前需核对分项。</Typography>}
        {lockLevel === 'submitted' && <Alert severity="info" icon={<LockIcon fontSize="inherit" />} sx={{ mt: 1.5 }}>已进入已批准日报，影像及工程归属已锁定。</Alert>}
        {lockLevel === 'pending_review' && <Alert severity="warning" sx={{ mt: 1.5 }}>已进入待复核日报，需先退回后才能修改工程归属或删除。</Alert>}
        <Box sx={{ mt: 2 }}>
          {referencesLoading ? <Typography variant="body2" color="text.secondary">正在查询日报引用…</Typography> : referenceError ? <Alert severity="warning" action={<Button onClick={() => setReload(value => value + 1)}>重试</Button>}>日报关联加载失败，当前无法判断引用状态。</Alert>
            : relatedLogs.length === 0 ? <Typography variant="body2" color="text.secondary">暂无日报引用</Typography>
            : <Stack spacing={1}>{relatedLogs.map(log => <Box key={log.id} sx={{ border: '1px solid #E2E8F0', p: 1.25, display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
              <Typography variant="body2" sx={{ fontWeight: 600, flex: 1 }}>日报 {log.date}</Typography><Chip size="small" label={STATUS_LABEL[log.status] || log.status} variant="outlined" />
              <Button size="small" onClick={() => requestNavigation(() => {
                const params = new URLSearchParams()
                if (returnTo) params.set('from', returnTo)
                if (sourceContext) {
                  params.set('from', sourceContext.from)
                  if (log.id === sourceContext.sourceLogId) {
                    params.set('source_entry_id', sourceContext.entryId)
                    if (sourceContext.sourceRevision != null) params.set('source_revision', String(sourceContext.sourceRevision))
                  }
                }
                onClose(); navigate(`/daily-logs/${encodeURIComponent(log.id)}${params.size ? `?${params}` : ''}`)
              })}>打开日报</Button>
            </Box>)}</Stack>}
        </Box>
        <Divider sx={{ my: 2.5 }} />
        <Box component="details" open={!!rec || image.recognition_status === 'failed'} sx={{ '& summary': { fontSize: 14, fontWeight: 600, cursor: 'pointer', display: 'list-item' } }}>
          <summary>AI 识别与人工确认 <Typography component="span" variant="caption" color="text.secondary">· {RECOGNITION_STATUS_LABELS[image.recognition_status] || '状态未知'}</Typography></summary>
          <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1, mb: 1.5 }}>AI 提供建议；人工核对后的内容才能用于施工记录。</Typography>
          <AiObservationPanel imageId={image.id} readOnly={!!sourceContext} />
          {rec && <Box component="details" sx={{ mt: 1.5, '& summary': { fontSize: 12, color: '#5A6675', cursor: 'pointer' } }}><summary>最近一次识别摘要</summary><Stack spacing={1} sx={{ mt: 1 }}>
            {[['施工部位', rec.construction_part], ['工序内容', rec.process], ['模型自评', formatConfidenceWithCaveat(rec.confidence)], ['识别来源', RECOGNITION_SOURCE_LABELS[rec.source] || rec.source]].map(([label, value]) => <Box key={label}><Typography variant="caption" color="text.secondary">{label}</Typography><Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', lineHeight: 1.7 }}>{value || '未提供'}</Typography></Box>)}
          </Stack></Box>}
        </Box>
        <Divider sx={{ my: 2.5 }} />
        <Box component="details" open sx={{ '& summary': { fontSize: 14, fontWeight: 600, cursor: 'pointer' } }}>
          <summary>采集信息</summary>
          <Box component="dl" sx={{ display: 'grid', gridTemplateColumns: '80px minmax(0, 1fr)', gap: 1, mt: 1.5, mb: 0 }}>{metadata.map(([label, value]) => <React.Fragment key={label}><Typography component="dt" variant="caption" color="text.secondary">{label}</Typography><Typography component="dd" variant="body2" sx={{ m: 0, overflowWrap: 'anywhere' }}>{value}</Typography></React.Fragment>)}</Box>
        </Box>
      </Box>
    </Box>
  </Drawer>
}
export default ImageDrawer
