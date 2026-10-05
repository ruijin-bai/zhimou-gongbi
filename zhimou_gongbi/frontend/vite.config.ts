import net from 'node:net'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

/**
 * 探测本机某个端口是否有服务在监听。
 * 用于自动定位后端端口，避免「后端起在 8000、代理指向 8001」导致全线 500。
 */
function probePort(port: number, host = '127.0.0.1', timeout = 500): Promise<boolean> {
  return new Promise((resolve) => {
    const socket = net.connect({ port, host })
    const finish = (ok: boolean) => {
      socket.destroy()
      resolve(ok)
    }
    socket.setTimeout(timeout)
    socket.once('connect', () => finish(true))
    socket.once('error', () => finish(false))
    socket.once('timeout', () => finish(false))
  })
}

/** 按 8001(开发标准) → 8000(docker/手动) → 8002 顺序自动找到活着的后端 */
async function resolveApiTarget(): Promise<string> {
  if (process.env.VITE_API_PROXY_TARGET) return process.env.VITE_API_PROXY_TARGET
  for (const port of [8001, 8000, 8002]) {
    if (await probePort(port)) return `http://127.0.0.1:${port}`
  }
  return 'http://127.0.0.1:8001'
}

// Vite 配置 — 代理 /api → 后端服务（后端端口自动探测）
export default defineConfig(async () => {
  const apiTarget = await resolveApiTarget()
  const codespacesHost = process.env.CODESPACE_NAME
    ? `${process.env.CODESPACE_NAME}-3000.${process.env.GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN || 'app.github.dev'}`
    : undefined
  // eslint-disable-next-line no-console
  console.log(`[vite] API 代理目标: ${apiTarget}`)

  return {
    plugins: [react()],
    server: {
      port: 3000,
      strictPort: true,
      host: true,
      // Allow only this Codespace's forwarded hostname; keep local defaults elsewhere.
      allowedHosts: codespacesHost ? [codespacesHost] : undefined,
      hmr: codespacesHost ? { protocol: 'wss', host: codespacesHost, clientPort: 443 } : undefined,
      proxy: {
        '/api': {
          target: apiTarget,
          changeOrigin: true,
          configure: (proxy) => {
            // 后端换端口/重启后自动重新探测，避免必须重启前端才能恢复
            let currentTarget = apiTarget
            let reResolving = false
            const reResolve = async () => {
              if (reResolving) return
              reResolving = true
              try {
                const next = await resolveApiTarget()
                if (next !== currentTarget) {
                  // eslint-disable-next-line no-console
                  console.log(`[vite] 后端端口变化，API 代理目标切换: ${currentTarget} → ${next}`)
                  currentTarget = next
                  ;(proxy as any).options.target = next
                }
              } finally {
                reResolving = false
              }
            }
            // 后端没起来时返回人能看懂的提示，而不是浏览器原生 500 空页
            proxy.on('error', async (_err, _req, res: any) => {
              await reResolve()
              if (res && !res.headersSent && typeof res.writeHead === 'function') {
                res.writeHead(502, { 'Content-Type': 'application/json; charset=utf-8' })
                res.end(
                  JSON.stringify({
                    code: 502,
                    message: `无法连接后端服务（${currentTarget}）。请确认后端已启动后重试。`,
                    data: null,
                  }),
                )
              }
            })
          },
        },
      },
    },
    // preview 用于「构建产物 + 独立验证环境」：与 dev 用同一套后端探测/覆盖规则，
    // 使 npm run preview 能直接对着 VITE_API_PROXY_TARGET 指定的后端跑（T14 隔离环境走查用）。
    preview: {
      port: Number(process.env.VITE_PREVIEW_PORT || 4173),
      strictPort: true,
      proxy: {
        '/api': { target: apiTarget, changeOrigin: true },
      },
    },
    build: {
      outDir: 'dist',
      sourcemap: false,
      // 告警线设为 1100KB：业务 chunk 均远低于此；echarts(约 1MB) 已被
      // manualChunks 独立且随数据资产/驾驶舱页按需加载，不进入首屏。
      chunkSizeWarningLimit: 1100,
      rollupOptions: {
        input: {
          main: 'index.html',
          mobile: 'mobile/index.html',
        },
        output: {
          // 第三方大库独立成 chunk：业务代码变更不会让这些长期缓存失效。
          //
          // ⚠️ 2026-09-25 修正（T14 走查发现的生产包白屏）：
          // 原写法把 react/react-dom/react-router 归到 vendor-react，其余 node_modules 归到 vendor，
          // 但 react-dom 依赖 scheduler（原落在 vendor），framer-motion 又在 vendor 里 import react
          // —— 于是产物中出现 vendor ⇄ vendor-react 双向 import（Rollup 不会报错），
          // 浏览器加载时先执行的 chunk 会访问尚未初始化的另一个 chunk 导出，
          // 抛 "Cannot access 'Ht' before initialization"，整站白屏。
          // 现在把 React 运行时连同 scheduler 一起锁进同一组，且匹配按路径段（不再用 includes('react') 这种模糊匹配），
          // 保证组间只有单向依赖。构建后由 scripts/check-chunk-cycles.mjs 强制校验，防止再犯。
          manualChunks(id: string) {
            if (process.env.VITE_NO_MANUAL_CHUNKS === '1') return undefined
            if (!id.includes('node_modules')) return undefined
            const seg = id.replaceAll('\\', '/')
            // echarts 家族连同它依赖的 tslib 一起，避免 echarts → tslib(vendor) 与
            // echarts-for-react(vendor) → echarts 形成组间循环
            if (/\/node_modules\/(echarts|echarts-for-react|zrender|tslib)\//.test(seg)) return 'vendor-echarts'
            if (/\/node_modules\/(@mui|@emotion)\//.test(seg)) return 'vendor-mui'
            // React 运行时 + 调度器必须同组（react-dom → scheduler 不能跨 chunk）
            if (/\/node_modules\/(react|react-dom|react-router|react-router-dom|scheduler|@remix-run)\//.test(seg)) {
              return 'vendor-react'
            }
            return 'vendor'
          },
        },
      },
    },
  }
})
