/** Check desktop and mobile source reachability using TypeScript's module resolver. */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import ts from 'typescript'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const configPath = path.join(root, 'tsconfig.json')
const config = ts.readConfigFile(configPath, ts.sys.readFile)
if (config.error) throw new Error(ts.flattenDiagnosticMessageText(config.error.messageText, '\n'))
const parsed = ts.parseJsonConfigFileContent(config.config, ts.sys, root)
if (parsed.errors.length) throw new Error(parsed.errors.map(e => ts.flattenDiagnosticMessageText(e.messageText, '\n')).join('\n'))
const files = new Set(parsed.fileNames.map(p => path.resolve(p)))
const graph = new Map()
const problems = []
const display = p => path.relative(root, p).replaceAll('\\', '/')

for (const file of files) {
  const source = ts.createSourceFile(file, fs.readFileSync(file, 'utf8'), ts.ScriptTarget.Latest, true)
  const edges = new Set()
  const add = specifier => {
    if (!specifier || !ts.isStringLiteralLike(specifier)) {
      problems.push(`${display(file)}: dynamic module path needs an explicit reachability rule`)
      return
    }
    const resolved = ts.resolveModuleName(specifier.text, file, parsed.options, ts.sys).resolvedModule
    if (resolved && files.has(path.resolve(resolved.resolvedFileName))) edges.add(path.resolve(resolved.resolvedFileName))
  }
  const visit = node => {
    if (ts.isImportDeclaration(node)) add(node.moduleSpecifier)
    if (ts.isExportDeclaration(node) && node.moduleSpecifier) add(node.moduleSpecifier)
    if (ts.isCallExpression(node)) {
      if (node.expression.kind === ts.SyntaxKind.ImportKeyword) add(node.arguments[0])
      if (ts.isIdentifier(node.expression) && node.expression.text === 'require') add(node.arguments[0])
      if (node.expression.getText(source).startsWith('import.meta.glob')) {
        problems.push(`${display(file)}: glob imports need an explicit reachability rule`)
      }
    }
    ts.forEachChild(node, visit)
  }
  visit(source)
  graph.set(file, edges)
}

// Read actual HTML entries, including the mobile application; declarations are compiler inputs.
const entries = ['index.html', 'mobile/index.html'].flatMap(html => {
  const text = fs.readFileSync(path.join(root, html), 'utf8')
  return [...text.matchAll(/<script\b[^>]*\bsrc=["']([^"']+)["'][^>]*>/g)]
    .map(match => path.resolve(root, match[1].replace(/^\//, '')))
})
for (const entry of entries) if (!files.has(entry)) problems.push(`Unknown entry: ${display(entry)}`)
if (!entries.length) problems.push('No application entries found')
const seen = new Set()
const pending = [...entries]
while (pending.length) {
  const file = pending.pop()
  if (seen.has(file)) continue
  seen.add(file)
  pending.push(...(graph.get(file) || []))
}
const orphans = [...files].filter(file => !file.endsWith('.d.ts') && !seen.has(file))
for (const file of orphans) {
  problems.push(`Unreachable source: ${display(file)} (${fs.readFileSync(file, 'utf8').split(/\r?\n/).length - 1} lines)`)
}
if (problems.length) {
  console.error(problems.join('\n'))
  process.exitCode = 1
} else {
  console.log(`Source reachability passed: ${entries.length} entries, ${seen.size} reachable modules.`)
}
