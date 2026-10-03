import { useEffect, useRef, useState } from 'react'
import { Alert, Button, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle } from '@mui/material'
import { imagesApi } from '../../api/images'
import type { ImageDetail } from '../../types'
import ImageDrawer, { type ImageSourceContext } from '../image/ImageDrawer'
import { useClosureContext } from '../issue-warning/closureContext'

/** 按发布引用ID读取当前原件；不以关联日报当前图集替代冻结引用。 */
export default function TaskSourceImageDrawer({ projectId, imageId, sourceContext, onClose }: {
  projectId: string; imageId: string; sourceContext: ImageSourceContext; onClose: () => void
}) {
  const { key, projectId: currentProjectId, isCurrent } = useClosureContext()
  const scope = `${key}:${projectId}:${imageId}:${sourceContext.entryId}`
  const live = useRef(scope); live.current = scope
  const [retry, setRetry] = useState(0)
  const [read, setRead] = useState<{ scope: string; image?: ImageDetail; error?: string } | null>(null)
  useEffect(() => {
    let active = true
    if (projectId !== currentProjectId || !isCurrent(key)) return
    imagesApi.getDetail(imageId).then(res => {
      if (!active || live.current !== scope || !isCurrent(key)) return
      if (!res.data || res.data.id !== imageId || res.data.project_id !== projectId) throw new Error('影像与发布引用或所属项目不一致，未展示替代文件')
      setRead({ scope, image: res.data })
    }).catch(() => { if (active && live.current === scope && isCurrent(key)) setRead({ scope, error: '引用影像无法核对：文件可能缺失、无访问权限或返回归属不一致。请重试或回查来源日报；不能当作没有证据。' }) })
    return () => { active = false }
  }, [scope, retry, projectId, currentProjectId, imageId, key, isCurrent])
  if (projectId !== currentProjectId || !isCurrent(key)) return null
  const result = read?.scope === scope ? read : null
  return result?.image ? <ImageDrawer key={scope} open image={result.image} onClose={onClose} sourceContext={sourceContext} /> :
    <Dialog open onClose={onClose} fullWidth maxWidth="sm" aria-labelledby="source-image-title">
      <DialogTitle id="source-image-title">回查发布引用影像</DialogTitle>
      <DialogContent>{result?.error ? <Alert severity="warning">{result.error}</Alert> : <CircularProgress aria-label="正在读取引用影像" size={24} />}</DialogContent>
      <DialogActions>{result?.error && <Button onClick={() => { setRead(null); setRetry(x => x + 1) }}>重读引用影像</Button>}<Button onClick={onClose}>返回实绩核对</Button></DialogActions>
    </Dialog>
}
