import { dirname, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { spawnSync } from 'node:child_process'
const repo = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const frontend = resolve(repo, 'zhimou_gongbi/frontend')
process.chdir(frontend)
process.env.VITE_API_PROXY_TARGET = 'http://127.0.0.1:9'
const outDir = resolve(repo, '.runtime/r19-risk-coordination-ui/dist')
for (const args of [['scripts/check-reachability.mjs'], ['--test', 'tests/*.test.ts'], ['node_modules/typescript/bin/tsc', '--noEmit']]) {
  const result = spawnSync(process.execPath, args, { cwd: frontend, stdio: 'inherit' })
  if (result.status !== 0) process.exit(result.status || 1)
}
const { loadConfigFromFile, build } = await import(pathToFileURL(resolve(frontend, 'node_modules/vite/dist/node/index.js')).href)
const loaded = await loadConfigFromFile({ command: 'build', mode: 'production' }, resolve(frontend, 'vite.config.ts'))
if (!loaded) throw new Error('Canonical Vite configuration not loaded')
if (!outDir.startsWith(resolve(repo, '.runtime/r19-risk-coordination-ui') + '\\') && !outDir.startsWith(resolve(repo, '.runtime/r19-risk-coordination-ui') + '/')) throw new Error('Only the owned build directory may be replaced')
await build({ ...loaded.config, configFile: false, envFile: false, root: frontend, build: { ...loaded.config.build, outDir, emptyOutDir: true } })
const result = spawnSync(process.execPath, ['scripts/check-chunk-cycles.mjs', outDir], { cwd: frontend, stdio: 'inherit' })
if (result.status !== 0) process.exit(result.status || 1)
console.log('R19 canonical two-entry build passed; dotenv disabled, no backend probing, owned output only')
