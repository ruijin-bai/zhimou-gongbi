/** 金额格式化 — 统一产值/金额展示 */
export function formatYuan(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  if (v >= 10000) return `¥${(v / 10000).toFixed(1)}万`
  return `¥${v.toLocaleString('zh-CN', { maximumFractionDigits: 0 })}`
}


// ── 阶段 5：统一数字格式（同一语义跨页面必须一致）──

/** 金额（完整千分位，保留 2 位小数按需）：¥9,369,801.80 */
export function formatAmount(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  return `¥${v.toLocaleString('zh-CN', { minimumFractionDigits: 0, maximumFractionDigits: 2 })}`
}

/** 金额（万缩写，用于卡片大数字）：¥264.7万 */
export function formatYuanWan(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  if (v >= 100000000) return `¥${(v / 100000000).toFixed(2)}亿`
  if (v >= 10000) return `¥${(v / 10000).toFixed(1)}万`
  return `¥${v.toLocaleString('zh-CN', { maximumFractionDigits: 0 })}`
}

/** 工程量（千分位 + 单位）：41,580 m³ */
export function formatQty(v: number | null | undefined, unit?: string | null): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  return `${v.toLocaleString('zh-CN', { maximumFractionDigits: 2 })}${unit ? ` ${unit}` : ''}`
}

/** 百分比（1 位小数）：47.4% */
export function formatPercent(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  return `${Number(v).toFixed(1)}%`
}
