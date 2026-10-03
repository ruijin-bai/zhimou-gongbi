/** Same-task result explanation; no new scheduling or approval calculation. */
export interface TradeoffOption { id: string; name: string; days: number | null; cost: string | number | null; currency: string | null; valid: boolean }
export interface TradeoffDifference { id: string; days: number | null; cost: string | null; currency: string | null }
type Decimal = { units: bigint; scale: number }
function decimal(value: string | number | null): Decimal | null {
  if (value === null || (typeof value === 'number' && (!Number.isFinite(value) || (Number.isInteger(value) && !Number.isSafeInteger(value))))) return null
  const raw = String(value).trim(); if (raw.length > 100) return null
  const match = /^\+?(?:(\d+)(?:\.(\d*))?|\.(\d+))(?:[eE]([+-]?\d+))?$/.exec(raw); if (!match) return null
  const exponent = Number(match[4] || 0); if (!Number.isInteger(exponent) || Math.abs(exponent) > 30) return null
  const fraction = match[2] || match[3] || ''; let units = BigInt((match[1] || '0') + fraction), scale = fraction.length - exponent
  if (scale < 0) { units *= 10n ** BigInt(-scale); scale = 0 }
  if (scale > 30) return null
  return { units, scale }
}
function align(a: Decimal, b: Decimal) {
  const scale = Math.max(a.scale, b.scale)
  return { left: a.units * 10n ** BigInt(scale - a.scale), right: b.units * 10n ** BigInt(scale - b.scale), scale }
}
function text(units: bigint, scale: number): string {
  const negative = units < 0n; const raw = (negative ? -units : units).toString().padStart(scale + 1, '0')
  const value = scale ? `${raw.slice(0, -scale)}.${raw.slice(-scale)}`.replace(/0+$/, '').replace(/\.$/, '') : raw
  return (negative && units !== 0n ? '-' : '') + value
}
const validDays = (o: TradeoffOption): o is TradeoffOption & { days: number } => o.valid && o.days !== null && Number.isSafeInteger(o.days) && o.days >= 0
const currency = (value: string | null) => value && /^[A-Z]{3}$/.test(value) ? value : null
export function previewMeasureCost(oneOff: string, daily: string, productionDays: number | null): string | null {
  const once = decimal(oneOff), rate = decimal(daily)
  if (!once || !rate || productionDays === null || !Number.isSafeInteger(productionDays) || productionDays < 0) return null
  const pair = align(once, { units: rate.units * BigInt(productionDays), scale: rate.scale })
  return text(pair.left + pair.right, pair.scale)
}
export function explainMeasureTradeoffs(options: TradeoffOption[], baselineId: string) {
  const unique = new Set(options.map(o => o.id)).size === options.length && options.every(o => !!o.id)
  const baseline = unique ? options.find(o => o.id === baselineId) || null : null
  const eligible = unique ? options.filter(validDays) : []
  const shortest = eligible.length ? Math.min(...eligible.map(o => o.days)) : null
  const known = eligible.map(option => ({ option, amount: currency(option.currency) ? decimal(option.cost) : null })).filter(o => o.amount !== null)
  const currencies = new Set(known.map(o => o.option.currency))
  let cheapest = known.length >= 2 && currencies.size === 1 ? known[0].amount : null
  if (cheapest) for (const item of known) { const pair = align(item.amount!, cheapest!); if (pair.left < pair.right) cheapest = item.amount! }
  const cheapestIds = cheapest ? known.filter(item => { const pair = align(item.amount!, cheapest!); return pair.left === pair.right }).map(item => item.option.id) : []
  const baselineCost = baseline && validDays(baseline) && currency(baseline.currency) ? decimal(baseline.cost) : null
  const differences: TradeoffDifference[] = options.map(option => {
    const days = unique && baseline && validDays(baseline) && validDays(option) ? option.days - baseline.days : null
    const amount = days !== null && currency(option.currency) === currency(baseline?.currency || null) ? decimal(option.cost) : null
    const pair = amount && baselineCost ? align(amount, baselineCost) : null
    return { id: option.id, days, cost: pair ? text(pair.left - pair.right, pair.scale) : null, currency: pair ? currency(option.currency) : null }
  })
  return { baseline, baselineValid: !!baseline && validDays(baseline), validCount: eligible.length, unknownCostCount: eligible.length - known.length, mixedCurrencies: currencies.size > 1,
    fastestIds: shortest === null || eligible.length < 2 ? [] : eligible.filter(o => o.days === shortest).map(o => o.id), cheapestIds, differences }
}
export function tradeoffDays(value: number | null): string {
  return value === null ? '用时差未核定' : value === 0 ? '总作业日相同' : `${value < 0 ? '少' : '多'} ${Math.abs(value)} 作业日`
}
export function tradeoffCost(value: string | null, denomination: string | null): string {
  if (value === null || !denomination) return '费用差未核定'
  if (value === '0') return '增量费用相同'
  const [integer, fraction] = value.replace(/^-/, '').split('.')
  const amount = integer.replace(/\B(?=(\d{3})+(?!\d))/g, ',') + (fraction ? `.${fraction}` : '')
  return `${value.startsWith('-') ? '少' : '多'} ${amount} ${denomination}`
}
