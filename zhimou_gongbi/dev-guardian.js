// dev-guardian.js — keep Zhimou front/back processes alive.
// Detects ports 3000 (vite) and 8000 (uvicorn); if a port is free, (re)spawns its process.
// Started via Start-Process so it is independent of the launching shell/session.
const { spawn } = require('child_process')
const net = require('net')
const fs = require('fs')

const LOG = 'C:/Users/baiRuijin/AppData/Local/Temp/zhimou_guard.log'
const NODE = 'C:/Users/baiRuijin/.workbuddy/binaries/node/versions/22.22.2/node.exe'
const PY = 'D:/桌面/CHEC/竞赛/人工智能+竞赛/作品开发/智眸工笔_产品开发_WB/zhimou_gongbi/backend/venv/Scripts/python.exe'
const ROOT = 'D:/桌面/CHEC/竞赛/人工智能+竞赛\作品开发/智眸工笔_产品开发_WB/zhimou_gongbi'

function log(msg) {
  const line = '[' + new Date().toISOString() + '] ' + msg + '\n'
  try { fs.appendFileSync(LOG, line) } catch (e) {}
}

const services = [
  {
    name: 'backend(8000)',
    port: 8000,
    cwd: ROOT + '/backend',
    cmd: PY,
    args: ['-m', 'uvicorn', 'app.main:app', '--host', '0.0.0.0', '--port', '8000'],
    proc: null,
  },
  {
    name: 'frontend(3000)',
    port: 3000,
    cwd: ROOT + '/frontend',
    cmd: NODE,
    args: [ROOT + '/frontend/node_modules/vite/bin/vite.js', '--host', '0.0.0.0', '--port', '3000'],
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

log('guardian started; watching ports 3000 & 8000')
tick()
setInterval(tick, 3000)
