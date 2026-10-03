/** Build with the real Vite/chunk configuration without loading local environment files. */
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('../', import.meta.url))
const configFile = fileURLToPath(new URL('../vite.config.ts', import.meta.url))
let removed = 0
for (const name of Object.keys(process.env)) {
  if (name.toUpperCase().startsWith('VITE_')) {
    delete process.env[name]
    removed += 1
  }
}
process.env.VITE_API_PROXY_TARGET = 'http://127.0.0.1:9'
process.chdir(root)

const { build } = await import('vite')
await build({ root, configFile, envFile: false })
console.log(JSON.stringify({ isolated_build: true, env_file: false,
  inherited_vite_variables_removed: removed, api_proxy_target: 'http://127.0.0.1:9',
  config: 'vite.config.ts', manual_chunks_preserved: true }))
