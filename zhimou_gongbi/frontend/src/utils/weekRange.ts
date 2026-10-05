/**
 * weekRange.ts — 周区间权威计算（阶段 5 批 1 纠偏，白总 P1）
 *
 * 全系统统一口径：**周一为一周起点（ISO）**。
 * 此前三处实现各算一套（dateUtils 用 dayjs startOf('week') 默认周日、
 * WeeklyValuePanel 用 getDay()+1 在周日当天算出"明天"），2026-09-20（周日）
 * 实测"本周"出现 09-14~09-20 与 09-21~09-27 两种口径。
 * 新代码一律 import 本文件；回归测试见 frontend/_week_range_test.mjs。
 */

/** 当天所在周的周一（ISO），offset 单位为周（0=本周，-1=上周） */
export function mondayOf(date: Date = new Date(), offset = 0): Date {
  const d = new Date(date.getFullYear(), date.getMonth(), date.getDate())
  const day = d.getDay() || 7 // 周日按 7，保证周一为起点
  d.setDate(d.getDate() - day + 1 + offset * 7)
  return d
}

const fmt = (d: Date): string =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`

/** 周区间 [周一, 周日]，offset 单位为周 */
export function weekRangeOf(date: Date = new Date(), offset = 0): [string, string] {
  const start = mondayOf(date, offset)
  const end = new Date(start)
  end.setDate(end.getDate() + 6)
  return [fmt(start), fmt(end)]
}

/** Reporting only. Python weekday: 0=Monday, 6=Sunday; null keeps ISO planning weeks. */
export function reportWeekRangeOf(date: Date = new Date(), endWeekday?: number | null, offset = 0): [string, string] {
  if (endWeekday == null) return weekRangeOf(date, offset)
  if (!Number.isInteger(endWeekday) || endWeekday < 0 || endWeekday > 6) throw new RangeError('Invalid reporting weekday')
  const start = new Date(date.getFullYear(), date.getMonth(), date.getDate())
  const startDay = (endWeekday + 2) % 7 // Python end weekday -> JS start weekday
  start.setDate(start.getDate() - (start.getDay() - startDay + 7) % 7 + offset * 7)
  const end = new Date(start)
  end.setDate(end.getDate() + 6)
  return [fmt(start), fmt(end)]
}
