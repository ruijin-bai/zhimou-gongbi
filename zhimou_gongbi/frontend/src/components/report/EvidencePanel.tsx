/** EvidencePanel — 报表影像证据（首末对比 + 打包下载）
 *
 * 「影像溯源」是产品的核心卖点，但报表必须能让人看到影像，否则工程量和完成度
 * 依然是无法追溯的数字。这里按分项给出本期首张/末张影像对比，并提供打包下载
 * （分项/序号_拍摄日期 组织，附影像清单），可直接作为上报或计量附件。
 */
import React, { useEffect, useRef, useState } from 'react'
import { Alert, Box, Button, Card, CardContent, Chip, Skeleton, Typography } from '@mui/material'
import DownloadIcon from '@mui/icons-material/Download'
import ImageNotSupportedIcon from '@mui/icons-material/ImageNotSupported'
import { getImageApiUrl, getImageObjectUrl } from '../../api/images'
import { reportsApi } from '../../api/reports'
import type { ReportEvidence } from '../../types'

interface Props {
  reportId: string
  type: 'weekly' | 'monthly'
  evidence?: ReportEvidence | null
  disabled?: boolean
  showDownload?: boolean
}

/** 鉴权缩略图：以 Authorization 头拉取（token 不进 URL），卸载时释放 Blob。 */
const Thumb: React.FC<{ imageId: string; label: string; date?: string | null }> = ({ imageId, label, date }) => {
  const [url, setUrl] = useState<string | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    let revoked = false
    let objectUrl: string | null = null
    getImageObjectUrl(getImageApiUrl(imageId, 'thumbnail'))
      .then((u) => {
        if (revoked) {
          URL.revokeObjectURL(u)
          return
        }
        objectUrl = u
        setUrl(u)
      })
      .catch(() => setFailed(true))
    return () => {
      revoked = true
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [imageId])

  return (
    <Box sx={{ width: 132 }}>
      <Typography variant="caption" sx={{ color: '#5A6675', display: 'block', mb: 0.25 }}>
        {label}{date ? ` · ${date.slice(5)}` : ''}
      </Typography>
      {failed ? (
        <Box sx={{ width: 132, height: 92, bgcolor: '#F4F6F9', display: 'flex', alignItems: 'center', justifyContent: 'center', borderRadius: 1 }}>
          <ImageNotSupportedIcon sx={{ color: '#CBD5E1' }} />
        </Box>
      ) : url ? (
        <Box component="img" src={url} alt={label} sx={{ width: 132, height: 92, objectFit: 'cover', borderRadius: 1, border: '1px solid #E3E8EF' }} />
      ) : (
        <Skeleton variant="rectangular" width={132} height={92} sx={{ borderRadius: 1 }} />
      )}
    </Box>
  )
}

const EvidencePanel: React.FC<Props> = ({ reportId, type, evidence, disabled, showDownload = true }) => {
  const [downloading, setDownloading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const frozen = evidence as (ReportEvidence & { records_count?: number; verification_basis?: string }) | null | undefined
  const active = useRef(`${type}:${reportId}`)
  active.current = `${type}:${reportId}`
  useEffect(() => () => { active.current = '' }, [])

  const handleDownload = async () => {
    setDownloading(true)
    setError(null)
    const key = active.current
    try { await reportsApi.downloadPackage(type, reportId, () => key === active.current) }
    catch (e: unknown) { if (key === active.current) setError(e instanceof Error ? e.message : '打包下载失败') }
    finally { if (key === active.current) setDownloading(false) }
  }

  if (frozen?.records_count != null) return <Card variant="outlined" sx={{ mb: 2 }}><CardContent>
    <Typography fontWeight={600}>冻结影像资料</Typography>
    <Typography variant="body2" sx={{ my: 1 }}>该版本引用 {frozen.records_count} 条影像记录；原件字节是否存在且未变，以来源核验和证据包 manifest 为准。</Typography>
    <Typography variant="caption" component="div" color="text.secondary">{frozen.verification_basis}</Typography>
    {error && <Alert severity="error" sx={{ my: 1 }}>{error}</Alert>}
    {showDownload && <Button sx={{ mt: 1 }} variant="outlined" disabled={disabled || downloading} onClick={handleDownload}>{downloading ? '下载中…' : '下载完整证据包（含 manifest）'}</Button>}
  </CardContent></Card>

  if (!evidence || !evidence.total_images) {
    return (
      <Card sx={{ bgcolor: '#FFFFFF', mb: 2, border: '1px solid #E3E8EF' }}>
        <CardContent>
          <Typography variant="subtitle1" sx={{ color: '#1F2933', fontWeight: 600, mb: 0.5 }}>影像证据</Typography>
          <Typography variant="body2" sx={{ color: '#5A6675' }}>
            本期未提供影像。照片和附件可选，不影响报告生成或提交；已有人员填报和复核结果仍可使用。
          </Typography>
        </CardContent>
      </Card>
    )
  }

  const items = evidence.items || []

  return (
    <Card sx={{ bgcolor: '#FFFFFF', mb: 2, border: '1px solid #E3E8EF' }}>
      <CardContent>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1.5, flexWrap: 'wrap' }}>
          <Typography variant="subtitle1" sx={{ color: '#1F2933', fontWeight: 600 }}>影像证据</Typography>
          <Chip size="small" label={`本期 ${evidence.total_images} 张`} sx={{ bgcolor: '#E8F1F8', color: '#1565A0', height: 22 }} />
          <Chip size="small" label={`覆盖 ${evidence.workpoint_count} 个分项`} sx={{ bgcolor: '#ECEFF1', color: '#5A6675', height: 22 }} />
          <Box sx={{ flexGrow: 1 }} />
          {showDownload && <Button size="small" variant="outlined" startIcon={<DownloadIcon />} onClick={handleDownload} disabled={disabled || downloading}>
            {downloading ? '打包中...' : '下载完整证据包（含 manifest）'}
          </Button>}
        </Box>

        {error && (
          <Typography variant="caption" sx={{ color: '#C62828', display: 'block', mb: 1 }}>{error}</Typography>
        )}

        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
          {items.map((it) => (
            <Box key={it.workpoint_id || it.workpoint_name} sx={{ borderTop: '1px dashed #E3E8EF', pt: 1.5 }}>
              <Typography variant="body2" sx={{ color: '#1F2933', fontWeight: 600, mb: 0.5 }}>
                {it.workpoint_name}
                <Typography component="span" variant="caption" sx={{ color: '#5A6675', ml: 1 }}>
                  共 {it.count} 张
                </Typography>
              </Typography>
              <Box sx={{ display: 'flex', gap: 1.5 }}>
                <Thumb imageId={it.first.image_id} label="首张" date={it.first.date} />
                {it.last.image_id !== it.first.image_id && (
                  <Thumb imageId={it.last.image_id} label="末张" date={it.last.date} />
                )}
              </Box>
            </Box>
          ))}
        </Box>
        {evidence.truncated && (
          <Typography variant="caption" sx={{ color: '#5A6675', display: 'block', mt: 1 }}>
            仅显示前 {items.length} 个分项的首末对比，完整影像请用「打包下载影像」。
          </Typography>
        )}
      </CardContent>
    </Card>
  )
}

export default EvidencePanel
