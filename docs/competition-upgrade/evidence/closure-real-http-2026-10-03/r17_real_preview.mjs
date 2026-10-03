import { dirname, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { realpath, writeFile, readFile } from 'node:fs/promises'
import { createHash } from 'node:crypto'
const repo = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const frontend = resolve(repo, 'zhimou_gongbi/frontend')
const root = await realpath(process.env.ZHIMOU_TEST_RUNTIME_ROOT)
if (dirname(root) !== await realpath(resolve(repo, '.runtime'))) throw new Error('Owned runtime required')
const port = Number(process.env.ZHIMOU_DECISION_VITE_PORT), apiPort = Number(process.env.ZHIMOU_DECISION_HTTP_PORT)
for (const n of [port, apiPort]) if (!Number.isInteger(n) || n <= 1024 || n > 65535 || [3000, 8000, 8001].includes(n)) throw new Error('Owned random ports required')
const proof = resolve(repo, 'docs/competition-upgrade/evidence/closure-context-return-2026-10-03')
for (const item of JSON.parse(await readFile(resolve(proof, 'accepted-source-sha.json'), 'utf8'))) {
  if (createHash('sha256').update(await readFile(resolve(repo, item.path))).digest('hex') !== item.sha256) throw new Error('Accepted source changed')
}
const { preview } = await import(pathToFileURL(resolve(frontend, 'node_modules/vite/dist/node/index.js')).href)
const server = await preview({ root: frontend, configFile: false, envFile: false,
  build: { outDir: resolve(repo, '.runtime/r16-closure-return-ui/dist') },
  preview: { host: '127.0.0.1', port, strictPort: true, open: false, proxy: { '/api': { target: `http://127.0.0.1:${apiPort}`, changeOrigin: true } } }, logLevel: 'error' })
await writeFile(resolve(root, 'vite-ready.json'), JSON.stringify({ port, api_port: apiPort, built_artifacts: true, env_files_loaded: false }))
await new Promise(resolve => { process.once('SIGINT', resolve); process.once('SIGTERM', resolve) })
await new Promise(resolve => server.httpServer.close(resolve))
