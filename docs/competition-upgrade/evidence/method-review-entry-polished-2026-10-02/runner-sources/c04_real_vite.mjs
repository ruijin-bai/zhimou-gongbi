import { createRequire } from 'node:module'
import { dirname, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { writeFile } from 'node:fs/promises'
const repository = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const frontend = resolve(repository, 'zhimou_gongbi/frontend')
const runtime = resolve(process.env.ZHIMOU_TEST_RUNTIME_ROOT || '')
if (!runtime.startsWith(resolve(repository, '.runtime') + '\\') && !runtime.startsWith(resolve(repository, '.runtime') + '/')) throw new Error('Owned runtime required')
const port = Number(process.env.ZHIMOU_DECISION_VITE_PORT)
const apiPort = Number(process.env.ZHIMOU_DECISION_HTTP_PORT)
for (const value of [port, apiPort]) if (!Number.isInteger(value) || value <= 1024 || [3000, 8000, 8001].includes(value)) throw new Error('Owned random ports required')
process.chdir(frontend)
const require = createRequire(resolve(frontend, 'package.json'))
const { createServer } = await import(pathToFileURL(resolve(frontend, 'node_modules/vite/dist/node/index.js')).href)
const { default: react } = await import(pathToFileURL(require.resolve('@vitejs/plugin-react')).href)
const server = await createServer({ root: frontend, configFile: false, envFile: false, plugins: [react()],
  define: { 'import.meta.env.VITE_API_BASE_URL': JSON.stringify('/api/v1') },
  server: { host: '127.0.0.1', port, strictPort: true, open: false, proxy: { '/api': { target: `http://127.0.0.1:${apiPort}`, changeOrigin: true } } }, logLevel: 'error' })
await server.listen()
await writeFile(resolve(runtime, 'vite-ready.json'), JSON.stringify({ port, env_files_loaded: false, api_port: apiPort }))
await new Promise(resolve => { process.once('SIGINT', resolve); process.once('SIGTERM', resolve) })
await server.close()
