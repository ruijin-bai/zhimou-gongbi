import { createRequire } from 'node:module'
import { dirname, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { mkdir, writeFile } from 'node:fs/promises'
const repo = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const frontend = resolve(repo, 'zhimou_gongbi/frontend')
const runtime = resolve(repo, '.runtime/r19-baseline-preview')
await mkdir(runtime, { recursive: true })
process.chdir(frontend)
const require = createRequire(resolve(frontend, 'package.json'))
const { preview } = await import(pathToFileURL(resolve(frontend, 'node_modules/vite/dist/node/index.js')).href)
const { default: react } = await import(pathToFileURL(require.resolve('@vitejs/plugin-react')).href)
const { createServer: createSocket } = await import('node:net')
const socket = createSocket()
await new Promise(resolve => socket.listen(0, '127.0.0.1', resolve))
const port = socket.address().port
await new Promise(resolve => socket.close(resolve))
const server = await preview({ root: frontend, configFile: false, envFile: false, build: { outDir: resolve(repo, '.runtime/r18-task-association-ui/dist') }, preview: { host: '127.0.0.1', port, strictPort: true, open: false }, logLevel: 'error' })
const address = server.httpServer.address()
const result = { built_artifacts: true, origin: `http://127.0.0.1:${address.port}`, env_files_loaded: false, api_proxy: false }
await writeFile(resolve(runtime, 'ready.json'), JSON.stringify(result))
console.log(JSON.stringify(result))
const close = async () => { await new Promise(resolve => server.httpServer.close(resolve)); process.exit(0) }
process.on('SIGINT', close); process.on('SIGTERM', close)
process.stdin.on('data', data => { if (data.includes(3)) void close() })
await new Promise(() => { setInterval(() => {}, 1000) })
