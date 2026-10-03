export class ImageFetchError extends Error {
  constructor(public readonly status: number) { super(`图片加载失败 (${status})`); this.name = 'ImageFetchError' }
}

export type ImageFailureKind = 'missing' | 'permission' | 'service' | 'request' | 'decode'
export interface ImageFailure { kind: ImageFailureKind; message: string }

export function imageFailure(error: unknown, kind: 'file' | 'thumbnail' = 'file'): ImageFailure {
  const noun = kind === 'thumbnail' ? '缩略图' : '原件'
  if (error instanceof ImageFetchError && error.status === 404) return { kind: 'missing', message: `${noun}不存在或当前存储中缺失` }
  if (error instanceof ImageFetchError && [401, 403].includes(error.status)) return { kind: 'permission', message: `当前登录状态或权限无法读取${noun}` }
  if (error instanceof ImageFetchError && error.status >= 500) return { kind: 'service', message: `${noun}服务暂不可用，请稍后重读` }
  return { kind: 'request', message: `${noun}读取失败，请检查网络后重读` }
}

export const imageDecodeFailure: ImageFailure = { kind: 'decode', message: '文件已读取，但当前浏览器无法预览此格式或内容' }
