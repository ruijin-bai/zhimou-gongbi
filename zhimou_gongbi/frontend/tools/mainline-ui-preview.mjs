/** Local synthetic UI preview: no environment files and no live API proxy. */
import { createServer } from 'vite'
import react from '@vitejs/plugin-react'

const port = Number(process.argv[2])
if (!Number.isInteger(port) || port < 3900 || port > 3999) throw new Error('Provide an isolated port in 3900..3999')
const server = await createServer({
  configFile: false, envFile: false, plugins: [react()],
  server: { host: '127.0.0.1', port, strictPort: true,
    proxy: { '/api': { target: 'http://127.0.0.1:9' } } },
})
await server.listen()
server.printUrls()
process.once('SIGINT', async () => { await server.close(); process.exit(0) })
