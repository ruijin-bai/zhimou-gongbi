/** D01-D04: owned loopback Vite, full App, synthetic intercepted APIs only. */
import { createServer } from 'vite'
import react from '@vitejs/plugin-react'
import { createServer as createNetServer } from 'node:net'
const reservation = createNetServer()
await new Promise(resolve => reservation.listen(0, '127.0.0.1', resolve))
const port = reservation.address().port
await new Promise(resolve => reservation.close(resolve))
const server = await createServer({ root: process.cwd(), configFile: false, envFile: false, plugins: [react()], define: { 'import.meta.env.VITE_API_BASE_URL': JSON.stringify('/api/v1') }, server: { host: '127.0.0.1', port, strictPort: true, open: false }, logLevel: 'error' })
try {
  await server.listen()
  process.env.P6_RISK_UI_BASE = `http://127.0.0.1:${server.httpServer.address().port}`
  await import('./p6Risk.e2e.mjs')
} finally { await server.close() }
