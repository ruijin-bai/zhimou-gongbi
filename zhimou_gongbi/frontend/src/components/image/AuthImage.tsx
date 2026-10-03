/** AuthImage — 通过 fetch + Authorization 头加载鉴权图片（替代把 JWT 拼进 URL 的 ?t= 做法） */
import React, { useEffect, useRef, useState } from 'react'
import { getImageApiUrl, getImageObjectUrl } from '../../api/images'
import { useAuthContext } from '../../store/AuthContext'
import { imageFailure, imageDecodeFailure, type ImageFailure } from '../../utils/imageAvailability'

interface Props {
  imageId: string
  kind?: 'file' | 'thumbnail'
  media?: 'image' | 'video'
  alt?: string
  style?: React.CSSProperties
  className?: string
  onLoad?: () => void
  onError?: (e: React.SyntheticEvent<HTMLImageElement>) => void
  onFailure?: (failure: ImageFailure) => void
  errorFallback?: React.ReactNode | ((failure: ImageFailure) => React.ReactNode)
}

/**
 * 统一以 Blob Object URL 渲染需要鉴权的图片/视频。
 * - token 来自 AuthContext（经 client 的 liveToken 持有者），仅走 Authorization 头；
 * - 组件卸载或 imageId/kind/token 变化前，旧的 Object URL 会被 revokeObjectURL 释放，避免内存泄漏。
 */
const AuthImage: React.FC<Props> = ({ imageId, kind = 'file', media = 'image', alt = '', style, className, onLoad, onError, onFailure, errorFallback }) => {
  const { token } = useAuthContext()
  const [result, setResult] = useState<{ scope: string; url?: string; failure?: ImageFailure } | null>(null)
  const scope = JSON.stringify([imageId, kind, media, token])
  const failureCallback = useRef(onFailure)
  failureCallback.current = onFailure

  useEffect(() => {
    if (!token) {
      // 尚未拿到 token 时不发起请求；token 就绪后由依赖变化重新触发
      return
    }
    let active = true
    let created: string | null = null
    setResult(null)

    getImageObjectUrl(getImageApiUrl(imageId, kind))
      .then((url) => {
        if (!active) {
          URL.revokeObjectURL(url)
          return
        }
        created = url
        setResult({ scope, url })
      })
      .catch((error) => {
        if (active) {
          const failure = imageFailure(error, kind)
          setResult({ scope, failure })
          failureCallback.current?.(failure)
        }
      })

    return () => {
      active = false
      if (created) URL.revokeObjectURL(created)
    }
  }, [imageId, kind, media, token, scope])

  // Hide the old request's bytes synchronously, before effects run for a new identity.
  if (!token || result?.scope !== scope) return null
  if (result.failure) return <>{typeof errorFallback === 'function' ? errorFallback(result.failure) : errorFallback ?? <span role="alert">{result.failure.message}</span>}</>
  if (!result.url) return null
  const failDecode = () => {
    setResult({ scope, failure: imageDecodeFailure })
    failureCallback.current?.(imageDecodeFailure)
  }

  if (media === 'video') {
    return <video src={result.url} controls style={style} className={className} playsInline onError={failDecode} />
  }

  return (
    <img
      src={result.url}
      alt={alt}
      style={style}
      className={className}
      onLoad={onLoad}
      onError={(e) => {
        failDecode()
        onError?.(e)
      }}
    />
  )
}

export default AuthImage
