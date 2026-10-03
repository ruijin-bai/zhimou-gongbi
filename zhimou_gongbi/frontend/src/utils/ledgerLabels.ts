export const ledgerSourceLabel = (source?: string | null) => ({
  real_capture: '现场采集', synthetic: '合成测试', demo: '演示', legacy_unknown: '来源待核',
}[source || ''] || '来源待核')

export const ledgerAmountText = (value: number | string | null | undefined, currency?: string | null) =>
  value == null || !Number.isFinite(Number(value)) ? '待核' : `${Number(value).toLocaleString('zh-CN', { maximumFractionDigits: 2 })}${currency ? ` ${currency}` : ' · 币种待核'}`
