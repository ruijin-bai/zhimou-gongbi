/**
 * 构建产物 chunk 循环依赖检查（T14 走查发现的「生产包白屏」防复发闸门）
 *
 * ## 为什么需要它
 * 2026-09-25 的 T14 岗位走查在真实浏览器里发现：`npm run build` 成功、产物可下载、
 * HTTP 200，但页面是**白屏**，控制台报 `Cannot access 'Ht' before initialization`。
 * 根因是 vite 的 manualChunks 手工分组形成了产物级循环：
 *   vendor → vendor-react（framer-motion 依赖 react）
 *   vendor-react → vendor（react-dom 依赖 scheduler，而 scheduler 被分到了 vendor）
 * 浏览器先执行其中一个 chunk 时，会读到另一个 chunk 尚未初始化的导出（TDZ）而整站崩溃。
 *
 * Rollup 对这种跨 chunk 循环**不报错**，tsc / 单测 / 构建全部绿灯 —— 只有真正打开浏览器才炸。
 * 所以这里把"产物 chunk 之间不得存在循环 import"做成可机检的门禁，接在 build 里。
 *
 * 用法：node scripts/check-chunk-cycles.mjs [distDir]
 */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const distDir = path.resolve(root, process.argv[2] || 'dist')
const assetsDir = path.join(distDir, 'assets')

if (!fs.existsSync(assetsDir)) {
  console.error(`❌ 未找到构建产物目录：${path.relative(root, assetsDir)}（请先执行 vite build）`)
  process.exit(1)
}

/** 只统计 chunk 之间的静态 import：`from"./x-y.js"` 以及动态 import 的映射表 */
function staticImportsOf(file) {
  const code = fs.readFileSync(file, 'utf8')
  const found = new Set()
  for (const m of code.matchAll(/from\s*"\.\/([A-Za-z0-9._-]+\.js)"/g)) found.add(m[1])
  for (const m of code.matchAll(/import\s*"\.\/([A-Za-z0-9._-]+\.js)"/g)) found.add(m[1])
  return found
}

const files = fs.readdirSync(assetsDir).filter((f) => f.endsWith('.js'))
const graph = new Map()
for (const f of files) graph.set(f, staticImportsOf(path.join(assetsDir, f)))

const cycles = []
const seen = new Set()
function walk(start, node, stack, onPath) {
  for (const next of graph.get(node) || []) {
    if (!graph.has(next)) continue
    if (next === start) {
      const cycle = [...stack, start].join(' → ')
      const key = [...stack].sort().join('|')
      if (!seen.has(key)) { seen.add(key); cycles.push(cycle) }
      continue
    }
    if (onPath.has(next)) continue
    onPath.add(next); stack.push(next)
    walk(start, next, stack, onPath)
    stack.pop(); onPath.delete(next)
  }
}
for (const f of files) walk(f, f, [f], new Set([f]))

if (cycles.length) {
  console.error('❌ 构建产物存在 chunk 循环依赖（会导致浏览器白屏 / TDZ 报错）：')
  for (const c of cycles) console.error('   ' + c)
  console.error('   修复方向：把互相依赖的库放进同一个 chunk（见 vite.config.ts manualChunks 注释）。')
  process.exit(1)
}
console.log(`✅ chunk 依赖无循环（${files.length} 个 chunk）`)
