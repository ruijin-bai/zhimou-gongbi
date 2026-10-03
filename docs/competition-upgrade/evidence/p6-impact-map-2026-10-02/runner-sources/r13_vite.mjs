import { createRequire } from 'node:module'
import { dirname, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { mkdir, writeFile } from 'node:fs/promises'
const repo = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const frontend = resolve(repo, 'zhimou_gongbi/frontend')
const runtime = resolve(repo, '.runtime/r13-impact-map-ui')
await mkdir(runtime, { recursive: true })
process.chdir(frontend)
const require = createRequire(resolve(frontend, 'package.json'))
const { createServer } = await import(pathToFileURL(resolve(frontend, 'node_modules/vite/dist/node/index.js')).href)
const { default: react } = await import(pathToFileURL(require.resolve('@vitejs/plugin-react')).href)
const { createServer: createSocket } = await import('node:net')
const socket = createSocket()
await new Promise(resolve => socket.listen(0, '127.0.0.1', resolve))
const port = socket.address().port
await new Promise(resolve => socket.close(resolve))
const server = await createServer({ root: frontend, configFile: false, envFile: false, plugins: [react()],
  define: { 'import.meta.env.VITE_API_BASE_URL': JSON.stringify('/api/v1') },
  server: { host: '127.0.0.1', port, strictPort: true, open: false }, logLevel: 'error' })
await server.listen()
const address = server.httpServer.address()
const result = { origin: `http://127.0.0.1:${address.port}`, env_files_loaded: false, api_proxy: false }
await writeFile(resolve(runtime, 'ready.json'), JSON.stringify(result))
console.log(JSON.stringify(result))
const close = async () => { await server.close(); process.exit(0) }
process.on('SIGINT', close); process.on('SIGTERM', close)
process.stdin.on('data', data => { if (data.includes(3)) void close() })
await new Promise(() => { setInterval(() => {}, 1000) })
