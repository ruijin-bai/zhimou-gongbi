/** 格式化工具 — 文件大小/数字/日期 */
export const formatFileSize = (size: string | number | null): string => {
  if (!size) return '-'
  if (typeof size === 'string') return size
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  if (size < 1024 * 1024 * 1024) return `${(size / 1024 / 1024).toFixed(2)} MB`
  return `${(size / 1024 / 1024 / 1024).toFixed(2)} GB`
}

export const formatNumber = (num: number | null | undefined): string => {
  if (num === null || num === undefined) return '0'
  return num.toLocaleString('zh-CN')
}

export const formatPercent = (num: number, decimals = 1): string => {
  return `${num.toFixed(decimals)}%`
}

export const formatConfidence = (confidence: number): string => {
  return `${(confidence * 100).toFixed(0)}%`
}

export const truncateText = (text: string | null, maxLen: number = 50): string => {
  if (!text) return '-'
  return text.length > maxLen ? text.slice(0, maxLen) + '...' : text
}
