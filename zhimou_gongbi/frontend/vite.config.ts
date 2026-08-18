import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Vite 配置 — 代理 /api → 后端服务
export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    strictPort: true,
    host: true,
    proxy: {
      '/api': {
        // 开发环境固定走受控的 IPv4 后端实例，避免本机遗留服务抢占 localhost:8000。
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: 'dist',
    sourcemap: false,
    chunkSizeWarningLimit: 1500,
  },
})
