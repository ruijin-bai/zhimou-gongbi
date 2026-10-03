/** 找出前端源码里的循环 import（TDZ / "Cannot access before initialization" 的常见根因） */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import ts from 'typescript'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const config = ts.readConfigFile(path.join(root, 'tsconfig.json'), ts.sys.readFile)
const parsed = ts.parseJsonConfigFileContent(config.config, ts.sys, root)
const files = new Set(parsed.fileNames.map((p) => path.resolve(p)))
const graph = new Map()

for (const file of files) {
  const source = ts.createSourceFile(file, fs.readFileSync(file, 'utf8'), ts.ScriptTarget.Latest, true)
  const edges = new Set()
  const visit = (node) => {
    if (ts.isImportDeclaration(node) && ts.isStringLiteralLike(node.moduleSpecifier)) {
      const r = ts.resolveModuleName(node.moduleSpecifier.text, file, parsed.options, ts.sys).resolvedModule
      if (r && files.has(path.resolve(r.resolvedFileName))) edges.add(path.resolve(r.resolvedFileName))
    }
    if (ts.isExportDeclaration(node) && node.moduleSpecifier && ts.isStringLiteralLike(node.moduleSpecifier)) {
      const r = ts.resolveModuleName(node.moduleSpecifier.text, file, parsed.options, ts.sys).resolvedModule
      if (r && files.has(path.resolve(r.resolvedFileName))) edges.add(path.resolve(r.resolvedFileName))
    }
    ts.forEachChild(node, visit)
  }
  visit(source)
  graph.set(file, edges)
}

const rel = (p) => path.relative(root, p).replaceAll('\\', '/')
const cycles = []
const seenCycleKeys = new Set()

function walk(start, node, stack, onPath) {
  for (const next of graph.get(node) || []) {
    if (next === start) {
      const cycle = [...stack, start].map(rel)
      const key = [...cycle].sort().join('|')
      if (!seenCycleKeys.has(key)) { seenCycleKeys.add(key); cycles.push(cycle) }
      continue
    }
    if (onPath.has(next)) continue
    onPath.add(next); stack.push(next)
    walk(start, next, stack, onPath)
    stack.pop(); onPath.delete(next)
  }
}

for (const f of files) {
  if (f.endsWith('.d.ts')) continue
  walk(f, f, [f], new Set([f]))
}

console.log(`扫描 ${files.size} 个文件，发现 ${cycles.length} 个循环`)
for (const c of cycles) console.log('  ' + c.join(' → '))
