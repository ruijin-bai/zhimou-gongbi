// dev-guardian.js — keep Zhimou front/back processes alive.
// Detects ports 3000 (vite) and 8001 (uvicorn); if a port is free, (re)spawns its process.
// Started via Start-Process so it is independent of the launching shell/session.
const { spawn } = require('child_process')
const net = require('net')
const fs = require('fs')
const os = require('os')
const path = require('path')

const LOG = path.join(os.tmpdir(), 'zhimou_guard.log')
const ROOT = __dirname
const NODE = process.execPath
const PY = path.join(ROOT, 'backend', 'venv', 'Scripts', 'python.exe')

function log(msg) {
  const line = '[' + new Date().toISOString() + '] ' + msg + '\n'
  try { fs.appendFileSync(LOG, line) } catch (e) {}
}

const services = [
  {
    name: 'backend(8001)',
    port: 8001,
    cwd: path.join(ROOT, 'backend'),
    cmd: PY,
    args: ['-m', 'uvicorn', 'app.main:app', '--host', '0.0.0.0', '--port', '8001', '--reload'],
    proc: null,
  },
  {
    name: 'frontend(3000)',
    port: 3000,
    cwd: path.join(ROOT, 'frontend'),
    cmd: NODE,
    args: [path.join(ROOT, 'frontend', 'node_modules', 'vite', 'bin', 'vite.js'), '--host', '0.0.0.0', '--port', '3000'],
    proc: null,
  },
]

function portOpen(port) {
  return new Promise((resolve) => {
    const s = net.connect({ host: '127.0.0.1', port })
    let done = false
    const finish = (v) => { if (!done) { done = true; s.destroy(); resolve(v) } }
    s.on('connect', () => finish(true))
    s.on('error', () => finish(false))
    s.setTimeout(1500, () => finish(false))
  })
}

function spawnSvc(svc) {
  log('spawn ' + svc.name)
  try {
    const p = spawn(svc.cmd, svc.args, { cwd: svc.cwd, stdio: ['ignore', 'pipe', 'pipe'] })
    svc.proc = p
    if (p.stderr) p.stderr.on('data', (d) => { try { fs.appendFileSync(LOG, '[' + svc.name + '] ' + d.toString()) } catch (e) {} })
    p.on('exit', (code, sig) => {
      log(svc.name + ' exited code=' + code + ' sig=' + sig + '; will restart on next tick')
      svc.proc = null
    })
  } catch (e) {
    log('spawn failed ' + svc.name + ': ' + e.message)
    svc.proc = null
  }
}

async function tick() {
  for (const svc of services) {
    let open = false
    try { open = await portOpen(svc.port) } catch (e) {}
    if (!open && !svc.proc) {
      spawnSvc(svc)
    }
  }
}

log('guardian started; watching ports 3000 & 8001')
tick()
setInterval(tick, 3000)
