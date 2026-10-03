/* 周区间权威 helper 回归测试（白总 P1：周日/周一/跨月/上周）。
 * 运行：node --experimental-strip-types src/utils/_week_range_test.mjs
 * 全绿 exit 0；任何口径漂移 exit 1。
 */
import { mondayOf, weekRangeOf } from './weekRange.ts'
const fmt = (d) => `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`

let failed = 0
function expect(name, actual, expected) {
  const a = JSON.stringify(actual)
  const e = JSON.stringify(expected)
  if (a === e) {
    console.log(`✅ ${name}: ${a}`)
  } else {
    failed++
    console.log(`❌ ${name}: got ${a}, want ${e}`)
  }
}

const d = (s) => new Date(s + 'T12:00:00')

// 白总指定：2026-09-20 是周日 → 本周必须是 09-14 ~ 09-20
expect('周日 2026-09-20 本周', weekRangeOf(d('2026-09-20')), ['2026-09-14', '2026-09-20'])
// 周一当天
expect('周一 2026-09-14 本周', weekRangeOf(d('2026-09-14')), ['2026-09-14', '2026-09-20'])
// 普通周三
expect('周三 2026-09-16 本周', weekRangeOf(d('2026-09-16')), ['2026-09-14', '2026-09-20'])
// 跨月：2026-09-01（周二）→ 08-31 ~ 09-06
expect('跨月 2026-09-01', weekRangeOf(d('2026-09-01')), ['2026-08-31', '2026-09-06'])
// 跨年：2026-01-01（周四）→ 2025-12-29 ~ 2026-01-04
expect('跨年 2026-01-01', weekRangeOf(d('2026-01-01')), ['2025-12-29', '2026-01-04'])
// 上周 offset
expect('周日 09-20 上周', weekRangeOf(d('2026-09-20'), -1), ['2026-09-07', '2026-09-13'])
// mondayOf 同口径
expect('mondayOf 周日(本地日期)', fmt(mondayOf(d('2026-09-20'))), '2026-09-14')

if (failed) {
  console.log(`\n${failed} 项失败`)
  process.exit(1)
}
console.log('\n全部通过')

import fs from 'fs'

// ── ReportPage 使用路径守卫（阶段 5 批 3）：页面禁自行算周 ──
const rp = fs.readFileSync(new URL('../pages/ReportPage.tsx', import.meta.url), 'utf-8')
if (rp.includes("startOf('week'") || /getDay\(\)\s*[|+-]/.test(rp)) {
  console.log('❌ ReportPage 出现自行计算周起始（必须 import weekRangeOf）')
  process.exit(1)
}
console.log('✅ ReportPage 周口径守卫：无自行算周，已委托 weekRangeOf')
