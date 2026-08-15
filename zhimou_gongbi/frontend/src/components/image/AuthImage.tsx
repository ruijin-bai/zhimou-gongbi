/** AuthImage — 通过 fetch + Authorization 头加载鉴权图片（替代把 JWT 拼进 URL 的 ?t= 做法） */
import React, { useEffect, useState } from 'react'
import { getImageApiUrl, getImageObjectUrl } from '../../api/images'
import { useAuthContext } from '../../store/AuthContext'

interface Props {
  imageId: string
  kind?: 'file' | 'thumbnail'
  media?: 'image' | 'video'
  alt?: string
  style?: React.CSSProperties
  className?: string
  onLoad?: () => void
  onError?: (e: React.SyntheticEvent<HTMLImageElement>) => void
}

/**
 * 统一以 Blob Object URL 渲染需要鉴权的图片/视频。
 * - token 来自 AuthContext（经 client 的 liveToken 持有者），仅走 Authorization 头；
 * - 组件卸载或 imageId/kind/token 变化前，旧的 Object URL 会被 revokeObjectURL 释放，避免内存泄漏。
 */
const AuthImage: React.FC<Props> = ({ imageId, kind = 'file', media = 'image', alt = '', style, className, onLoad, onError }) => {
  const { token } = useAuthContext()
  const [objectUrl, setObjectUrl] = useState<string | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    if (!token) {
      // 尚未拿到 token 时不发起请求；token 就绪后由依赖变化重新触发
      return
    }
    let active = true
    let created: string | null = null
    setFailed(false)
    setObjectUrl(null)

    getImageObjectUrl(getImageApiUrl(imageId, kind))
      .then((url) => {
        if (!active) {
          URL.revokeObjectURL(url)
          return
        }
        created = url
        setObjectUrl(url)
      })
      .catch(() => {
        if (active) setFailed(true)
      })

    return () => {
      active = false
      if (created) URL.revokeObjectURL(created)
    }
  }, [imageId, kind, token])

  if (failed || !objectUrl) return null

  if (media === 'video') {
    return <video src={objectUrl} controls style={style} className={className} playsInline />
  }

  return (
    <img
      src={objectUrl}
      alt={alt}
      style={style}
      className={className}
      onLoad={onLoad}
      onError={(e) => {
        setFailed(true)
        onError?.(e)
      }}
    />
  )
}

export default AuthImage
